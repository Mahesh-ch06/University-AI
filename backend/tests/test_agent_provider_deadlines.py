"""Synthetic failures at the agent and REST provider boundaries."""
import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from google.genai.errors import APIError

from app.providers.embedding_gemini import GeminiEmbeddingProvider
from app.providers.gemini import GeminiProvider
from app.sru_agent import config, llm_loop as loop

pytestmark = pytest.mark.asyncio


def link_for(client, seconds=1):
    return dict(fixed=client, models=["gemini-3.6-flash", "gemini-3.5-flash-lite"],
                model_idx=0, deadline=time.monotonic() + seconds)


def client_for(generate):
    return SimpleNamespace(aio=SimpleNamespace(
        models=SimpleNamespace(generate_content=generate, generate_content_stream=generate)))


async def call(link, streaming=False, runtime=None):
    if streaming:
        return [item async for item in loop._generate_stream([], None, link, runtime)]
    return await loop._generate([], None, link, runtime)


@pytest.mark.parametrize("streaming", [True, False])
async def test_queue_expires_without_submitting_after_deadline(streaming):
    generate = AsyncMock()
    gate = asyncio.Semaphore(0)
    loop._gates[asyncio.get_running_loop()] = gate
    link = link_for(client_for(generate), 0.02)
    asyncio.get_running_loop().call_later(0.15, gate.release)
    with pytest.raises(loop.ModelUnavailable):
        await call(link, streaming)
    assert "queue_timeout" in link["errors"] and link["error_kind"] == "busy"
    generate.assert_not_called()


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_status_has_priority_over_misleading_error_text(status):
    generate = AsyncMock(side_effect=APIError(status, {"error": {"message": "project not found"}}))
    with pytest.raises(APIError):
        await call(link_for(client_for(generate)))
    assert generate.await_count == 1


@pytest.mark.parametrize("status", [429, 503, 504])
async def test_provider_wait_exceeds_turn_budget(status):
    error = APIError(status, {"error": {"details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo",
                                                     "retryDelay": "7.5s"}]}})
    generate = AsyncMock(side_effect=error)
    runtime = loop._GeminiRuntime()
    runtime._client = client_for(generate)
    with pytest.raises(loop.ModelUnavailable):
        await call(link_for(None, 0.2), runtime=runtime)
    # a limit belongs to one model, so the second one is asked before anybody waits (docs/131)
    assert generate.await_count == (2 if status == 429 else 1)
    assert runtime.cooling_down(link_for(None)["models"]) == (status == 429)


async def test_daily_limit_on_last_attempt_stops_all_new_calls(monkeypatch):
    monkeypatch.setattr(config, "AGENT_RETRY_DELAYS", ())
    runtime = loop._GeminiRuntime()
    generate = AsyncMock(side_effect=APIError(429, {"error": {"message": "RequestsPerDay"}}))
    runtime._client = client_for(generate)
    for _ in range(2):
        with pytest.raises(loop.ModelUnavailable):
            await call(link_for(None), runtime=runtime)
    assert generate.await_count == 2 and runtime.cooldown_remaining(link_for(None)["models"])[1]


async def test_http_retry_after_and_stale_success():
    runtime = loop._GeminiRuntime()
    error = APIError(429, {}, httpx.Response(429, headers={"Retry-After": "12"}))
    assert await loop._handle_call_error(error, dict(link_for(None), models=["model"]), 0, "model", runtime) == 12
    runtime.worked("model")
    assert runtime.cooldown_remaining(["model"])[0] > 11


async def test_closing_partial_stream_releases_iterator_and_slot():
    closed = asyncio.Event()

    async def chunks():
        try:
            text = SimpleNamespace(text="once")
            yield SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[text]))])
            await asyncio.sleep(5)
        finally:
            closed.set()

    gate = asyncio.Semaphore(1)
    loop._gates[asyncio.get_running_loop()] = gate
    generate = AsyncMock(return_value=chunks())
    stream = loop._generate_stream([], None, link_for(client_for(generate)))
    assert await anext(stream) == ("text", "once")
    await stream.aclose()
    assert closed.is_set() and not gate.locked() and generate.await_count == 1


@pytest.mark.parametrize("provider", [GeminiProvider, GeminiEmbeddingProvider])
@pytest.mark.parametrize("error", ["RequestsPerDay", "delayed"])
async def test_rest_quota_exhaustion_or_long_hint_stops_without_another_request(monkeypatch, provider, error):
    service = provider("synthetic")
    response = httpx.Response(429, json={"error": {"message": error}},
                              headers={"Retry-After": "120"} if error == "delayed" else {},
                              request=httpx.Request("POST", "https://example.invalid"))
    post = AsyncMock(return_value=response)
    monkeypatch.setattr(service._client, "post", post)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    try:
        with pytest.raises(httpx.HTTPStatusError):
            if provider is GeminiProvider:
                await service.generate([])
            else:
                await service.embed_single("question")
        assert post.await_count == 1
    finally:
        await service.close()
