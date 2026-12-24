"""A second version of the app behind the live address, for the owner to try before it is published (docs/119).

srubuddy.in/testing=1 opens the version named by TESTING_COMMIT; every other address keeps the live one. There is no
second service: this server downloads that exact commit of its own repository, runs it as a separate process that only
listens on this machine, and hands /testing/... requests to it.

The live version must not notice any of it:
- nothing happens without TESTING_COMMIT, and only a full commit id is accepted, never a branch that can move;
- the other process starts after the live one, gets the processor last and is the first to go if memory runs out;
- it never changes the database structure and keeps its own chat memory (no shared Redis);
- if it cannot start, /testing answers 503 and the live version carries on.
"""

import asyncio
import io
import logging
import os
import re
import secrets
import shutil
import sys
import tarfile
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

from app.config import settings

logger = logging.getLogger(__name__)

PREFIX = "/testing"
BACKEND = Path(__file__).resolve().parent.parent
START_AFTER = 15.0         # seconds: the live version finishes loading first
ATTEMPTS = 3
DAILY_TURNS = "1500"
_NEEDED = ("backend/", "prompts/")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_SLUG = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# Belong to one connection, or are written by the live version for the browser's sake.
_NOT_PASSED_ON = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
                  "transfer-encoding", "upgrade", "host", "content-length", "date", "server"}


def commit() -> str:
    """The commit to try, or "" when there is none (or what is set is not a full commit id)."""
    value = os.getenv("TESTING_COMMIT", "").strip().lower()
    return value if _COMMIT.fullmatch(value) else ""


def _environment(port: int) -> dict[str, str]:
    """The live settings, so the same model key and database, minus everything the two versions must not share."""
    env = {k: v for k, v in os.environ.items() if k != "TESTING_COMMIT"}
    env.update(PORT=str(port), REDIS_URL="", AGENT_LOCAL_CACHE="true", AUTO_CREATE_SCHEMA="false",
               RUN_MIGRATIONS_ON_START="false", AI_DAILY_TURN_BUDGET=DAILY_TURNS, CHROMA_PERSIST_DIR="./chroma_data")
    if settings.CRM_EMAIL_AUTH:
        # Staff sign in by email. A version from before that would still accept the shared key, on the same database.
        env.update(ADMIN_API_KEY=secrets.token_urlsafe(48), CRM_STAFF="")
    return env


def unpack(archive: bytes, target: Path) -> Path:
    """The backend of a GitHub archive (everything sits in one folder named after the commit), and nothing else."""
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            inside = member.name.partition("/")[2]
            if inside.startswith(_NEEDED):
                member.name = inside
                tar.extract(member, target, filter="data")
    return target / "backend"


def _libraries(folder: Path) -> list[str]:
    lines = (folder / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return sorted(text for line in lines if (text := line.partition("#")[0].strip()))


def _behind_live(pid: int) -> None:
    """Live students come first: the other process waits for the processor and is ended first if memory runs out."""
    try:
        os.setpriority(os.PRIO_PROCESS, pid, 10)
        Path(f"/proc/{pid}/oom_score_adj").write_text("1000", encoding="ascii")
    except OSError:
        logger.warning("Testing version runs with the same priority as the live version.")


def _free_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestingVersion:
    __test__ = False       # not a test class, whatever its name says to pytest

    def __init__(self) -> None:
        self.port = 0
        self._task: asyncio.Task | None = None
        self._process: asyncio.subprocess.Process | None = None
        self._folder: Path | None = None
        self._client: httpx.AsyncClient | None = None

    def start(self) -> None:
        if commit() and self._task is None:
            self._task = asyncio.create_task(self._run(commit()), name="testing-version")
        elif os.getenv("TESTING_COMMIT", "").strip() and not commit():
            logger.warning("Testing version not started: TESTING_COMMIT is not a full commit id.")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        await self._end_process()
        if self._client:
            await self._client.aclose()
            self._client = None
        if self._folder:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._folder = None

    async def _end_process(self) -> None:
        process, self._process = self._process, None
        if process and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 12)
            except TimeoutError:
                process.kill()
                await process.wait()

    async def _fetch(self, sha: str) -> Path:
        slug = os.getenv("RENDER_GIT_REPO_SLUG", "").strip()
        if not _SLUG.fullmatch(slug):
            raise RuntimeError("RENDER_GIT_REPO_SLUG does not name a repository")
        async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
            answer = await client.get(f"https://codeload.github.com/{slug}/tar.gz/{sha}")
            answer.raise_for_status()
        self._folder = Path(tempfile.mkdtemp(prefix="testing-version-"))
        return await asyncio.to_thread(unpack, answer.content, self._folder)

    async def _run(self, sha: str) -> None:
        try:
            await asyncio.sleep(START_AFTER)
            folder = await self._fetch(sha)
            if await asyncio.to_thread(_libraries, folder) != await asyncio.to_thread(_libraries, BACKEND):
                logger.warning("Testing version not started: it needs other libraries than the live version.")
                return
            for attempt in range(1, ATTEMPTS + 1):
                self.port = _free_port()
                self._process = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port),
                    "--no-access-log", cwd=folder, env=_environment(self.port))
                _behind_live(self._process.pid)
                logger.info("Testing version %s started (attempt %d).", sha[:7], attempt)
                code = await self._process.wait()
                logger.warning("Testing version stopped with code %s.", code)
                await asyncio.sleep(10 * attempt)
            logger.warning("Testing version given up after %d attempts; the live version is not affected.", ATTEMPTS)
        except asyncio.CancelledError:
            raise
        except Exception as err:
            logger.warning("Testing version not started: %s", type(err).__name__)

    async def answer(self, request: Request, path: str) -> Response:
        """Hand one request to the testing version and pass its answer on as it arrives (chat answers are streamed)."""
        if not self._process or self._process.returncode is not None:
            return _not_ready()
        if self._client is None:
            self._client = httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(None, connect=3.0),
                                             limits=httpx.Limits(max_connections=50, max_keepalive_connections=10))
        # No compression in between: the live version compresses once, for the browser.
        headers = [(k, v) for k, v in request.headers.items()
                   if k not in _NOT_PASSED_ON and k != "accept-encoding"] + [("accept-encoding", "identity")]
        url = httpx.URL(scheme="http", host="127.0.0.1", port=self.port, path="/" + path,
                        query=request.url.query.encode())
        try:
            upstream = await self._client.send(
                self._client.build_request(request.method, url, headers=headers, content=await request.body()),
                stream=True)
        except httpx.TransportError:
            return _not_ready()

        async def body() -> AsyncIterator[bytes]:
            try:
                async for part in upstream.aiter_raw():
                    yield part
            finally:                       # also when the student closes the page in the middle of an answer
                await upstream.aclose()

        response = StreamingResponse(body(), upstream.status_code, background=BackgroundTask(upstream.aclose))
        for name, value in upstream.headers.multi_items():
            if name not in _NOT_PASSED_ON and not name.startswith("access-control-") and name != "vary":
                response.headers.append(name, value)
        return response


def _not_ready() -> JSONResponse:
    return JSONResponse({"detail": "The testing version is not running yet. Please try again in a minute."}, 503,
                        headers={"Retry-After": "30"})


testing_version = TestingVersion()


def router() -> APIRouter | None:
    """The /testing addresses, or None when no testing version is set: they then do not exist (404)."""
    if not commit():
        return None
    routes = APIRouter(prefix=PREFIX, include_in_schema=False)

    @routes.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"])
    async def testing(request: Request, path: str) -> Response:
        return await testing_version.answer(request, path)

    return routes
