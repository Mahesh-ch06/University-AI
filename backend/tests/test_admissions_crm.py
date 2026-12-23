"""Run CRM_TEST_DATABASE_URL against a dedicated, migrated disposable PostgreSQL database."""

import hashlib
import json
import os
import secrets
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pyotp
import pytest
import pytest_asyncio
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import settings
from app.schemas.crm import Batch, Confirm, Scope, Update
from app.schemas.lead import LeadAttribution
from app.services import (
    admin_service,
    crm_cleanup,
    crm_exports,
    crm_reports,
    crm_sources,
    crm_tracking,
    crm_work,
    lead_service,
)


def test_calendar_and_ingestion_contract():
    now = datetime(2026, 8, 2, 18, 30, tzinfo=UTC)
    assert crm_reports.bounds(None, None, now)[0].date() == date(2026, 8, 3)
    assert crm_reports.bounds(None, None, now - timedelta(microseconds=1))[
        0
    ].date() == date(2026, 8, 2)
    assert crm_reports.bounds(date(2026, 8, 2), date(2026, 8, 2), now)[1] == now
    with pytest.raises(HTTPException):
        crm_reports.bounds(date(2026, 8, 4), None, now)
    with pytest.raises(ValidationError):
        Batch(events=[{"id": uuid4(), "kind": "lead", "attribution": {}}])
    with pytest.raises(ValidationError):
        Batch(
            events=[
                {"id": uuid4(), "kind": "click", "action": "unknown", "attribution": {}}
            ]
        )
    with pytest.raises(ValidationError):
        Update(version=1, timezone="Missing/Time")


def test_a_message_keeps_its_page_without_a_visit_id(monkeypatch):
    """A chat whose browser refuses tracking (or an older widget) was counted under Unknown although its page came
    with the message. Only the page is kept: no visit, no referrer, no campaign."""
    monkeypatch.setattr(settings, "CRM_TRACKING", True)
    monkeypatch.setattr(settings, "CRM_HOSTS", "sru.edu.in,*.sru.edu.in")
    sent = {
        "page_url": "https://admission.sru.edu.in/fees/9876543210?utm_source=google",
        "channel": "widget",
        "referrer": "https://www.google.com/",
        "utm_source": "google",
    }
    assert crm_tracking.origin(LeadAttribution(**sent)) == {
        "host": "admission.sru.edu.in",
        "path": "/fees/_",
        "placement": "widget",
        "surface": "widget",
    }
    visit = LeadAttribution(**sent, visit_id=str(uuid4()))
    assert crm_tracking.origin(visit) == crm_tracking.dimensions(visit)
    # an unlisted site counts only when the browser itself says the message was sent from there
    other = LeadAttribution(page_url="https://preview.example.org/", channel="page")
    assert crm_tracking.origin(other) == {}
    assert crm_tracking.origin(other, "preview.example.org")["host"] == "preview.example.org"
    assert crm_tracking.origin(None) == crm_tracking.origin(LeadAttribution(channel="widget")) == {}
    monkeypatch.setattr(settings, "CRM_TRACKING", False)
    assert crm_tracking.origin(visit) == {}


@pytest.fixture
def identity(monkeypatch):
    key = secrets.token_urlsafe(32)
    seed = pyotp.random_base32()
    record = {
        "role": "admin",
        "key_sha256": hashlib.sha256(key.encode()).hexdigest(),
        "totp": seed,
    }
    monkeypatch.setattr(
        settings, "CRM_STAFF", json.dumps({"staff_" + uuid4().hex: record})
    )
    monkeypatch.setattr(settings, "CRM_CLEANUP", True)
    return key, seed


def test_shared_credential_cannot_authorise_cleanup(identity, monkeypatch):
    key, _ = identity
    assert crm_work.can_export_private(key)
    with pytest.raises(HTTPException):
        crm_cleanup.identity(settings.ADMIN_API_KEY)
    monkeypatch.setattr(settings, "CRM_CLEANUP", False)
    with pytest.raises(HTTPException):
        crm_cleanup.identity(key)


@pytest_asyncio.fixture(loop_scope="function")
async def db():
    url = os.environ.get("CRM_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set CRM_TEST_DATABASE_URL to an isolated migrated test database")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            trans = await conn.begin()
            try:
                async with AsyncSession(
                    bind=conn,
                    expire_on_commit=False,
                    join_transaction_mode="create_savepoint",
                ) as session:
                    yield session
            finally:
                await trans.rollback()
    finally:
        await engine.dispose()


