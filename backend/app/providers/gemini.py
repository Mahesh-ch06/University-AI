"""Google Gemini LLM provider implementation."""

import asyncio
import json
import time
from collections.abc import AsyncIterator

import httpx

from app.providers.base import LLMProvider
from app.providers.gemini_retry import rest_delay
from app.providers.direct import GEMINI_REST, direct_ai_http
from app.config import GEMINI_MODEL_ALIASES, require_gemini_key


class GeminiProvider(LLMProvider):
    """LLM provider that communicates with Google Gemini API."""

    def __init__(
        self,
        api_key: str = "",
        model: str = "gemini-3.1-flash-lite",
        base_url: str | None = None,
    ):
        self.api_key = require_gemini_key(api_key)
        self.model = model if model == "gemini-3.1-flash-lite" else GEMINI_MODEL_ALIASES.get(model, model)
        # Older callers can still pass base_url, but it cannot change the destination.
        self.base_url = GEMINI_REST
        self.last_usage: dict[str, int] | None = None
        self.last_latency_ms: float | None = None
        self._client = direct_ai_http(
            base_url=GEMINI_REST,
            timeout=httpx.Timeout(15.0, connect=5.0),
            # Keep a small pool of persistent connections so successive Gemini calls
            # (reformulate → generate → guardrail) reuse the same TCP connection.
            limits=httpx.Limits(max_keepalive_connections=5, max_connections=10),
        )

    def _format_payload(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int | None = None,
    ) -> dict:
        """Convert standard role/content messages to Gemini API format."""
        contents = []
        system_parts = []

        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if not content:
                continue

            if role == "system":
                system_parts.append(content)
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": content}]})
            else:
                contents.append({"role": "user", "parts": [{"text": content}]})

        if not contents:
            contents.append({"role": "user", "parts": [{"text": "Hello"}]})

        merged_contents = []
        for item in contents:
            if merged_contents and merged_contents[-1]["role"] == item["role"]:
                merged_contents[-1]["parts"].extend(item["parts"])
            else:
                merged_contents.append(item)

        generation_config: dict = {
            "temperature": temperature,
        }
        if max_tokens:
            generation_config["maxOutputTokens"] = max_tokens

        payload: dict = {
            "contents": merged_contents,
            "generationConfig": generation_config,
        }

        if system_parts:
            payload["system_instruction"] = {
                "parts": [{"text": "\n\n".join(system_parts)}]
            }

        return payload

    @staticmethod
    def _extract_usage(data: dict) -> dict[str, int] | None:
        raw = data.get("usageMetadata")
        if not isinstance(raw, dict):
            return None
        return {
            "prompt_token_count": int(raw.get("promptTokenCount") or 0),
            "candidates_token_count": int(raw.get("candidatesTokenCount") or 0),
            "thoughts_token_count": int(raw.get("thoughtsTokenCount") or 0),
            "cached_content_token_count": int(raw.get("cachedContentTokenCount") or 0),
        }

    def _models(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((self.model, "gemini-3.1-flash-lite", "gemini-3.5-flash-lite")))

    @staticmethod
    async def _retry(response: httpx.Response, last: bool) -> bool:
        if not last and response.status_code in (404, 429, 500, 502, 503, 504):
            delay = await rest_delay(response, 1 if response.status_code == 429 else 0)
            if delay:
                await asyncio.sleep(delay)
            return True
        response.raise_for_status()
        return False

    async def generate(
        self, messages: list[dict[str, str]], temperature: float = 0.7, max_tokens: int | None = None,
    ) -> str:
        payload = self._format_payload(messages, temperature, max_tokens)
        self.last_usage = self.last_latency_ms = None
        t0 = time.perf_counter()
        models = self._models()
        for model in models:
            try:
                response = await self._client.post(
                    f"{self.base_url}/models/{model}:generateContent",
                    json=payload, headers={"x-goog-api-key": self.api_key},
                )
                if await self._retry(response, model == models[-1]):
                    continue
                data = response.json()
                self.model = model
                self.last_usage = self._extract_usage(data)
                self.last_latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                return self._text(data)
            except httpx.TimeoutException:
                if model == models[-1]:
                    raise
        raise RuntimeError("No Gemini model configured.")

    @staticmethod
    def _text(data: dict) -> str:
        candidates = data.get("candidates") or [{}]
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(part.get("text", "") for part in parts)

    async def stream(
        self, messages: list[dict[str, str]], temperature: float = 0.7, max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        payload = self._format_payload(messages, temperature, max_tokens)
        self.last_usage = self.last_latency_ms = None
        t0 = time.perf_counter()
        models = self._models()
        emitted = False
        for model in models:
            try:
                async with self._client.stream(
                    "POST", f"{self.base_url}/models/{model}:streamGenerateContent?alt=sse",
                    json=payload, headers={"x-goog-api-key": self.api_key},
                ) as response:
                    if await self._retry(response, model == models[-1]):
                        continue
                    self.model = model
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            data = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        self.last_usage = self._extract_usage(data) or self.last_usage
                        text = self._text(data)
                        if text:
                            emitted = True
                            yield text
                    self.last_latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                    return
            except httpx.TimeoutException:
                if emitted or model == models[-1]:
                    raise

    async def close(self):
        """Close the HTTP client."""
        await self._client.aclose()
