"""A page reopened in the instant an answer appears still shows that answer.

A turn is saved after the student has it. Reading the chat back waits, briefly, for a save that is still running.
"""

import asyncio
import json
import time
import uuid

import httpx
import pytest

import app.main
from app.sru_agent import router


async def _ask(client, sid, conv, text):
    seen = await client.post("/api/v1/agent/stream", headers={"X-Session-Id": sid},
                             json={"message": text, "session_id": sid, "conversation_id": conv})
    done = [json.loads(line[6:]) for line in seen.text.splitlines() if line.startswith("data: ")][-1]
    assert done["type"] == "done"
    return done


@pytest.mark.asyncio
async def test_the_last_answer_is_there_when_the_page_is_reopened_at_once(monkeypatch):
    save = router._on_turn_complete

    async def slow_save(*args, **kwargs):
        await asyncio.sleep(0.4)
        return await save(*args, **kwargs)

    monkeypatch.setattr(router, "_on_turn_complete", slow_save)
    sid, conv = f"reopen-{uuid.uuid4().hex}", str(uuid.uuid4())
    transport = httpx.ASGITransport(app=app.main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await _ask(client, sid, conv, "What are the mess timings?")
        context = (await client.get("/api/v1/agent/recovery-context", headers={"X-Session-Id": sid})).json()
        assert context["has_resumable_conversation"] and context["conversation_id"] == first["conversation_id"]

        second = await _ask(client, sid, first["conversation_id"], "Where is the gym?")
        chat = await client.get(f"/api/v1/conversations/{first['conversation_id']}", headers={"X-Session-Id": sid})
    assert [m["content"] for m in chat.json()["messages"] if m["role"] == "assistant"] == [
        first["answer"], second["answer"]]


@pytest.mark.asyncio
async def test_a_short_database_fault_does_not_split_the_chat(monkeypatch):
    """The page keeps the id it was given, so the answer is saved under that id even when the chat's row could not be
    made before the answer. It used to be saved as a second chat, and the student's page showed the first one empty."""
    from app.services import conversation_service

    find, calls = conversation_service.get_or_create_conversation, []

    async def down_once(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise ConnectionError("the database did not answer")
        return await find(*args, **kwargs)

    monkeypatch.setattr(conversation_service, "get_or_create_conversation", down_once)
    sid, conv = f"reopen-{uuid.uuid4().hex}", str(uuid.uuid4())
    transport = httpx.ASGITransport(app=app.main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await _ask(client, sid, conv, "What are the mess timings?")
        assert first["conversation_id"] == conv
        second = await _ask(client, sid, conv, "Where is the gym?")
        assert second["conversation_id"] == conv
        chat = await client.get(f"/api/v1/conversations/{conv}", headers={"X-Session-Id": sid})
        assert [m["content"] for m in chat.json()["messages"] if m["role"] == "assistant"] == [
            first["answer"], second["answer"]]

        # someone else's chat id is never taken over
        other = f"reopen-{uuid.uuid4().hex}"
        calls.clear()
        await _ask(client, other, conv, "What are the mess timings?")
        context = (await client.get("/api/v1/agent/recovery-context", headers={"X-Session-Id": other})).json()
        assert context["has_resumable_conversation"] and context["conversation_id"] != conv


@pytest.mark.asyncio
async def test_a_save_that_hangs_does_not_hold_the_page_back(monkeypatch):
    monkeypatch.setitem(router._turn_queues, "stuck", [("stuck-student-0001", "stuck")])
    started = time.monotonic()
    await router.turns_saved("stuck-student-0001", wait=0.2)
    assert 0.2 <= time.monotonic() - started < 1
    started = time.monotonic()
    await router.turns_saved("another-student-0001", "another-chat")   # someone else's save is not waited for
    assert time.monotonic() - started < 0.1
