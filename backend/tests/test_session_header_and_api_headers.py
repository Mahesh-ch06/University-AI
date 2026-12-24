"""The session id travels in the X-Session-Id header, not the URL, and API replies carry hardening headers
(security/SECURITY_REMAINING_RISKS.md R-05, Dec 2026).

A session id is the only key to a student's saved details. In a URL it ends up in server, proxy and CDN logs and in
browser history. The routes still accept ``?session_id=`` so a page that loaded before this release keeps working.
"""
from __future__ import annotations

import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import security
from app.main import app
from app.sru_agent import memory

SID = "hdr-test-" + uuid.uuid4().hex
OTHER_SID = "hdr-other-" + uuid.uuid4().hex
ORIGIN = "https://university-ai-companion.vercel.app"


@pytest.fixture
def api(monkeypatch):
    """The real app and middleware; the stores behind the routes are replaced by stubs that record the session id
    each route was given."""
    from app.api.v1 import deps
    from app.db.session import get_db
    from app.services import live_connect, recovery_service

    seen: list[str] = []

    async def no_db():
        yield AsyncMock()

    async def fake_profile(session_id):
        seen.append(session_id)
        return {"name": "Asha Verma", "phone": "9000000001"}

    async def fake_clear(session_id):
        seen.append(session_id)

    async def fake_recovery(session_id):
        seen.append(session_id)
        return {"has_resumable_conversation": False, "assessment_status": "none"}

    async def fake_connect(request_id, session_id):
        seen.append(session_id)
        return None

    monkeypatch.setattr(memory, "get_profile", fake_profile)
    monkeypatch.setattr(memory, "clear_profile", fake_clear)
    monkeypatch.setattr(recovery_service, "get_recovery_context", fake_recovery)
    monkeypatch.setattr(live_connect, "status", fake_connect)
    app.dependency_overrides.update({
        get_db: no_db,
        deps.get_llm_provider: lambda: None,
        deps.get_embedding_provider: lambda: None,
        deps.get_rag_service: lambda: None,
        deps.get_redis: lambda: None,
    })
    client = TestClient(app)
    client.seen = seen
    try:
        yield client
    finally:
        app.dependency_overrides.clear()


SESSION_GETS = [
    "/api/v1/agent/profile",
    "/api/v1/agent/language-preferences",
    "/api/v1/agent/recovery-context",
]


# ---------------------------------------------------------------- the session id in a header (R-05)

@pytest.mark.parametrize("path", SESSION_GETS)
def test_session_routes_read_the_header(api, path):
    res = api.get(path, headers={"X-Session-Id": SID})
    assert res.status_code == 200
    assert api.seen == [SID]


@pytest.mark.parametrize("path", SESSION_GETS)
def test_query_string_still_works_for_pages_loaded_before_the_change(api, path):
    res = api.get(path, params={"session_id": SID})
    assert res.status_code == 200
    assert api.seen == [SID]


def test_header_wins_over_query_string(api):
    assert api.get("/api/v1/agent/profile", params={"session_id": OTHER_SID},
                   headers={"X-Session-Id": SID}).status_code == 200
    assert api.seen == [SID]


def test_forget_my_details_reads_the_header(api):
    res = api.delete("/api/v1/agent/profile", headers={"X-Session-Id": SID})
    assert res.status_code == 200
    assert res.json()["profile"] == {}
    assert api.seen[0] == SID


def test_counsellor_connect_poll_reads_the_header(api):
    res = api.get(f"/api/v1/agent/connect/{'ab' * 16}", headers={"X-Session-Id": SID})
    assert res.status_code == 404          # unknown request: refused by the route, not by validation
    assert api.seen == [SID]


@pytest.mark.parametrize("path", SESSION_GETS)
def test_missing_session_id_is_refused(api, path):
    assert api.get(path).status_code == 422
    assert api.seen == []


@pytest.mark.parametrize("bad", ["a", "short-id", "x" * 65, "has space in it 123", "semi;colon-1234567"])
def test_malformed_header_is_refused_without_echoing_it(api, bad):
    res = api.get("/api/v1/agent/profile", headers={"X-Session-Id": bad})
    assert res.status_code == 422
    assert res.json() == {"detail": "Valid X-Session-Id header or session_id is required."}  # the value is not echoed
    assert api.seen == []


