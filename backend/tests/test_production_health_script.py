"""scripts/production_health.py against a local fake backend and website (no network; Dec 2026)."""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import production_health as ph  # noqa: E402

STATE: dict = {}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep test output quiet
        pass

    def _send(self, status: int, body: bytes = b"", headers: dict | None = None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            STATE["health_calls"] = STATE.get("health_calls", 0) + 1
            status, body = STATE["health"](STATE["health_calls"])
            return self._send(status, json.dumps(body).encode(), {"Content-Type": "application/json"})
        if self.path == "/":
            return self._send(STATE.get("site_status", 200), b"<html></html>",
                              {"Content-Security-Policy": STATE["csp"]} if STATE.get("csp") else {})
        return self._send(404)

    def do_OPTIONS(self):
        origin = self.headers.get("Origin", "")
        headers = {"Access-Control-Allow-Origin": origin} if origin in STATE.get("cors_allowed", ()) else {}
        return self._send(200 if headers else 400, b"", headers)


@pytest.fixture
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    STATE.clear()
    STATE.update(health=lambda n: (200, {"status": "healthy", "services": {"database": "healthy",
                                                                          "chromadb": "healthy (339 docs)"}}),
                 cors_allowed=(base,), csp=f"default-src 'self'; connect-src 'self' {base}")
    yield base
    srv.shutdown()


def test_a_healthy_deployment_passes(server, tmp_path):
    report_file = tmp_path / "report.md"
    assert ph.main(["--backend", server, "--frontend", server + "/", "--report", str(report_file), "--wait", "0"]) == 0
    text = report_file.read_text()
    assert "**FAIL**" not in text and "chromadb: healthy (339 docs)" in text


def test_an_unhealthy_service_is_named(server):
    STATE["health"] = lambda n: (200, {"status": "degraded", "services": {"database": "unhealthy", "redis": "healthy"}})
    result = ph.check_health(server, timeout=5)
    assert not result.ok and result.detail == "database: unhealthy"


def test_an_unreachable_backend_fails(server):
    result = ph.check_health("http://127.0.0.1:9", timeout=2)
    assert not result.ok and result.detail.startswith("not reachable")


def test_a_failing_check_is_retried_before_it_counts(server):
    STATE["health"] = lambda n: (503, {}) if n == 1 else (200, {"status": "healthy", "services": {"db": "healthy"}})
    report = ph.run(server, server, attempts=2, wait=0, timeout=5)
    assert report.ok and STATE["health_calls"] == 2


def test_cors_that_refuses_the_website_fails(server):
    STATE["cors_allowed"] = ()
    result = ph.check_cors(server, "https://university-ai-companion.vercel.app", timeout=5)
    assert not result.ok and "not allowed" in result.detail


def test_a_csp_without_the_backend_fails(server):
    """The Dec 2026 outage: the website's policy allowed only the old backend."""
    # Exercise the whole report against two loopback origins, including health and CORS.
    backend = server.replace("127.0.0.1", "localhost")
    STATE["csp"] = "default-src 'self'; connect-src 'self' https://old.example.invalid"
    result = ph.check_csp(server, backend, timeout=5)
    assert not result.ok and "redeploy the website" in result.detail
    report = ph.run(backend, server, attempts=1, wait=0, timeout=2)
    assert [check.ok for check in report.results] == [True, True, False]
    assert "**FAIL**" in report.markdown("b", "f")


def test_csp_falls_back_to_default_src(server):
    STATE["csp"] = f"default-src 'self' {server}"
    assert ph.check_csp(server, server, timeout=5).ok
