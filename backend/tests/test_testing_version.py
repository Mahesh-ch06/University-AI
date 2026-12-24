"""A second version at /testing next to the live one (docs/119): off by default, exact commits only, never in the way."""

import io
import tarfile

import httpx
import pytest
from fastapi import FastAPI

from app import testing_version as tv

SHA = "a" * 40


@pytest.fixture
def version(monkeypatch):
    monkeypatch.setenv("TESTING_COMMIT", SHA)
    monkeypatch.setenv("RENDER_GIT_REPO_SLUG", "someone/some-repo")
    return tv.TestingVersion()


def _site(monkeypatch, version) -> httpx.AsyncClient:
    monkeypatch.setattr(tv, "testing_version", version)
    app = FastAPI()
    app.include_router(tv.router())
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://live")


def _archive(**files: str) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, text in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))
    return out.getvalue()


class _Running:
    returncode = None


@pytest.mark.parametrize("value", ["", "main", "feat/new", "a" * 39, "a" * 41, "g" * 40, "../../" + "a" * 40])
def test_only_a_full_commit_id_switches_it_on(monkeypatch, value):
    monkeypatch.setenv("TESTING_COMMIT", value)
    assert tv.commit() == ""
    assert tv.router() is None


def test_the_live_app_has_no_testing_address_by_default():
    from app.main import app
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/testing")]


def test_the_other_process_shares_the_settings_but_not_the_memory_or_the_database_structure(monkeypatch):
    monkeypatch.setenv("TESTING_COMMIT", SHA)
    monkeypatch.setenv("REDIS_URL", "redis://live")
    monkeypatch.setenv("GEMINI_API_KEY", "same-key")
    monkeypatch.setenv("CHROMA_PERSIST_DIR", "/live/chroma")
    env = tv._environment(9999)
    assert env["GEMINI_API_KEY"] == "same-key"
    assert env["REDIS_URL"] == "" and env["PORT"] == "9999"
    assert env["RUN_MIGRATIONS_ON_START"] == env["AUTO_CREATE_SCHEMA"] == "false"
    assert env["CHROMA_PERSIST_DIR"] == "./chroma_data"
    assert "TESTING_COMMIT" not in env             # it must not start a third version


def test_with_email_sign_in_the_old_shared_key_opens_nothing_in_the_other_process(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "old-shared-key")
    monkeypatch.setenv("CRM_STAFF", '{"named": "old-key"}')
    assert tv._environment(9999)["ADMIN_API_KEY"] == "old-shared-key"
    monkeypatch.setattr(tv.settings, "CRM_EMAIL_AUTH", True)
    env = tv._environment(9999)
    assert len(env["ADMIN_API_KEY"]) > 40 and env["ADMIN_API_KEY"] != "old-shared-key"
    assert env["CRM_STAFF"] == ""


def test_only_the_backend_is_unpacked_and_nothing_lands_outside(tmp_path):
    folder = tv.unpack(_archive(**{
        "repo-aaa/backend/requirements.txt": "x==1", "repo-aaa/prompts/p.md": "p", "repo-aaa/docs/d.md": "d",
        "repo-aaa/frontend/package.json": "{}"}), tmp_path)
    assert (folder / "requirements.txt").read_text() == "x==1"
    assert (tmp_path / "prompts/p.md").exists()
    assert not (tmp_path / "docs").exists() and not (tmp_path / "frontend").exists()
    with pytest.raises(tarfile.FilterError):
        tv.unpack(_archive(**{"repo-aaa/backend/../../../outside.txt": "no"}), tmp_path)
    assert not (tmp_path.parent / "outside.txt").exists()


def test_comments_in_the_requirements_do_not_count_as_other_libraries(tmp_path):
    (tmp_path / "requirements.txt").write_text("# note\nb==2\n\na==1   # why\n")
    assert tv._libraries(tmp_path) == ["a==1", "b==2"]


async def test_a_version_that_needs_other_libraries_is_not_started(monkeypatch, version, tmp_path, caplog):
    (tmp_path / "requirements.txt").write_text("something-new==1.0\n")

    async def fetch(sha):
        return tmp_path

    monkeypatch.setattr(tv, "START_AFTER", 0)
    monkeypatch.setattr(version, "_fetch", fetch)
    await version._run(SHA)
    assert version._process is None
    assert "needs other libraries" in caplog.text


async def test_a_failed_download_leaves_the_live_version_alone(monkeypatch, version, caplog):
    async def fetch(sha):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(tv, "START_AFTER", 0)
    monkeypatch.setattr(version, "_fetch", fetch)
    await version._run(SHA)
    assert "not started: ConnectError" in caplog.text


async def test_until_it_runs_the_address_says_so(monkeypatch, version):
    async with _site(monkeypatch, version) as site:
        answer = await site.get("/testing/live")
    assert answer.status_code == 503 and "not running yet" in answer.json()["detail"]


async def test_a_request_is_handed_over_and_the_answer_comes_back(monkeypatch, version):
    seen = {}

    async def in_parts():
        yield b"data: "
        yield b"hello\n\n"

    async def other(request: httpx.Request) -> httpx.Response:
        seen.update(method=request.method, url=str(request.url), headers=request.headers, body=await request.aread())
        return httpx.Response(201, headers={"content-type": "text/event-stream", "x-from": "testing",
                                            "access-control-allow-origin": "*", "server": "uvicorn"},
                              content=in_parts())

    version._process, version.port = _Running(), 4321
    version._client = httpx.AsyncClient(transport=httpx.MockTransport(other))
    async with _site(monkeypatch, version) as site:
        answer = await site.post("/testing/api/v1/agent/stream?a=1&a=2", content=b'{"message":"hi"}',
                                 headers={"x-session-id": "s1", "x-forwarded-for": "10.0.0.1, 10.0.0.2"})
    assert answer.status_code == 201 and answer.text == "data: hello\n\n"
    assert answer.headers["x-from"] == "testing"
    # The live version answers the browser's cross-site questions; two answers would make the browser refuse both.
    assert "access-control-allow-origin" not in answer.headers and "server" not in answer.headers
    assert seen["url"] == "http://127.0.0.1:4321/api/v1/agent/stream?a=1&a=2"
    assert seen["method"] == "POST" and seen["body"] == b'{"message":"hi"}'
    assert seen["headers"]["x-session-id"] == "s1"
    assert seen["headers"]["x-forwarded-for"] == "10.0.0.1, 10.0.0.2"      # request limits still see the visitor
    assert seen["headers"]["accept-encoding"] == "identity"


async def test_a_version_that_stopped_answering_does_not_break_the_page(monkeypatch, version):
    def gone(request):
        raise httpx.ConnectError("refused")

    version._process, version.port = _Running(), 4321
    version._client = httpx.AsyncClient(transport=httpx.MockTransport(gone))
    async with _site(monkeypatch, version) as site:
        assert (await site.get("/testing/live")).status_code == 503
