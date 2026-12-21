"""Unit tests for GeminiProvider and provider factory."""

import pytest
from app.providers.gemini import GeminiProvider
from app.providers.factory import create_llm_provider
from unittest.mock import AsyncMock, patch, MagicMock


def test_gemini_provider_requires_api_key():
    with pytest.raises(ValueError, match="Gemini API key is required"):
        GeminiProvider(api_key="")


def test_gemini_format_payload():
    provider = GeminiProvider(api_key="fake-test-key", model="gemini-2.0-flash")
    messages = [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Hello!"},
        {"role": "assistant", "content": "Hi there!"},
        {"role": "user", "content": "Tell me about admissions."},
    ]
    payload = provider._format_payload(messages, temperature=0.5, max_tokens=100)

    assert "system_instruction" in payload
    assert payload["system_instruction"]["parts"][0]["text"] == "You are a helpful assistant."
    assert payload["generationConfig"]["temperature"] == 0.5
    assert payload["generationConfig"]["maxOutputTokens"] == 100
    assert len(payload["contents"]) == 3
    assert payload["contents"][0]["role"] == "user"
    assert payload["contents"][1]["role"] == "model"
    assert payload["contents"][2]["role"] == "user"


@pytest.mark.asyncio
async def test_gemini_generate_success():
    provider = GeminiProvider(api_key="fake-test-key", model="gemini-2.0-flash")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "Welcome to SR University!"}],
                    "role": "model",
                }
            }
        ]
    }
    mock_resp.raise_for_status = MagicMock()

    with patch.object(provider._client, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = mock_resp
        result = await provider.generate([{"role": "user", "content": "Hello"}])

        assert result == "Welcome to SR University!"
        mock_post.assert_called_once()


@pytest.mark.asyncio
async def test_gemini_generate_429_fallback():
    provider = GeminiProvider(api_key="fake-test-key", model="gemini-3.5-flash")

    # First call returns 429, second returns 200
    resp_429 = MagicMock()
    resp_429.status_code = 429

    resp_200 = MagicMock()
    resp_200.status_code = 200
    resp_200.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": "Answer from fallback model"}],
                    "role": "model",
                }
            }
        ]
    }
    resp_200.raise_for_status = MagicMock()

    with patch.object(provider._client, "post", new_callable=AsyncMock) as mock_post:
        mock_post.side_effect = [resp_429, resp_200]
        result = await provider.generate([{"role": "user", "content": "Hello"}])

        assert result == "Answer from fallback model"
        assert mock_post.call_count == 2
        assert provider.model in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")


def test_factory_gemini_missing_key():
    with patch("app.config.settings.LLM_PROVIDER", "gemini"):
        with patch("app.config.settings.GEMINI_API_KEY", ""):
            with patch("app.config.settings.LLM_API_KEY", "unrelated"):
                with pytest.raises(ValueError, match="GEMINI_API_KEY is required"):
                    create_llm_provider()


def test_factory_gemini_success():
    with patch("app.config.settings.LLM_PROVIDER", "gemini"):
        with patch("app.config.settings.GEMINI_API_KEY", "test-key-123"):
            with patch("app.config.settings.LLM_MODEL", "gemini-3.5-flash"):
                p = create_llm_provider()
                assert isinstance(p, GeminiProvider)
                assert p.model == "gemini-3.5-flash"
                assert p.api_key == "test-key-123"


def test_gemini_legacy_model_upgrade():
    p = GeminiProvider(api_key="test-key-123", model="gemini-2.0-flash")
    assert p.model == "gemini-3.5-flash-lite"


