"""CORS pattern and Gemini proxy URL checks (Dec 2026).

Production's CORS_ORIGIN_REGEX allowed every *.vercel.app site (checked live: https://evil.vercel.app was accepted).
A configured pattern that also allows unrelated sites is now replaced by the built-in one, and start-up says why.
A GEMINI_BASE_URL that is not https:// is ignored, because every Gemini call carries the API key and the student's
messages.
"""
from __future__ import annotations

import re

import pytest
from httpx import ASGITransport, AsyncClient

from app import security
from app.config import Settings, gemini_base_url_problem, normalize_gemini_base_url, settings

DEFAULT = Settings.model_fields["CORS_ORIGIN_REGEX"].default
# What production used before (from the start-up warning in the Render logs, 5 Dec 2026).
WIDE_PRODUCTION_STYLE = (
    r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$|^https://.*\.vercel\.app$|^https://([a-z0-9-]+\.)*sru\.edu\.in$"
)


def test_the_built_in_pattern_is_used_as_is_and_refuses_unrelated_sites(monkeypatch):
    monkeypatch.setattr(settings, "CORS_ORIGIN_REGEX", DEFAULT)
    assert security.cors_origin_regex() == (DEFAULT, None)
    for origin in ("https://university-ai-companion.vercel.app", "https://sru.edu.in", "https://www.sru.edu.in",
                   "https://srubuddy.in", "https://www.srubuddy.in", "http://localhost:5173"):
        assert re.fullmatch(DEFAULT, origin), origin
    for origin in ("https://evil.vercel.app", "https://sru.edu.in.evil.com", "https://evilsru.edu.in", "null",
                   "https://srubuddy.in.evil.com", "https://fake.srubuddy.in", "http://srubuddy.in"):
        assert not re.fullmatch(DEFAULT, origin), origin


@pytest.mark.parametrize("wide", [
    WIDE_PRODUCTION_STYLE,
    r".*",
    r"^https://.*$",
    r"^https://[a-z0-9-]+\.onrender\.com$",
    r"^https://([a-z0-9-]+\.)*sru\.edu\.in.*$",
])
def test_a_pattern_that_allows_unrelated_sites_is_replaced_by_the_built_in_one(monkeypatch, wide):
    monkeypatch.setattr(settings, "CORS_ORIGIN_REGEX", wide)
    used, problem = security.cors_origin_regex()
    assert used == DEFAULT
    assert problem and "unrelated sites" in problem
    warnings = " ".join(security.startup_warnings())
    assert "built-in pattern is used" in warnings and "CORS_ORIGINS" in warnings


def test_an_invalid_pattern_is_replaced_too(monkeypatch):
    monkeypatch.setattr(settings, "CORS_ORIGIN_REGEX", r"^https://(unclosed")
    used, problem = security.cors_origin_regex()
    assert used == DEFAULT and "not a valid regular expression" in problem


def test_a_narrow_custom_pattern_is_kept(monkeypatch):
    narrow = DEFAULT + r"|^https://(www\.)?kakatiyasolutions\.com$"
    monkeypatch.setattr(settings, "CORS_ORIGIN_REGEX", narrow)
    assert security.cors_origin_regex() == (narrow, None)
    assert not any("CORS_ORIGIN_REGEX" in w for w in security.startup_warnings())


def test_no_pattern_means_none(monkeypatch):
    monkeypatch.setattr(settings, "CORS_ORIGIN_REGEX", "")
    assert security.cors_origin_regex() == ("", None)


@pytest.mark.asyncio
async def test_the_app_does_not_allow_an_unrelated_vercel_site():
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        for origin, allowed in (("https://evil.vercel.app", False), ("https://university-ai-companion.vercel.app", True),
                                ("https://sru.edu.in", True)):
            res = await client.options("/api/v1/agent/stream", headers={
                "Origin": origin, "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type"})
            assert (res.headers.get("access-control-allow-origin") == origin) is allowed, origin


# ---- GEMINI_BASE_URL ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("url,usable", [
    ("", True),
    ("https://gemini-proxy.example.workers.dev", True),
    ("https://gemini-proxy.example.workers.dev/v1beta/", True),
    ("http://localhost:8787", True),
    ("http://127.0.0.1:8787/v1beta", True),
    ("http://gemini-proxy.example.com", False),
    ("ftp://gemini-proxy.example.com", False),
    ("gemini-proxy.example.com", False),
    ("http://localhost.evil.com", False),
])
def test_only_https_proxies_are_used(url, usable):
    assert (gemini_base_url_problem(url) is None) is usable
    if not usable:
        assert normalize_gemini_base_url(url) == ""


def test_an_http_proxy_is_ignored_and_reported(monkeypatch):
    from app.providers.embedding_gemini import GeminiEmbeddingProvider
    from app.providers.gemini import GeminiProvider

    plain = "http://gemini-proxy.example.com"
    assert GeminiProvider(api_key="fake-key", base_url=plain).base_url == \
        "https://generativelanguage.googleapis.com/v1beta"
    assert GeminiEmbeddingProvider(api_key="fake-key", base_url=plain).base_url == \
        "https://generativelanguage.googleapis.com/v1beta"
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", plain)
    assert any("GEMINI_BASE_URL is not an https:// URL" in w for w in security.startup_warnings())
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://gemini-proxy.example.workers.dev")
    assert not any("GEMINI_BASE_URL" in w for w in security.startup_warnings())