def test_cors_preflight_allows_the_session_header_and_is_cached(api):
    res = api.options("/api/v1/agent/profile", headers={
        "Origin": ORIGIN, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-session-id"})
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == ORIGIN
    assert "x-session-id" in res.headers["access-control-allow-headers"].lower()
    assert res.headers["access-control-max-age"] == "7200"


def test_cors_preflight_still_refuses_other_sites(api):
    res = api.options("/api/v1/agent/profile", headers={
        "Origin": "https://evil-site.vercel.app", "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "x-session-id"})
    assert res.status_code == 400


# ---------------------------------------------------------------- response headers

def test_personal_replies_are_never_cached(api):
    res = api.get("/api/v1/agent/profile", headers={"X-Session-Id": SID})
    assert res.headers["cache-control"] == "no-store"


def test_api_replies_cannot_run_anything_or_be_framed(api):
    res = api.get("/api/v1/agent/profile", headers={"X-Session-Id": SID})
    assert res.headers["content-security-policy"] == security.API_CSP
    assert "default-src 'none'" in security.API_CSP and "frame-ancestors 'none'" in security.API_CSP


def test_json_replies_cannot_be_embedded_by_other_sites(api):
    res = api.get("/api/v1/agent/profile", headers={"X-Session-Id": SID})
    assert res.headers["cross-origin-resource-policy"] == "same-origin"


def test_errors_get_the_same_headers(api):
    res = api.get("/api/v1/agent/profile")
    assert res.status_code == 422
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["cross-origin-resource-policy"] == "same-origin"


def test_route_that_sets_its_own_cache_policy_keeps_it():
    headers = dict(security.api_response_headers("/api/v1/agent/media/1", "image/png"))
    assert headers["Cache-Control"] == "no-store"      # only a default: the middleware uses setdefault
    assert "Cross-Origin-Resource-Policy" not in headers  # the chat page on its own domain shows ad images


def test_ad_image_keeps_its_own_headers(api, monkeypatch):
    from app.services import media_store

    async def fake_load(media_id):
        return b"\x89PNG\r\n\x1a\n", "image/png"

    monkeypatch.setattr(media_store, "load", fake_load)
    res = api.get("/api/v1/agent/media/" + "a1" * 10)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert res.headers["cross-origin-resource-policy"] == "cross-origin"   # the chat page on its own domain
    assert res.headers["content-security-policy"] == "default-src 'none'"


def test_interactive_docs_keep_the_browser_default_policy():
    names = [name for name, _ in security.api_response_headers("/docs", "text/html")]
    assert "Content-Security-Policy" not in names
    names = [name for name, _ in security.api_response_headers("/redoc", "text/html")]
    assert "Content-Security-Policy" not in names


def test_stream_keeps_its_own_cache_header_and_gets_corp():
    headers = dict(security.api_response_headers("/api/v1/agent/stream", "text/event-stream; charset=utf-8"))
    assert headers["Cross-Origin-Resource-Policy"] == "same-origin"


# ---------------------------------------------------------------- validation errors (no echo)

def test_validation_errors_do_not_echo_what_was_sent(api):
    secret_looking = "Asha Verma 9000000001 <script>"
    res = api.put("/api/v1/agent/profile", json={"session_id": secret_looking, "name": "x"})
    assert res.status_code == 422
    assert secret_looking not in res.text
    assert "9000000001" not in res.text
    detail = res.json()["detail"]
    assert detail and all(set(item) <= {"type", "loc", "msg"} for item in detail)
    assert any(item["loc"][-1] == "session_id" for item in detail)


def test_safe_validation_errors_keeps_only_where_and_why():
    raw = [{"type": "string_pattern_mismatch", "loc": ("body", "session_id"), "msg": "String should match pattern",
            "input": "9000000001", "ctx": {"pattern": "^[A-Za-z0-9_-]{16,64}$"}, "url": "https://errors.pydantic.dev"}]
    assert security.safe_validation_errors(raw) == [
        {"type": "string_pattern_mismatch", "loc": ("body", "session_id"), "msg": "String should match pattern"}]