async def thread(db, when, browser=None):
    cid = uuid4()
    await db.execute(
        text(
            "INSERT INTO conversations(id,session_id,title,created_at,updated_at) VALUES(:id,:sid,'Test',:ts,:ts)"
        ),
        {"id": cid, "sid": browser or uuid4().hex, "ts": when},
    )
    return cid


async def msg(db, cid, when, origin=None, edited=False, reply_on=None):
    meta = {"channel": reply_on} if reply_on else {"origin": origin, "superseded": edited}
    await db.execute(
        text("""INSERT INTO messages(id,conversation_id,role,content,metadata,created_at)
        VALUES(:id,:cid,:role,'Test',cast(:meta as jsonb),:ts)"""),
        {
            "id": uuid4(),
            "cid": cid,
            "ts": when,
            "role": "assistant" if reply_on else "user",
            "meta": json.dumps(meta),
        },
    )


async def lead(db, cid, meta):
    lid = uuid4()
    await db.execute(
        text("""INSERT INTO prospective_leads(id,conversation_id,name,phone,metadata,status,created_at)
        VALUES(:id,:cid,'Example','0000000000',cast(:meta as jsonb),'new',clock_timestamp())"""),
        {"id": lid, "cid": cid, "meta": json.dumps(meta)},
    )
    return lid


@pytest.mark.asyncio
async def test_open_click_chat_and_callback(db, monkeypatch):
    host = uuid4().hex + ".example.org"
    monkeypatch.setattr(settings, "CRM_HOSTS", host)
    monkeypatch.setattr(settings, "CRM_TRACKING", True)
    where = {
        "visit_id": str(uuid4()),
        "page_url": f"https://{host}/fees/private?token=secret",
        "channel": "widget",
        "placement": "sru-srbuddy-widget",
        "utm_source": "someone@example.org",
    }
    batch = Batch(
        events=[
            {
                "id": uuid4(),
                "kind": k,
                "action": "fees" if k == "click" else None,
                "attribution": where,
            }
            for k in ("seen", "launcher", "open", "open", "click", "click", "heartbeat")
        ]
    )
    await crm_tracking.ingest(db, batch)
    await crm_tracking.ingest(db, batch)
    origin = crm_tracking.dimensions(batch.events[0].attribution)
    assert origin["path"] == "/fees/_" and not origin["source"]
    now = datetime.now(UTC)
    cid = await thread(db, now - timedelta(days=17))
    for i in range(4):
        await msg(db, cid, now, origin, edited=i == 3)
    lid = await lead(
        db, cid, {"consent": True, "attribution": where, "request_type": "callback"}
    )
    result = await crm_reports.report(db, None, None, "host", host)
    t = result.total
    assert (
        t.opened,
        t.opens,
        t.clicked,
        t.clicks,
        t.chats,
        t.active,
        t.live,
        t.messages,
        t.leads,
        t.callbacks,
    ) == (1, 2, 1, 2, 1, 1, 1, 3, 1, 1)
    assert result.funnel["converted"] == result.funnel["discovered"] == 1
    assert result.sources[0].label == host
    await msg(db, cid, now - timedelta(days=2), origin)
    older = await thread(db, now - timedelta(days=3))
    await msg(db, older, now - timedelta(days=3), origin)
    result = await crm_reports.report(
        db,
        now.astimezone(crm_reports.IST).date() - timedelta(days=6),
        None,
        "placement",
        host,
    )
    assert (
        len(result.series) == 7
        and result.total.chats == 2
        and sum(m.chats for m in result.series) == 3
    )
    assert result.total.active == 1
    rows = await crm_exports.chats(
        db,
        settings.ADMIN_API_KEY,
        "json",
        True,
        None,
        None,
        result.start,
        result.end,
        host,
        None,
    )
    data = json.loads("".join([s async for s in rows.body_iterator]))
    assert len(data) == 2 and sum(len(c["messages"]) for c in data) == 5
    assert not any(m["content"] for c in data for m in c["messages"])
    update = Update(
        version=0,
        owner="Test",
        next_action="Call",
        note="Follow up",
        timezone="Asia/Kolkata",
        due_at=now,
    )
    timeline = await crm_work.update(db, lid, update, "test")
    assert timeline.work["version"] == 1 and any(
        i["kind"] == "Note" for i in timeline.items
    )
    with pytest.raises(HTTPException) as conflict:
        await crm_work.update(db, lid, update, "test")
    assert conflict.value.status_code == 409
    blocked = await lead(db, cid, {"consent": False})
    with pytest.raises(HTTPException):
        await crm_work.update(db, blocked, update, "test")