@pytest.mark.asyncio
async def test_gemini_embedding_provider():
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    provider = GeminiEmbeddingProvider(api_key="fake-test-key")
    resp_batch = MagicMock()
    resp_batch.status_code = 200
    resp_batch.json.return_value = {
        "embeddings": [{"values": [0.1, 0.2, 0.3]}, {"values": [0.4, 0.5, 0.6]}]
    }
    resp_batch.raise_for_status = MagicMock()

    with patch.object(provider._client, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = resp_batch
        res = await provider.embed(["doc1", "doc2"])
        assert len(res) == 2
        assert res[0] == [0.1, 0.2, 0.3]

    resp_single = MagicMock()
    resp_single.status_code = 200
    resp_single.json.return_value = {
        "embedding": {"values": [0.7, 0.8, 0.9]}
    }
    resp_single.raise_for_status = MagicMock()

    with patch.object(provider._client, "post", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = resp_single
        res_single = await provider.embed_single("query")
        assert res_single == [0.7, 0.8, 0.9]


def test_factory_gemini_embedding_provider():
    from app.providers.factory import create_embedding_provider
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    with patch("app.config.settings.EMBEDDING_PROVIDER", "gemini"):
        with patch("app.config.settings.GEMINI_API_KEY", "test-key-123"):
            emb = create_embedding_provider()
            assert isinstance(emb, GeminiEmbeddingProvider)


@pytest.mark.parametrize("value", ["private1,private2", "private1 private2", ["private1", "private2"]])
def test_single_key_only(value):
    from app.config import Settings
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    for factory in (GeminiProvider, GeminiEmbeddingProvider, lambda key: Settings(GEMINI_API_KEY=key)):
        with pytest.raises(ValueError) as error:
            factory(value)
        assert "private1" not in str(error.value)


def test_legacy_environment_cannot_supply_gemini(monkeypatch):
    from app.config import Settings

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    for var in ("GEMINI_API_KEYS", "GOOGLE_API_KEY", "LLM_API_KEY"):
        monkeypatch.setenv(var, "unrelated")
    assert not Settings(_env_file=None).GEMINI_API_KEY
    assert "synthetic-private-key" not in repr(Settings(GEMINI_API_KEY="synthetic-private-key"))


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403])
async def test_auth_errors_never_retry(status):
    import httpx
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    for provider in (GeminiProvider("example"), GeminiEmbeddingProvider("example")):
        response = httpx.Response(status, request=httpx.Request("POST", "https://example.invalid"))
        with patch.object(provider._client, "post", return_value=response) as post:
            with pytest.raises(httpx.HTTPStatusError):
                if isinstance(provider, GeminiProvider):
                    await provider.generate([])
                else:
                    await provider.embed_single("example")
            assert post.call_count == 1
        await provider.close()


@pytest.mark.asyncio
async def test_embedding_backoff_and_cache_are_scoped_to_task():
    import httpx
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    provider = GeminiEmbeddingProvider("example")
    request = httpx.Request("POST", "https://example.invalid")
    with patch.object(provider._client, "post", side_effect=[
        httpx.Response(429, request=request),
        httpx.ReadTimeout("timeout"),
        httpx.Response(200, request=request, json={"embedding": {"values": [1]}}),
        httpx.Response(200, request=request, json={"embeddings": [{"values": [2]}]}),
    ]) as post, patch("asyncio.sleep", new_callable=AsyncMock) as sleep:
        assert await provider.embed_single("example") == [1]
        assert await provider.embed(["example"]) == [[2]]
        assert await provider.embed_single("example") == [1]
        assert post.call_count == 4 and sleep.await_count == 2
        assert all(c.kwargs["headers"] == {"x-goog-api-key": "example"} for c in post.call_args_list)
    await provider.close()


@pytest.mark.asyncio
async def test_partial_stream_timeout_never_duplicates_answer():
    import httpx
    from contextlib import asynccontextmanager

    async def lines():
        yield 'data: {"candidates":[{"content":{"parts":[{"text":"Hi"}]}}]}'
        raise httpx.ReadTimeout("timeout")

    @asynccontextmanager
    async def stream(*args, **kwargs):
        response = MagicMock(status_code=200)
        response.aiter_lines.return_value = lines()
        yield response

    provider = GeminiProvider("example")
    chunks = []
    with patch.object(provider._client, "stream", side_effect=stream) as calls:
        with pytest.raises(httpx.ReadTimeout):
            async for text in provider.stream([]):
                chunks.append(text)
        assert chunks == ["Hi"] and calls.call_count == 1
    await provider.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("override", [
    None, "", "http://localhost:8787", "http://127.0.0.1:8787/v1beta",
    "https://proxy.example.workers.dev/v1beta/", "https://other.example.com",
])
async def test_direct_clients_ignore_legacy_endpoint_arguments(override):
    from app.providers.embedding_gemini import GeminiEmbeddingProvider

    for cls in (GeminiProvider, GeminiEmbeddingProvider):
        provider = cls(api_key="test-key", base_url=override)
        assert provider.base_url == "https://generativelanguage.googleapis.com/v1beta"
        await provider.close()


@pytest.fixture
def proxy_environment(monkeypatch):
    from app.config import settings

    proxy = "https://proxy.example.workers.dev"
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", proxy)
    for name in ("GEMINI_BASE_URL", "GOOGLE_GEMINI_BASE_URL", "GOOGLE_VERTEX_BASE_URL",
                 "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "https_proxy"):
        monkeypatch.setenv(name, proxy)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.delenv("GOOGLE_GENAI_API_VERSION", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "not-the-configured-key")
    for name in ("LLM_PROVIDER", "EMBEDDING_PROVIDER"):
        monkeypatch.setattr(settings, name, "gemini")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "synthetic-key")


