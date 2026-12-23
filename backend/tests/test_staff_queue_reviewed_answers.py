"""The staff side of a callback request and the answers staff review (docs/116: STAFF-01, 05, 06, 07, 09, 10).

Everything goes through the admin API with the disposable test database. The names and numbers are made up."""
import logging
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, func, select, text

from app.api.v1.admin import router
from app.config import settings
from app.db.session import async_session_factory
from app.models.followup import FollowUp, ReviewedAnswer
from app.models.lead import ProspectiveLead as Lead
from app.sru_agent import reviewed
from tests.journeys import Chat, phone, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

SUNDAY = "What is on Sunday’s canteen menu?"
API = "/api/v1/admin"


@pytest.fixture
async def staff(public_chat):  # noqa: F811
    app = FastAPI()
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"X-Admin-Key": settings.ADMIN_API_KEY}) as client:
        client.mark = "Staff " + "".join(chr(97 + int(c, 16)) for c in uuid4().hex[:10])     # one owner per test
        yield client
    async with async_session_factory() as db:
        await db.execute(delete(ReviewedAnswer))
        await db.commit()
    reviewed.refresh()


@pytest.fixture
async def request_(public_chat, staff):  # noqa: F811
    """A student asked about Sunday's canteen menu and confirmed the call."""
    number = phone()
    chat = Chat()
    await chat.say(SUNDAY)
    await chat.confirm((await chat.say("Call me back")).offer, name="Asha Verma", number=number)
    async with async_session_factory() as db:
        task = await db.scalar(select(FollowUp).join(Lead).where(Lead.phone.like(f"%{number}")))
    yield task, number
    async with async_session_factory() as db:
        await db.execute(delete(Lead).where(Lead.phone.like(f"%{number}")))
        await db.commit()


async def change(client, task_id, version, action, **fields):
    return await client.patch(f"{API}/follow-ups/{task_id}", json={"action": action, "version": version, **fields})


async def queue(staff, **params):
    answer = await staff.get(f"{API}/follow-ups", params=params)
    assert answer.status_code == 200 and answer.headers["cache-control"] == "no-store"
    return answer.json()


async def test_the_whole_life_of_a_request(staff, request_):                                          # STAFF-05
    task, number = request_
    for version, (action, fields) in enumerate([
            ("assign", {"owner": staff.mark}), ("wait", {}), ("reply", {}), ("reach", {}), ("resolve", {})], 1):
        assert (await change(staff, task.id, version, action, **fields)).status_code == 200
        shown = (await queue(staff, status="all", owner=staff.mark))["items"][0]
        # the counsellor needs the number to call; once the request is resolved only the last digits are left
        assert shown["phone"] == (number[-4:] if action == "resolve" else number)
        assert shown["owner"] == staff.mark and shown["question"] == SUNDAY and "Sunday" in shown["detail"]
    times = [shown[k] for k in ("created_at", "assigned_at", "waiting_at", "replied_at", "reached_at", "resolved_at")]
    assert all(times) and times == sorted(times) and number not in str(shown)
    assert [e["action"] for e in shown["history"]] == ["assign", "wait", "reply", "reach", "resolve"]
    assert all(e["staff"] == staff.mark for e in shown["history"])


async def test_a_stale_change_is_reported_and_the_first_one_stays(staff, request_):
    task, _ = request_
    assert (await change(staff, task.id, 1, "assign", owner=staff.mark)).status_code == 200
    late = await change(staff, task.id, 1, "assign", owner="Someone Else")
    assert late.status_code == 409 and "latest status" in late.json()["detail"]
    item = (await queue(staff, status="all", owner=staff.mark))["items"][0]
    assert item["owner"] == staff.mark and len(item["history"]) == 1