@pytest.mark.asyncio
async def test_every_chat_and_lead_names_its_source_and_each_count_opens_its_list(db):
    """The owner's dashboard showed "Unknown: 14 chatted". Those chats were older than source tracking, and the
    replies of tracked chats had no website either."""
    now = datetime.now(UTC)
    day = now - timedelta(days=40)  # a day of its own, away from what other tests save
    noon = datetime.combine(day.astimezone(crm_reports.IST).date(), datetime.min.time(), crm_reports.IST)
    noon += timedelta(hours=12)
    at = lambda minutes: noon + timedelta(minutes=minutes)  # noqa: E731
    await db.execute(text("DELETE FROM crm_events"))
    await db.execute(
        text("""INSERT INTO crm_events(id,visit_id,kind,host,surface,placement,path,occurred_at)
        VALUES(:id,:visit,'open','a.example.org','widget','widget','/',:ts)"""),
        {"id": uuid4(), "visit": uuid4(), "ts": noon},
    )
    a, b = ({"host": f"{x}.example.org", "path": "/", "surface": "widget"} for x in "ab")

    async def talk(*turns):
        """turns: (minute, page saved with the message, kind of page saved with the reply)"""
        cid = await thread(db, at(turns[0][0]))
        for minute, page, kind in turns:
            await msg(db, cid, at(minute), page)
            await msg(db, cid, at(minute) + timedelta(seconds=3), reply_on=kind or "none")
        return cid

    async def enquiry(cid, minute, page=None):
        lid = await lead(db, cid, {"attribution": {"page_url": page}} if page else {})
        await db.execute(
            text("UPDATE prospective_leads SET created_at=:ts WHERE id=:id"), {"ts": at(minute), "id": lid}
        )

    old_page = await talk((-60, None, "web"))
    await enquiry(old_page, -59)
    await talk((-50, None, "widget"))
    await talk((-40, None, None))
    moved = await talk((-5, None, "widget"), (5, a, "widget"), (6, None, "widget"), (9, b, "widget"))
    await enquiry(moved, 8)  # nearest message: 9, on b
    by_lead = await talk((20, None, "widget"))
    await enquiry(by_lead, 21, "https://c.example.org/fees")
    await talk((30, None, None))
    await talk((31, {"host": "Unknown", "visit_id": str(uuid4())}, None))

    date_ = day.astimezone(crm_reports.IST).date()
    result = await crm_reports.report(db, date_, date_, "host", "")
    rows = {m.label: (m.opened, m.chats, m.leads, m.replies) for m in result.sources}
    assert rows == {
        "a.example.org": (2, 1, 0, 3),  # one recorded visit, and the chat whose browser sent none
        "b.example.org": (0, 1, 1, 1),  # the same visit, four minutes later
        "c.example.org": (1, 1, 1, 1),
        crm_sources.PAGE: (0, 1, 1, 1),
        crm_sources.WIDGET: (0, 1, 0, 1),
        crm_sources.EARLIER: (0, 1, 0, 1),
        crm_sources.UNSHARED: (2, 2, 0, 2),
    }
    period = {"date_from": result.start, "until": result.end}
    for label, (_opened, chats, leads, _replies) in rows.items():
        listed = await admin_service.list_all_conversations(db, website=label, **period)
        assert listed.total == chats, label
        total, students = await lead_service.list_leads(db, website=label, **period)
        assert (total, {s.website for s in students}) == (leads, {label} if leads else set()), label
        alone = await crm_reports.report(db, date_, date_, "placement", label)
        assert (alone.total.chats, alone.total.leads) == (chats, leads), label
    shown = await admin_service.list_all_conversations(db, page_size=100, **period)
    assert {c.website for c in shown.conversations} == set(rows) - {"a.example.org"}  # `moved` ends on b
    assert (await admin_service.get_conversation_detail(db, moved)).website == "b.example.org"
    for group in crm_reports.GROUPS:
        labels = [m.label for m in (await crm_reports.report(db, date_, date_, group, "")).sources]
        assert labels and "Unknown" not in labels, group
    known = await crm_reports.sites(db)
    assert "a.example.org" in known and "c.example.org" in known and "Unknown" not in known


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case", ["success", "changed", "protected", "expired", "wrong", "rollback"]
)
async def test_cleanup(db, identity, case, monkeypatch):
    key, seed = identity
    when = datetime.now(UTC) - timedelta(days=4)
    cid = await thread(db, when)
    other = await thread(db, when)
    await msg(db, cid, when)
    if case == "protected":
        await lead(db, cid, {"consent": True})
    scope = Scope(
        resource="chats",
        conversation_id=cid,
        reason="retention",
        before=datetime.now(crm_reports.IST).date(),
    )
    impact = await crm_cleanup.preview(db, scope, key)
    if case == "protected":
        assert impact.protected == 1 and impact.counts == {"conversations": 0}
        return
    assert impact.counts == {"conversations": 1, "messages": 1}
    await db.commit()
    if case == "changed":
        await msg(db, cid, datetime.now(UTC))
    if case == "expired":
        await db.execute(
            text(
                "UPDATE crm_previews SET expires_at=now()-interval '1 hour' WHERE id=:id"
            ),
            {"id": impact.id},
        )
    code = pyotp.TOTP(seed).now()
    if case == "wrong":
        code = str((int(code) + 1) % 1000000).zfill(6)
    command = Confirm(
        scope=scope, id=impact.id, token=impact.token, code=code, phrase=impact.phrase
    )
    if case == "success":
        receipt = await crm_cleanup.confirm(db, command, key)
        assert receipt.counts == impact.counts
        assert await crm_cleanup.confirm(db, command, key) == receipt
    elif case == "rollback":

        async def fail(*args, **kwargs):
            raise RuntimeError("test transaction failure")

        monkeypatch.setattr(crm_cleanup, "audit", fail)
        with pytest.raises(RuntimeError):
            await crm_cleanup.confirm(db, command, key)
        await db.rollback()
    else:
        with pytest.raises(HTTPException) as exc:
            await crm_cleanup.confirm(db, command, key)
        assert exc.value.status_code == (403 if case == "wrong" else 409)
    assert (
        await db.scalar(
            text("SELECT count(*) FROM conversations WHERE id=:id"), {"id": other}
        )
        == 1
    )
    assert await db.scalar(
        text("SELECT count(*) FROM conversations WHERE id=:id"), {"id": cid}
    ) == int(case != "success")
    assert bool(
        await db.scalar(
            text("SELECT count(*) FROM messages WHERE conversation_id=:id"), {"id": cid}
        )
    ) == (case != "success")


