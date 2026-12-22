"""Google Gemini embedding provider implementation."""

import asyncio
from collections import OrderedDict
import hashlib
import httpx

from app.providers.embedding_base import EmbeddingProvider
from app.providers.gemini_retry import rest_delay
from app.providers.direct import GEMINI_REST, direct_ai_http
from app.config import require_gemini_key


# Gemini's current text embedding model — outputs 3072-dimensional vectors
GEMINI_EMBEDDING_MODEL = "gemini-embedding-001"
_EMBED_CACHE_MAX_ENTRIES = 200


def _cache_key(text: str) -> str:
    """Return a deterministic hash of normalized text for LRU cache indexing."""
    normalized = text.strip().lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Embedding provider using Google Gemini's text embedding models
    and an in-process LRU cache for query embeddings to avoid redundant network round-trips.
    """

    def __init__(
        self,
        api_key: str = "",
        model: str = GEMINI_EMBEDDING_MODEL,
        base_url: str | None = None,
    ):
        self.api_key = require_gemini_key(api_key)
        self.model = model.replace("models/", "")
        # Older callers can still pass base_url, but it cannot change the destination.
        self.base_url = GEMINI_REST
        self._client = direct_ai_http(
            base_url=GEMINI_REST,
            timeout=httpx.Timeout(30.0, connect=10.0),
        )
        # In-process LRU cache for query embeddings (saves 300-500ms on repeat/similar queries)
        self._lru_cache: OrderedDict[str, list[float]] = OrderedDict()

    def _get_cached_embedding(self, text: str) -> list[float] | None:
        key = _cache_key(text)
        if key in self._lru_cache:
            self._lru_cache.move_to_end(key)
            return self._lru_cache[key]
        return None

    def _set_cached_embedding(self, text: str, embedding: list[float]) -> None:
        key = _cache_key(text)
        self._lru_cache[key] = embedding
        self._lru_cache.move_to_end(key)
        if len(self._lru_cache) > _EMBED_CACHE_MAX_ENTRIES:
            self._lru_cache.popitem(last=False)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts using Gemini batchEmbedContents."""
        if not texts:
            return []

        requests = [
            {
                "model": f"models/{self.model}",
                "content": {"parts": [{"text": t}]},
                "taskType": "RETRIEVAL_DOCUMENT",
            }
            for t in texts
        ]

        url = f"{self.base_url}/models/{self.model}:batchEmbedContents"
        data = await self._post(url, {"requests": requests}, attempts=5)
        return [item["values"] for item in data.get("embeddings", [])]

    async def _post(self, url: str, payload: dict, attempts: int) -> dict:
        for attempt in range(1, attempts + 1):
            try:
                response = await self._client.post(
                    url, json=payload, headers={"x-goog-api-key": self.api_key},
                )
                if attempt == attempts or response.status_code not in (429, 500, 502, 503, 504):
                    response.raise_for_status()
                    return response.json()
                delay = await rest_delay(response, 3 * attempt if response.status_code == 429 else 1)
            except httpx.TimeoutException:
                if attempt == attempts:
                    raise
                delay = 2
            await asyncio.sleep(delay)
        raise RuntimeError("No embedding attempts configured.")

    async def embed_single(self, text: str) -> list[float]:
        """Only retrieval queries share this cache. Document vectors use a different task."""
        cached = self._get_cached_embedding(text)
        if cached is not None:
            return cached
        data = await self._post(
            f"{self.base_url}/models/{self.model}:embedContent",
            {"model": f"models/{self.model}", "content": {"parts": [{"text": text}]},
             "taskType": "RETRIEVAL_QUERY"},
            attempts=3,
        )
        embedding = data["embedding"]["values"]
        self._set_cached_embedding(text, embedding)
        return embedding

    async def close(self):
        """Close the HTTP client."""
        await self._client.aclose()
