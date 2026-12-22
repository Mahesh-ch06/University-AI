"""Query vector isolation, expiry and fail-safe handbook retrieval."""
import threading
from types import SimpleNamespace

import pytest

from app.api.v1 import deps
from app.db import chroma
from app.services import agent_knowledge_service as search
from app.sru_agent import knowledge, memory


class Store(dict):
    async def get(self, key):
        return super().get(key)

    async def set(self, key, value, ex):
        assert ex == search._EMB_CACHE_TTL
        self[key] = value


@pytest.mark.asyncio
@pytest.mark.parametrize("other_worker", [False, True])
async def test_model_change_cannot_reuse_old_query_vectors(monkeypatch, other_worker):
    cache = Store()
    monkeypatch.setattr(search, "_EMB_LOCAL_CACHE", {})
    monkeypatch.setattr(memory, "get_redis", lambda: cache)
    model = SimpleNamespace(model="old")

    async def embed(text):
        return [0.1] if model.model == "old" else [0.2, 0.3]

    model.embed_single = embed
    monkeypatch.setattr(deps, "get_embedding_provider", lambda: model)
    query = "private test query"
    assert await search._cached_embed_query(query) == [0.1]
    if other_worker:
        search._EMB_LOCAL_CACHE.clear()
    model.model = "new"
    assert await search._cached_embed_query(query) == [0.2, 0.3]
    assert len(cache) == 2
    assert all(query not in key for key in [*cache, *search._EMB_LOCAL_CACHE])


@pytest.mark.asyncio
async def test_expire_local_query_vector(monkeypatch):
    monkeypatch.setattr(search, "_EMB_LOCAL_CACHE", {})
    monkeypatch.setattr(memory, "get_redis", lambda: None)
    monkeypatch.setattr(search, "_EMB_CACHE_TTL", 0)
    vectors = iter([[0.1], [0.2]])

    async def embed(text):
        return next(vectors)

    provider = SimpleNamespace(model="test", embed_single=embed)
    monkeypatch.setattr(deps, "get_embedding_provider", lambda: provider)
    assert await search._cached_embed_query("library") == [0.1]
    assert await search._cached_embed_query("library") == [0.2]


@pytest.mark.asyncio
async def test_chroma_startup_off_loop_and_safe_keyword_fallback(monkeypatch, caplog):
    main_thread = threading.get_ident()
    calls = []

    def unavailable():
        calls.append(threading.get_ident())
        raise RuntimeError("private test detail")

    hit = {"title": "Library", "source": "handbook", "text": "Opening hours"}
    monkeypatch.setattr(knowledge, "search", lambda *args, **kwargs: [hit])
    monkeypatch.setattr(chroma, "get_chroma_client", unavailable)
    result = await search.agent_knowledge_search("library")
    assert result[0]["source"] == "handbook" and result[0]["text"] == hit["text"]
    assert calls and main_thread not in calls
    assert "private test detail" not in caplog.text
    assert "RuntimeError" in caplog.text
