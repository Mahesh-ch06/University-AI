"""Finding 7 (Dec 2026 audit): a failed edit hid the original chat.

The edited message and everything after it were archived BEFORE the new answer existed, so a failed answer, a
disconnect or a refresh left the student without the original turn and with its state gone. Now the original stays
visible and its state recoverable until the replacement is saved (in the same database transaction); a failed edit
puts everything back and can be retried; a duplicate of a saved edit is refused; and an edit still never repeats a
callback or visit request. Through /agent/stream with the test PostgreSQL database and a fake model.
"""
import asyncio
import json
import uuid

import pytest

import app.main  # noqa: F401  (wires the turn logger, conversation resolver and history loader)
from app.sru_agent import agent, memory
from app.sru_agent import router as agent_router

from tests.test_v4171_reply_and_edit import Recorder, _saved, _student  # noqa: F401  (shared fake model / helpers)

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture(autouse=True)
async def _fresh_db_connections():
    from app.db.session import engine
    await engine.dispose(close=False)
    yield
    await engine.dispose(close=False)


@pytest.fixture(autouse=True)
def production_wiring():
    """The production conversation resolver and turn logger (another test may have left fakes installed)."""
    from app.services.agent_bridge import wire_agent_callbacks
    prev = (agent_router._conversation_resolver, agent_router._on_turn_complete)
    wire_agent_callbacks()
    yield
    agent_router._conversation_resolver, agent_router._on_turn_complete = prev


@pytest.fixture
def model(monkeypatch):
    rec = Recorder()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: rec)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")
    return rec


class FakeRequest:
    """A browser that goes away after `stay_for` checks (start, after the lock, then one per streamed event)."""

    def __init__(self, stay_for: int):
        self.left = stay_for

    async def is_disconnected(self):
        self.left -= 1
        return self.left < 0


async def _turn(sid, msg, conv=None, request=None, **kw):
    req = agent_router.AgentRequest(session_id=sid, message=msg, conversation_id=conv, **kw)
    resp = await agent_router.agent_stream(req, request)
    events = []
    async for chunk in resp.body_iterator:
        for line in str(chunk).splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    for _ in range(200):
        if not agent_router._turn_queues:
            break
        await asyncio.sleep(0.05)
    await asyncio.sleep(0.3)
    return events


def _fail_before_done(monkeypatch):
    """The model's answer fails after the turn already changed the state (marks read from the new text)."""
    real = agent_router.run_agent

    async def failing(*args, **kwargs):
        async for ev in real(*args, **kwargs):
            if ev["type"] == "done":
                yield {"type": "error", "detail": "The answer could not be completed. Please try again."}
                return
            yield ev
    monkeypatch.setattr(agent_router, "run_agent", failing)
    return lambda: monkeypatch.setattr(agent_router, "run_agent", real)


async def _start(sid):
    t1 = (await _turn(sid, "Just show the B.Tech CSE fee", source="button"))[-1]
    conv = t1["conversation_id"]
    t2 = (await _turn(sid, "my marks are 870 out of 1000", conv))[-1]
    assert t2["type"] == "done" and (await memory.get_profile(sid)).get("percent") == 87.0
    return conv, t2


async def _rows(conv):
    """Every stored message of the conversation, archived ones included."""
    from sqlalchemy import select
    from app.db.session import async_session_factory
    from app.models.message import Message
    async with async_session_factory() as db:
        return (await db.execute(select(Message).where(Message.conversation_id == uuid.UUID(conv))
                                 .order_by(Message.created_at))).scalars().all()


async def _visible_user_texts(sid, conv):
    saved = await _saved(sid, conv)
    return [m.content for m in saved.messages if m.role == "user"], saved