@pytest.mark.asyncio
async def test_resolved_callback_stays_in_timeline_and_out_of_cleanup(db):
    old = datetime.now(UTC) - timedelta(days=90)
    cid = await thread(db, old)
    lid = await lead(db, cid, {"consent": True})
    params = {"lead": lid, "task": uuid4(), "old": old}
    await db.execute(
        text(
            "UPDATE prospective_leads SET status='lost', created_at=:old WHERE id=:lead"
        ),
        params,
    )
    scope = Scope(
        resource="lost_leads",
        before=datetime.now(crm_reports.IST).date(),
        reason="retention",
    )
    eligible, *_ = await crm_cleanup.inventory(db, scope)
    assert lid in eligible["ids"]

    await db.execute(
        text("""INSERT INTO counsellor_followups(id,lead_id,topic,question,created_at,resolved_at)
            VALUES(:task,:lead,'admission','What should I bring?',:old,:old)"""),
        params,
    )
    await db.execute(
        text("""INSERT INTO counsellor_followup_events(id,task_id,action,staff,note,created_at)
            VALUES(gen_random_uuid(),:task,'resolved','test','Documents discussed',:old)"""),
        params,
    )
    await db.execute(
        text("""INSERT INTO reviewed_answers(id,task_id,topic,question,answer,source,scope,owner,
            effective_from,expires_on,created_by)
            VALUES(gen_random_uuid(),:task,'admission','What should I bring?','Sample','Test','Test',
            'test',current_date,current_date+7,'test')"""),
        params,
    )
    timeline = await crm_work.history(db, lid)
    assert any(item["detail"] == "Documents discussed" for item in timeline.items)
    eligible, *_ = await crm_cleanup.inventory(db, scope)
    assert lid not in eligible["ids"]