async def test_a_wrong_topic_is_corrected_with_a_reason_and_a_name(staff, request_):
    task, _ = request_
    await change(staff, task.id, 1, "assign", owner=staff.mark)
    for incomplete in ({"topic": "Hostel meals"}, {"topic": "Hostel meals", "note": "Asked about the mess"},
                       {"topic": "Not a topic", "note": "Reason", "staff": staff.mark}):
        assert (await change(staff, task.id, 2, "topic", **incomplete)).status_code == 422
    fixed = await change(staff, task.id, 2, "topic", topic="Hostel meals", note="The student means the mess", staff=staff.mark)
    assert fixed.status_code == 200 and fixed.json()["question"] == SUNDAY      # the student's words stay
    by_topic = await queue(staff, status="all", owner=staff.mark, topic="Hostel meals")
    assert by_topic["total"] == 1 and (await queue(staff, status="all", owner=staff.mark, topic="Campus food"))["total"] == 0
    event = by_topic["items"][0]["history"][-1]
    assert (event["old_value"], event["new_value"], event["note"], event["staff"]) == (
        "Campus food", "Hostel meals", "The student means the mess", staff.mark)


async def test_filters_and_their_counts_agree(staff, request_):
    task, _ = request_
    await change(staff, task.id, 1, "assign", owner=staff.mark)
    assert (await queue(staff, status="assigned", owner=staff.mark))["total"] == 1
    assert (await queue(staff, status="waiting", owner=staff.mark))["total"] == 0
    assert (await queue(staff, status="open", owner=staff.mark, min_days=3))["total"] == 0
    async with async_session_factory() as db:
        await db.execute(text("update counsellor_followups set created_at = created_at - interval '4 days' where id = :id"),
                         {"id": task.id})
        await db.commit()
    aged = await queue(staff, status="open", owner=staff.mark, min_days=3, topic="Campus food")
    assert aged["total"] == 1 == len(aged["items"]) and aged["counts"]["assigned"] == 1
    assert (await queue(staff, status="open", owner=staff.mark, min_days=7))["total"] == 0


async def test_nobody_without_the_key_gets_in(staff, request_, caplog):                               # STAFF-07
    task, number = request_
    caplog.set_level(logging.INFO)
    staff.headers.pop("X-Admin-Key")
    for method, url, body in (("GET", "follow-ups", None), ("PATCH", f"follow-ups/{task.id}", {"action": "reach", "version": 1}),
                              ("GET", "reviewed-answers", None), ("POST", "reviewed-answers", {}),
                              ("PATCH", f"reviewed-answers/{uuid4()}", {"action": "approve", "version": 1, "staff": "Neha"})):
        for key in ({}, {"X-Admin-Key": "wrong"}):
            answer = await staff.request(method, f"{API}/{url}", json=body, headers=key)
            assert answer.status_code in (401, 403, 422) and SUNDAY not in answer.text and number[-4:] not in answer.text
    assert number not in caplog.text and "Asha Verma" not in caplog.text


# ---- reviewed answers ------------------------------------------------------------------------------------------------

def draft(staff, **fields):
    day = reviewed.today()
    return {"topic": "Campus food", "question": "What is on the canteen menu on Sundays?",
            "answer": "On Sundays the canteen serves veg biryani, chicken biryani and curd rice.",
            "source": "Email from the canteen office, test data", "scope": "the main canteen", "owner": "Canteen Manager",
            "effective_from": str(day), "expires_on": str(day + timedelta(days=10)), "staff": staff.mark, **fields}


