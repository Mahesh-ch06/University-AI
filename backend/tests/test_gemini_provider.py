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


def test_normalize_gemini_base_url():
    from app.config import normalize_gemini_base_url

    assert normalize_gemini_base_url("") == ""
    assert normalize_gemini_base_url(None) == ""
    assert normalize_gemini_base_url("https://proxy.example.com/") == "https://proxy.example.com"
    assert normalize_gemini_base_url("https://proxy.example.com/v1beta") == "https://proxy.example.com"
    assert normalize_gemini_base_url("https://proxy.example.com/v1beta/") == "https://proxy.example.com"


def test_gemini_providers_custom_base_url():
    from app.providers.embedding_gemini import GeminiEmbeddingProvider
    from app.providers.factory import create_embedding_provider

    default_llm = GeminiProvider(api_key="fake-key")
    assert default_llm.base_url == "https://generativelanguage.googleapis.com/v1beta"

    proxied_llm = GeminiProvider(api_key="fake-key", base_url="https://gemini-proxy.workers.dev/v1beta/")
    assert proxied_llm.base_url == "https://gemini-proxy.workers.dev/v1beta"

    default_emb = GeminiEmbeddingProvider(api_key="fake-key")
    assert default_emb.base_url == "https://generativelanguage.googleapis.com/v1beta"

    proxied_emb = GeminiEmbeddingProvider(api_key="fake-key", base_url="https://gemini-proxy.workers.dev/")
    assert proxied_emb.base_url == "https://gemini-proxy.workers.dev/v1beta"

    with patch("app.config.settings.LLM_PROVIDER", "gemini"), \
         patch("app.config.settings.EMBEDDING_PROVIDER", "gemini"), \
         patch("app.config.settings.GEMINI_API_KEY", "fake-key"), \
         patch("app.config.settings.LLM_API_KEY", ""), \
         patch("app.config.settings.GEMINI_BASE_URL", "https://gemini-proxy.workers.dev"):
        llm = create_llm_provider()
        emb = create_embedding_provider()
        assert llm.base_url == "https://gemini-proxy.workers.dev/v1beta"
        assert emb.base_url == "https://gemini-proxy.workers.dev/v1beta"


def test_sru_agent_reuses_one_client_with_gemini_base_url(monkeypatch):
    monkeypatch.setattr("app.sru_agent.llm_loop.config.GEMINI_API_KEY", "sample")
    from app.sru_agent.llm_loop import _GeminiRuntime

    ring = _GeminiRuntime()
    with patch("app.sru_agent.llm_loop.config.GEMINI_BASE_URL", "https://gemini-proxy.workers.dev"), \
         patch("app.sru_agent.llm_loop.genai.Client") as mock_client:
        assert ring.client() is ring.client()
        assert mock_client.call_args.kwargs["api_key"] == "sample"
        mock_client.assert_called_once()
        http_opts = mock_client.call_args.kwargs["http_options"]
        assert http_opts.base_url == "https://gemini-proxy.workers.dev"

    ring_default = _GeminiRuntime()
    with patch("app.sru_agent.llm_loop.config.GEMINI_BASE_URL", ""), \
         patch("app.sru_agent.llm_loop.genai.Client") as mock_client:
        ring_default.client()
        http_opts = mock_client.call_args.kwargs["http_options"]
        assert http_opts.base_url is None