@pytest.mark.asyncio
@pytest.mark.parametrize("retired", [True, False])
async def test_delayed_reply_does_not_recreate_a_removed_thread(monkeypatch, retired):
    """Only a conversation removed by cleanup is left alone. One whose first save failed still gets its turn."""
    from unittest.mock import AsyncMock, MagicMock

    from app.db import session as sessions
    from app.services import agent_bridge, conversation_service

    monkeypatch.setattr(settings, "CRM_CLEANUP", True)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.side_effect = [None, 1 if retired else None]
    create = AsyncMock(return_value=MagicMock(id=uuid4(), title="Sample"))
    save = AsyncMock()
    monkeypatch.setattr(sessions, "async_session_factory", lambda: session)
    monkeypatch.setattr(conversation_service, "get_or_create_conversation", create)
    monkeypatch.setattr(conversation_service, "add_message", save)
    await agent_bridge.agent_turn_logger("demo", str(uuid4()), "Sample", "Late reply", [])
    if retired:
        create.assert_not_awaited()
        session.commit.assert_not_awaited()
    else:
        assert save.await_count == 2
        session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_an_older_chat_takes_the_address_of_the_same_browser_and_a_chat_is_always_an_open(db):
    """23 December 2026: chats of srubuddy.in were saved without their page, and stood beside "Opened 0"."""
    day = datetime.now(UTC) - timedelta(days=50)
    start = datetime.combine(day.astimezone(crm_reports.IST).date(), datetime.min.time(), crm_reports.IST)
    at = lambda minutes: start + timedelta(hours=12, minutes=minutes)  # noqa: E731
    await db.execute(text("DELETE FROM crm_events"))
    await db.execute(
        text("""INSERT INTO crm_events(id,visit_id,kind,host,surface,placement,path,occurred_at)
        VALUES(:id,:visit,'open','other.example.org','page','page','/',:ts)"""),
        {"id": uuid4(), "visit": uuid4(), "ts": at(0)},
    )
    own = {"host": "own.example.org", "path": "/", "surface": "page"}
    student, reader = uuid4().hex, uuid4().hex

    old = await thread(db, at(-90), student)  # before tracking: only the kind of page was saved
    await msg(db, old, at(-90))
    await msg(db, old, at(-89), reply_on="web")
    enquiry = await lead(db, old, {})
    await db.execute(text("UPDATE prospective_leads SET created_at=:ts WHERE id=:id"), {"ts": at(-88), "id": enquiry})
    button = await thread(db, at(-80), student)  # the button on a website is another place: never guessed
    await msg(db, button, at(-80))
    await msg(db, button, at(-79), reply_on="widget")
    now = await thread(db, at(10), student)  # no visit id was sent
    for minute in (10, 25, 50, 95):  # 95 is a second visit: more than 30 minutes later
        await msg(db, now, at(minute), own)
    lost = await thread(db, at(20), reader)  # a visit whose "open" never arrived
    for minute in (20, 70):
        await msg(db, lost, at(minute), {**own, "visit_id": "7d1c4a52-8a53-4f0e-9a57-0c6f3f0f5b11"})

    date_ = start.date()
    result = await crm_reports.report(db, date_, date_, "host", "")
    rows = {m.label: (m.opened, m.chats, m.leads) for m in result.sources}
    assert rows == {
        "other.example.org": (1, 0, 0),
        "own.example.org": (4, 2, 1),
        crm_sources.WIDGET: (0, 1, 0),
    }
    assert (result.total.opened, result.total.chats) == (5, 2)
    assert (result.funnel["opened"], result.funnel["chatted"]) == (1, 0)  # only visits followed from the start
    period = {"date_from": result.start, "until": result.end}
    assert (await admin_service.list_all_conversations(db, website="own.example.org", **period)).total == 3
    _, students = await lead_service.list_leads(db, website="own.example.org", **period)
    assert [s.website for s in students] == ["own.example.org"]