async def test_failed_generation_keeps_the_original_and_a_retry_then_succeeds_once(model, monkeypatch):
    sid = await _student()
    conv, t2 = await _start(sid)
    history_before = [h["text"] for h in await memory.get_history(sid, conv)]

    undo = _fail_before_done(monkeypatch)
    failed = await _turn(sid, "my marks are 950 out of 1000", conv, edit_of=t2["user_message_id"])
    undo()
    assert failed[-1]["type"] == "error"

    # refresh: the original turn is still there, nothing archived, nothing half-saved
    users, saved = await _visible_user_texts(sid, conv)
    assert users == ["Just show the B.Tech CSE fee", "my marks are 870 out of 1000"]
    assert not any((m.metadata_ or {}).get("superseded") for m in await _rows(conv))
    assert len([m for m in saved.messages if m.role == "assistant"]) == 2
    # its state is back: marks, history and the edit snapshot of the original turn
    assert (await memory.get_profile(sid)).get("percent") == 87.0
    assert [h["text"] for h in await memory.get_history(sid, conv)] == history_before
    assert (await memory.get_turn_snapshot(sid, conv))["turn_id"] == t2["user_message_id"]

    # successful retry of the same edit
    ok = await _turn(sid, "my marks are 950 out of 1000", conv, edit_of=t2["user_message_id"])
    assert ok[-1]["type"] == "done", ok[-1]
    assert (await memory.get_profile(sid)).get("percent") == 95.0
    users, saved = await _visible_user_texts(sid, conv)
    assert users == ["Just show the B.Tech CSE fee", "my marks are 950 out of 1000"]
    original = next(m for m in saved.messages if str(m.id) == t2["user_message_id"]) if any(
        str(m.id) == t2["user_message_id"] for m in saved.messages) else None
    assert original is None                                       # archived (not shown), never deleted:

    async def archived():
        from sqlalchemy import select
        from app.db.session import async_session_factory
        from app.models.message import Message
        async with async_session_factory() as db:
            row = (await db.execute(select(Message).where(Message.id == uuid.UUID(t2["user_message_id"])))).scalar()
            return row.metadata_
    meta = await archived()
    assert meta["superseded"] is True and meta["superseded_by"] == ok[-1]["user_message_id"]

    # a duplicate of the same edit (double tap, resend after a timeout) is refused and saves nothing
    dup = await _turn(sid, "my marks are 950 out of 1000", conv, edit_of=t2["user_message_id"])
    assert dup[-1]["type"] == "error" and dup[-1].get("code") == "message_action"
    users, _ = await _visible_user_texts(sid, conv)
    assert users.count("my marks are 950 out of 1000") == 1


async def test_disconnect_during_the_edited_answer_keeps_the_original(model, monkeypatch):
    sid = await _student()
    conv, t2 = await _start(sid)
    monkeypatch.setattr(agent_router.security, "ai_turn_refusal", _no_refusal)
    left = await _turn(sid, "my marks are 950 out of 1000", conv, request=FakeRequest(stay_for=2),
                       edit_of=t2["user_message_id"])
    assert not left or left[-1]["type"] != "done"
    users, saved = await _visible_user_texts(sid, conv)
    assert users == ["Just show the B.Tech CSE fee", "my marks are 870 out of 1000"]
    assert not any((m.metadata_ or {}).get("superseded") for m in await _rows(conv))
    assert (await memory.get_profile(sid)).get("percent") == 87.0
    assert (await memory.get_turn_snapshot(sid, conv))["turn_id"] == t2["user_message_id"]
    # and it can be edited again once the student is back
    ok = await _turn(sid, "my marks are 950 out of 1000", conv, edit_of=t2["user_message_id"])
    assert ok[-1]["type"] == "done" and (await memory.get_profile(sid)).get("percent") == 95.0


async def test_an_edit_still_never_repeats_a_callback_after_a_failed_attempt(model, monkeypatch):
    sid = await _student()
    conv, t2 = await _start(sid)
    await memory.mark_turn_snapshot(sid, conv, action_done=True)         # that turn saved a callback request
    undo = _fail_before_done(monkeypatch)
    refused = await _turn(sid, "my marks are 950 out of 1000", conv, edit_of=t2["user_message_id"])
    undo()
    assert refused[-1]["type"] == "error" and "can't undo" in refused[-1]["detail"]
    users, _ = await _visible_user_texts(sid, conv)
    assert users == ["Just show the B.Tech CSE fee", "my marks are 870 out of 1000"]


async def _no_refusal(_request, _session_id):
    return None
