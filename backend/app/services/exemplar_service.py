"""Exemplar service — manages verified Q&A pairs for dynamic few-shot learning and self-improvement."""
from __future__ import annotations

import asyncio
import logging
from uuid import UUID
try:
    import chromadb
except ImportError:
    chromadb = None

from app.config import settings
from app.providers.embedding_base import EmbeddingProvider

logger = logging.getLogger(__name__)

EXEMPLAR_COLLECTION_NAME = "verified_exemplars"

# Approved answers written before the 2027-28 fee card. An exemplar whose answer carries one of these markers is
# never offered to the model and is removed at start-up (an admin's own exemplar is touched only if it carries one).
# "60% aggregate marks in Physics": old cached B.Tech answers said 60% in PCM; the card says 55% for CSE/ECE and
# 50% for the other branches (owner's 13 Dec 2026 audit).
OBSOLETE_ANSWER_MARKERS = (
    "minimum of 50% aggregate marks in Mathematics", "fee card lists fees from 50%", "60% in PCM",
    "60% aggregate marks in Physics", "minimum of 60% aggregate", "laundry", "₹1,27,500 per semester",
    "3.70–3.90 lakh", "apply." + "sru.edu.in",
    "₹76+ C", "ARIIA 2020",                           # replaced by the 2026-27 brochure and the current rankings (docs/129)
)


def is_obsolete_answer(answer: str | None) -> bool:
    """True when an approved answer predates the 2027-28 fee card (see OBSOLETE_ANSWER_MARKERS)."""
    text = answer or ""
    return any(marker in text for marker in OBSOLETE_ANSWER_MARKERS)


class ExemplarService:
    """Manages storage, retrieval, and pruning of verified high-quality answers."""

    def __init__(self, embedding_provider: EmbeddingProvider | None = None):
        self.embeddings = embedding_provider
        self._exemplar_count: int | None = None
        self._chroma_client = None
        self._collection = None

    def _get_collection(self) -> chromadb.Collection | None:
        try:
            if self._chroma_client is None:
                from app.db.chroma import get_chroma_client

                self._chroma_client = get_chroma_client()
            return self._chroma_client.get_or_create_collection(
                name=EXEMPLAR_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
        except Exception as e:
            logger.warning("Failed to access exemplar collection: %s", e)
            return None

    async def get_collection(self) -> chromadb.Collection | None:
        """Get the exemplar collection without blocking the async event loop."""
        if self._collection is None:
            from app.db.chroma import run_chroma

            self._collection = await run_chroma(self._get_collection)
        return self._collection

    async def _load_exemplar_count(self, collection: chromadb.Collection) -> int:
        if self._exemplar_count is None:
            from app.db.chroma import run_chroma

            self._exemplar_count = await run_chroma(collection.count)
        return self._exemplar_count

    async def register_exemplar(
        self,
        message_id: UUID,
        question: str,
        answer: str,
    ) -> bool:
        """Register a verified (question, answer) pair into ChromaDB upon positive feedback."""
        if not self.embeddings or not question.strip() or not answer.strip():
            return False

        collection = await self.get_collection()
        if not collection:
            return False

        try:
            count = await self._load_exemplar_count(collection)
            embedding = await self.embeddings.embed_single(question)
            from app.db.chroma import run_chroma

            await run_chroma(
                collection.upsert,
                ids=[str(message_id)],
                embeddings=[embedding],
                documents=[question],
                metadatas=[{
                    "message_id": str(message_id),
                    "question": question[:1000],
                    "answer": answer[:3000],
                }],
            )
            self._exemplar_count = count + 1
            logger.info("Successfully registered verified exemplar for query: %s", question[:60])
            return True
        except Exception as e:
            logger.warning("Failed to register verified exemplar: %s", e)
            return False

    async def remove_exemplar(self, message_id: UUID) -> bool:
        """Remove a previously stored exemplar if marked negative."""
        collection = await self.get_collection()
        if not collection:
            return False

        try:
            count = await self._load_exemplar_count(collection)
            from app.db.chroma import run_chroma

            await run_chroma(collection.delete, ids=[str(message_id)])
            self._exemplar_count = max(0, count - 1)
            logger.info("Removed exemplar: %s", message_id)
            return True
        except Exception as e:
            logger.warning("Failed to remove exemplar %s: %s", message_id, e)
            return False

    async def retire_obsolete(self) -> int:
        """Remove every stored exemplar whose answer predates the 2027-28 fee card. Returns how many went."""
        collection = await self.get_collection()
        if not collection:
            return 0
        try:
            from app.db.chroma import run_chroma

            got = await run_chroma(collection.get, include=["metadatas"])
            ids = got.get("ids") or []
            metas = got.get("metadatas") or []
            stale = [i for i, m in zip(ids, metas) if is_obsolete_answer((m or {}).get("answer"))]
            if stale:
                await run_chroma(collection.delete, ids=stale)
                logger.info("Retired %d outdated verified exemplar(s).", len(stale))
            self._exemplar_count = max(0, len(ids) - len(stale))
            return len(stale)
        except Exception as e:  # never block start-up on this
            logger.warning("Could not retire outdated exemplars: %s", e)
            return 0

    async def find_matching_exemplar(
        self,
        query: str,
        distance_threshold: float = 0.28,
        precomputed_embedding: list[float] | None = None,
    ) -> dict | None:
        """Find a highly similar verified question and return its approved answer.

        Args:
            query: The user's question text.
            distance_threshold: Cosine distance threshold for a match to be accepted.
            precomputed_embedding: Optional pre-computed query embedding. When
                provided the ``embed_single()`` API call is skipped entirely.
        """
        if not self.embeddings or not query.strip():
            return None

        collection = await self.get_collection()
        if not collection:
            return None

        try:
            if await self._load_exemplar_count(collection) == 0:
                return None
            if precomputed_embedding is not None:
                query_embedding = precomputed_embedding
            else:
                query_embedding = await self.embeddings.embed_single(query)
            from app.db.chroma import run_chroma

            results = await run_chroma(
                collection.query,
                query_embeddings=[query_embedding],
                n_results=1,
                include=["metadatas", "distances"],
            )

            if (
                results["metadatas"]
                and results["metadatas"][0]
                and results["distances"]
                and results["distances"][0]
            ):
                dist = results["distances"][0][0]
                if dist <= distance_threshold:
                    raw_meta = results["metadatas"][0][0]
                    meta = raw_meta if isinstance(raw_meta, dict) else {}
                    if is_obsolete_answer(meta.get("answer")):
                        return None       # an outdated answer is never offered, even before start-up retires it
                    logger.info(
                        "Found matching verified exemplar (dist=%.3f) for query: %s",
                        dist,
                        query[:60],
                    )
                    return {
                        "question": meta.get("question", ""),
                        "answer": meta.get("answer", ""),
                        "distance": dist,
                    }
        except Exception as e:
            logger.warning("Error querying verified exemplars: %s", e)

        return None
