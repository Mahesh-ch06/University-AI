"""Exercise the installed SDK without a provider key or a network connection."""
import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from google.genai import types

from app.providers.direct import GEMINI_HOST, create_gemini_client
from app.sru_agent import config, llm_loop as loop

pytestmark = pytest.mark.asyncio
MODELS = ("gemini-3.5-flash-lite", "gemini-3.6-flash")


@pytest.fixture(autouse=True)
def clean_cache(monkeypatch):
    monkeypatch.setattr(config, "AGENT_EXPLICIT_CACHE", True)
    loop.invalidate_prompt_cache()
    yield
    loop.invalidate_prompt_cache()


def request_config(system):
    return types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(function_declarations=[types.FunctionDeclaration(name="lookup")])],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )


async def answer(client, model, streaming, suffix=""):
    link = {"fixed": client, "models": [model], "model_idx": 0, "static_prefix": "shared",
            "dynamic_suffix": suffix}
    cfg = request_config("shared")
    if suffix:
        cfg.system_instruction += "\n\n" + suffix
        cfg.tool_config = types.ToolConfig(function_calling_config={"mode": "NONE"})
    if streaming:
        events = [event async for event in loop._generate_stream("question", cfg, link)]
        assert [v for k, v in events if k == "text"] == ["ok"]
        return events[-1][1].text
    return (await loop._generate("question", cfg, link)).text


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("cache_status", [200, 404])
async def test_sdk_cache_wire_contract(monkeypatch, model, streaming, cache_status):
    calls = []

    async def reply(self, request):
        body = json.loads(request.content)
        calls.append((request.url, body))
        if request.url.path.endswith("/cachedContents"):
            if cache_status == 404 or request.url.path.startswith("/v1/"):
                return httpx.Response(404, json={"error": {"code": 404, "message": "unsupported"}})
            return httpx.Response(200, json={"name": "cachedContents/static"})
        result = {"candidates": [{"content": {"role": "model", "parts": [{"text": "ok"}]}}]}
        if streaming:
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text="data: " + json.dumps(result) + "\n\n")
        return httpx.Response(200, json=result)

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reply)
    client = create_gemini_client("synthetic")
    try:
        for suffix in ("evidence A", "evidence B", "", ""):
            assert await answer(client, model, streaming, suffix) == "ok"
        monkeypatch.setattr(config, "AGENT_EXPLICIT_CACHE", False)
        assert await answer(client, model, streaming) == "ok"
    finally:
        await client.aio.aclose()
        client.close()

    assert all(url.host == GEMINI_HOST and url.scheme == "https" for url, _ in calls)
    creates = [(url.path, body) for url, body in calls if url.path.endswith("/cachedContents")]
    assert [path for path, _ in creates] == ["/v1beta/cachedContents"]
    created = creates[0][1]
    assert created["model"] == "models/" + model and created["ttl"] == "3600s"
    assert "evidence" not in str(created) and "question" not in str(created)
    generations = [(url.path, body) for url, body in calls if ":" in url.path]
    assert len(generations) == 5
    for i, (path, payload) in enumerate(generations):
        assert path.endswith(model + (":streamGenerateContent" if streaming else ":generateContent"))
        assert payload["contents"][0]["parts"][0]["text"] == "question"
        if i in (2, 3) and cache_status == 200:
            assert payload["cachedContent"] == "cachedContents/static"
            assert not {"systemInstruction", "tools", "toolConfig"}.intersection(payload)
        else:
            assert "cachedContent" not in payload
            assert payload["tools"] == created["tools"]
            expected = ["shared\n\nevidence A", "shared\n\nevidence B", "shared", "shared", "shared"]
            assert payload["systemInstruction"]["parts"][0]["text"] == expected[i]
            if i < 2:
                assert payload["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"


async def test_simultaneous_misses_content_changes_and_invalidation():
    calls = []

    async def create(model, config):
        calls.append(config)
        await asyncio.sleep(0)
        return SimpleNamespace(name=f"cachedContents/{len(calls)}")

    client = SimpleNamespace(aio=SimpleNamespace(caches=SimpleNamespace(create=create)))

    async def get(prefix="first", tools=None):
        return await loop.get_or_create_prompt_cache(client, MODELS[0], prefix, tools)

    results = await asyncio.gather(*(get() for _ in range(8)))
    assert len(calls) == 1 and set(results) == {"cachedContents/1"}
    assert await get("other") == "cachedContents/2"
    assert await get("other", request_config("other").tools) == "cachedContents/3"
    loop.invalidate_prompt_cache(MODELS[0])
    assert await get() == "cachedContents/4"


async def test_cache_timeout_does_not_repeat():
    count = 0

    async def create(model, config):
        nonlocal count
        count += 1
        raise TimeoutError

    client = SimpleNamespace(aio=SimpleNamespace(caches=SimpleNamespace(create=create)))
    for _ in range(2):
        assert await loop.get_or_create_prompt_cache(client, MODELS[0], "static") is None
    assert count == 1


@pytest.mark.parametrize("streaming", [False, True])
async def test_cache_rejection_retries_with_original_request_only_once(streaming):
    attempts = []

    async def create(model, config):
        return SimpleNamespace(name="cachedContents/rejected")

    async def reject(model, contents, config):
        attempts.append(config)
        if len(attempts) > 2:
            raise AssertionError("unbounded retry")
        raise ValueError("CachedContent rejected")

    client = SimpleNamespace(aio=SimpleNamespace(
        caches=SimpleNamespace(create=create),
        models=SimpleNamespace(generate_content=reject, generate_content_stream=reject),
    ))
    with pytest.raises(ValueError, match="CachedContent"):
        await answer(client, MODELS[0], streaming)
    cached, original = attempts
    assert cached.cached_content and not original.cached_content
    assert original.system_instruction == "shared" and original.tools
