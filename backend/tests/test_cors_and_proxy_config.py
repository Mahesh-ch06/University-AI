"""CORS pattern and Gemini proxy URL checks (Dec 2026).

Production's CORS_ORIGIN_REGEX allowed every *.vercel.app site (checked live: https://evil.vercel.app was accepted).
A configured pattern that also allows unrelated sites is now replaced by the built-in one, and start-up says why.
A legacy GEMINI_BASE_URL is ignored and reported without printing its value.
"""
from __future__ import annotations

import re

import pytest
from httpx import ASGITransport, AsyncClient

from app import security
from app.config import Settings, settings

DEFAULT = Settings.model_fields["CORS_ORIGIN_REGEX"].default
# What production used before (from the start-up warning in the Render logs, 5 Dec 2026).
WIDE_PRODUCTION_STYLE = (
    r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$|^https://.*\.vercel\.app$|^https://([a-z0-9-]+\.)*sru\.edu\.in$"
)


def test_the_built_in_pattern_is_used_as_is_and_refuses_unrelated_sites(monkeypatch):
    monkeypatch.setattr(settings, "CORS_ORIGIN_REGEX", DEFAULT)
    assert security.cors_origin_regex() == (DEFAULT, None)
    for origin in ("https://university-ai-companion.vercel.app", "https://sru.edu.in", "https://www.sru.edu.in",
                   "https://srubuddy.in", "https://www.srubuddy.in", "https://crm.srubuddy.in", "http://localhost:5173"):
        assert re.fullmatch(DEFAULT, origin), origin
    for origin in ("https://evil.vercel.app", "https://sru.edu.in.evil.com", "https://evilsru.edu.in", "null",
                   "https://srubuddy.in.evil.com", "https://fake.srubuddy.in", "http://srubuddy.in", "http://crm.srubuddy.in", "https://crm.srubuddy.in.evil.com",
                   "https://crmsrubuddy.in"):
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

@pytest.mark.parametrize("setting", ["GEMINI_BASE_URL", "GOOGLE_GEMINI_BASE_URL"])
def test_endpoint_overrides_are_reported_without_values(monkeypatch, setting):
    secret_url = "https://secret-proxy.example.workers.dev/private"
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "")
    monkeypatch.delenv("GOOGLE_GEMINI_BASE_URL", raising=False)
    assert not any("GEMINI_BASE_URL" in w for w in security.startup_warnings())
    if setting == "GEMINI_BASE_URL":
        monkeypatch.setattr(settings, setting, secret_url)
    else:
        monkeypatch.setenv(setting, secret_url)
    warnings = " ".join(security.startup_warnings())
    assert setting in warnings and "ignored" in warnings
    assert "secret-proxy" not in warnings and "secret-proxy" not in repr(settings)