@pytest.mark.asyncio
async def test_rest_destinations_and_redirects(proxy_environment, monkeypatch):
    import httpx
    from app.providers.factory import create_embedding_provider

    seen = []

    async def reply(self, request):
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.url.scheme == "https" and request.url.path.startswith("/v1beta/models/")
        assert request.headers["x-goog-api-key"] == "synthetic-key"
        action = request.url.path.split(":")[-1]
        seen.append(action)
        if len(seen) == 5:
            return httpx.Response(307, headers={"Location": "https://proxy.example.workers.dev/"})
        if action == "streamGenerateContent":
            return httpx.Response(200, text='data: {"candidates":[{"content":{"parts":[{"text":"ok"}]}}]}\n')
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": "ok"}]}}],
            "embeddings": [{"values": [1]}], "embedding": {"values": [2]},
        })

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reply)
    llm, emb = create_llm_provider(), create_embedding_provider()
    try:
        assert not llm._client.trust_env and not emb._client.trust_env
        assert await llm.generate([]) == "ok"
        assert [text async for text in llm.stream([])] == ["ok"]
        assert await emb.embed(["test"]) == [[1]]
        assert await emb.embed_single("test") == [2]
        with pytest.raises(httpx.HTTPStatusError):
            await llm.generate([])
        assert seen == ["generateContent", "streamGenerateContent", "batchEmbedContents",
                        "embedContent", "generateContent"]
        with pytest.raises(ValueError, match="direct Google"):
            await emb._client.post("https://proxy.example.workers.dev/v1beta")
    finally:
        await llm.close()
        await emb.close()


@pytest.mark.asyncio
async def test_agent_sdk_and_judges_use_google_only(proxy_environment, monkeypatch):
    import httpx
    from app.sru_agent import llm_loop

    monkeypatch.setattr(llm_loop.config, "GEMINI_API_KEY", "synthetic-key")
    runtime = llm_loop._GeminiRuntime()
    client = runtime.client()
    assert client is runtime.client()
    calls = []

    def reply(request):
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.url.path.startswith("/v1/models/gemini-3.")
        assert request.headers["x-goog-api-key"] == "synthetic-key"
        calls.append(request.url.path)
        if request.url.path.endswith(":streamGenerateContent"):
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text='data: {"candidates":[{"content":{"role":"model","parts":[{"text":"ok"}]}}]}\n\n')
        return httpx.Response(200, json={"candidates": [{"content": {
            "role": "model", "parts": [{"text": "ok"}],
        }}]})

    async def async_reply(self, request):
        return reply(request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda self, req: reply(req))
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", async_reply)
    try:
        sdk = client._api_client
        assert not sdk._use_aiohttp()
        for transport in (sdk._httpx_client, sdk._async_httpx_client):
            assert not transport.trust_env and not transport.follow_redirects
        assert client.models.generate_content(model="gemini-3.6-flash", contents="test").text == "ok"
        response = await client.aio.models.generate_content(model="gemini-3.5-flash-lite", contents="test")
        assert response.text == "ok"
        stream = await client.aio.models.generate_content_stream(model="gemini-3.6-flash", contents="test")
        assert [chunk.text async for chunk in stream] == ["ok"]
        with pytest.raises(ValueError, match="direct Google"):
            await sdk._async_httpx_client.post("https://generativelanguage.googleapis.com.evil.example/")
        assert len(calls) == 3
    finally:
        await client.aio.aclose()
        client.close()


def test_alternate_providers_cannot_use_worker_endpoints():
    from app.providers.embedding_ollama import OllamaEmbeddingProvider
    from app.providers.ollama import OllamaProvider
    from app.providers.openrouter import OpenRouterProvider

    for provider in (OllamaProvider, OllamaEmbeddingProvider, OpenRouterProvider):
        kwargs = {"api_key": "synthetic-key"} if provider is OpenRouterProvider else {"model": "example"}
        with pytest.raises(ValueError, match="Cloudflare Workers"):
            provider(base_url="https://proxy.example.WORKERS.DEV.:8443/v1", **kwargs)


@pytest.mark.asyncio
async def test_busy_warning_includes_status_without_sensitive_response(caplog):
    from app.sru_agent import llm_loop

    class ServerError(Exception):
        code = 503

    link = {"model_idx": 0, "models": ["gemini-3.5-flash-lite", "gemini-3.6-flash"]}
    await llm_loop._handle_call_error(ServerError("secret request contents"), link, 0, link["models"][0])
    assert "HTTP 503" in caplog.text and "secret request contents" not in caplog.text
    assert link["model_idx"] == 1