async def test_an_answer_is_used_only_after_approval_and_only_until_it_expires(staff, request_, monkeypatch):
    task, _ = request_
    note = await change(staff, task.id, 1, "note", note="Canteen office says biryani and curd rice on Sundays", staff=staff.mark)
    assert note.status_code == 200
    assert "curd rice" not in (await Chat().say(SUNDAY)).text                    # a private note is never an answer
    made = await staff.post(f"{API}/reviewed-answers", json=draft(staff, task_id=str(task.id)))
    assert made.status_code == 201 and made.json()["status"] == "draft" and made.json()["live"] is False
    assert "curd rice" not in (await Chat().say(SUNDAY)).text                    # neither is a draft
    answer = made.json()
    url = f"{API}/reviewed-answers/{answer['id']}"
    done = await staff.patch(url, json={"action": "approve", "version": 1, "staff": staff.mark})
    assert done.json()["live"] is True and done.json()["approved_by"] == staff.mark

    shown = await Chat().say(SUNDAY)
    assert "curd rice" in shown.text and "the main canteen" in shown.text and shown.offer is None
    assert str(reviewed.today().year) in shown.text or str(reviewed.today().year + 1) in shown.text
    assert shown.done["sources"][0]["title"] == "Email from the canteen office, test data"
    for other in ("What is on Monday’s canteen menu?", "What is on the hostel mess menu on Sunday?", "Is the canteen closed on Sunday?"):
        assert "curd rice" not in (await Chat().say(other)).text, other           # only for the same question

    today = reviewed.today()
    monkeypatch.setattr(reviewed, "today", lambda: today + timedelta(days=11))   # the copy in memory is still there
    late = await Chat().say(SUNDAY)
    assert "curd rice" not in late.text and "hasn’t confirmed" in late.text
    listed = (await staff.get(f"{API}/reviewed-answers")).json()
    assert next(a for a in listed if a["id"] == answer["id"])["live"] is False


async def test_withdrawing_an_answer_works_at_once(staff):
    made = (await staff.post(f"{API}/reviewed-answers", json=draft(staff))).json()
    url = f"{API}/reviewed-answers/{made['id']}"
    await staff.patch(url, json={"action": "approve", "version": 1, "staff": staff.mark})
    assert "curd rice" in (await Chat().say(SUNDAY)).text
    assert (await staff.patch(url, json={"action": "withdraw", "version": 1, "staff": staff.mark})).status_code == 409
    gone = await staff.patch(url, json={"action": "withdraw", "version": 2, "staff": staff.mark})
    assert gone.json()["status"] == "withdrawn" and "curd rice" not in (await Chat().say(SUNDAY)).text


@pytest.mark.parametrize("missing", ["source", "scope", "owner", "effective_from", "expires_on", "staff"])
async def test_an_answer_needs_its_source_scope_owner_and_dates(staff, missing):
    body = draft(staff)
    del body[missing]
    assert (await staff.post(f"{API}/reviewed-answers", json=body)).status_code == 422
    async with async_session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(ReviewedAnswer)) == 0


async def test_an_answer_cannot_end_before_it_starts_or_be_approved_after_it_ended(staff):
    day = reviewed.today()
    wrong = draft(staff, effective_from=str(day), expires_on=str(day - timedelta(days=1)))
    assert (await staff.post(f"{API}/reviewed-answers", json=wrong)).status_code == 422
    old = draft(staff, effective_from=str(day - timedelta(days=9)), expires_on=str(day - timedelta(days=1)))
    made = (await staff.post(f"{API}/reviewed-answers", json=old)).json()
    late = await staff.patch(f"{API}/reviewed-answers/{made['id']}", json={"action": "approve", "version": 1, "staff": staff.mark})
    assert late.status_code == 409


async def test_a_reviewed_answer_never_opens_the_fee_gate(staff):
    """A protected fee stays protected, whoever wrote it down."""
    made = (await staff.post(f"{API}/reviewed-answers", json=draft(
        staff, topic="Fees", question="What is the B.Tech CSE fee?", answer="The B.Tech CSE fee is ₹1,23,456 a year for everyone."))).json()
    await staff.patch(f"{API}/reviewed-answers/{made['id']}", json={"action": "approve", "version": 1, "staff": staff.mark})
    shown = await Chat().say("What is the B.Tech CSE fee?")
    assert "1,23,456" not in shown.everything and shown.phone_form
