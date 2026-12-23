"""The real backend for the release browser journey (frontend/e2e/release), with the language model replaced.

Runs app.main exactly as in production (routes, fee engine, journey flows, persistence, production-default chat
settings) on DISPOSABLE services: the DATABASE_URL and REDIS_URL given by the caller (a fresh test database and a
throwaway Redis database), and a temporary copy of the bundled vector index (the repository copy is never written).
Every model call gets a fixed, harmless sentence, so nothing leaves the machine and nothing is paid for.

    DATABASE_URL=... REDIS_URL=redis://localhost:6379/13 python tests/e2e/release_server.py   (from backend/)
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND))

if not os.environ.get("DATABASE_URL") or not os.environ.get("REDIS_URL"):
    sys.exit("release_server: set DATABASE_URL (a fresh test database) and REDIS_URL (a throwaway Redis database)")

# The model double alone does not cover startup indexing or the embedding client.
# Permit only disposable local Postgres and Redis, even when a local proxy is configured.
_local = {"localhost", "::1", "127.0.0.1"}
_ports = set()
for key, default in (("DATABASE_URL", 5432), ("REDIS_URL", 6379)):
    service = urlsplit(os.environ[key])
    if service.hostname not in _local:
        sys.exit(f"release_server: use a loopback {key}")
    _ports.add(service.port or default)


def _offline(event, args):
    if event == "socket.getaddrinfo" and args[0] not in _local | {None}:
        raise OSError("External lookups are disabled in release tests")
    if event in {"socket.connect", "socket.sendto"}:
        address = args[1]
        if isinstance(address, tuple) and (address[0] not in _local or address[1] not in _ports):
            raise OSError("Release tests only allow the local test database and cache")


sys.addaudithook(_offline)
for key in list(os.environ):
    if key.lower() in {"http_proxy", "https_proxy", "all_proxy"}:
        os.environ.pop(key)
os.environ["ANONYMIZED_TELEMETRY"] = "False"
# All browsers share a loopback IP. CI can send over 80 turns in one minute
# including form replays. Leave per-student limits and production defaults intact.
os.environ["AI_IP_RATE_LIMIT_PER_MIN"] = "160"
_index = Path(tempfile.mkdtemp(prefix="sru-e2e-chroma-")) / "chroma_data"
shutil.copytree(BACKEND / "chroma_data", _index)
os.environ["CHROMA_PERSIST_DIR"] = str(_index)           # absolute: used as given (app/db/chroma.persist_dir)
os.environ.setdefault("GEMINI_API_KEY", "e2e-placeholder-not-a-key")
os.environ.setdefault("ADMIN_API_KEY", "e2e-admin-key-not-for-production")
os.environ["APP_DEBUG"] = "false"  # avoid logging student form fields as SQL parameters
# The chat button on the university sites runs from the Render address, which production allows as well.
os.environ.setdefault("CORS_ORIGINS", os.environ.get("E2E_WEB_ORIGIN", "http://localhost:4175") + ",https://srubuddy.onrender.com")

from google.genai import types  # noqa: E402

from app.sru_agent import agent  # noqa: E402
from app.services import auto_seed  # noqa: E402


async def _skip_index_writes():
    return 0


# The bundled index is read-only input to this journey. Do not re-embed the handbook or videos.
auto_seed.ensure_documents_seeded = _skip_index_writes
auto_seed.refresh_handbook_if_changed = _skip_index_writes


class FakeModel:
    """Stands in for Gemini: a short reply for any call (fee figures always come from the fee engine)."""

    def __init__(self):
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="Happy to help with that. What would you like to know next?")]))])


_fake = FakeModel()
agent.get_client = lambda *a, **k: _fake

if __name__ == "__main__":
    import uvicorn

    from app.main import app
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("E2E_API_PORT", "8099")), log_level="warning")
