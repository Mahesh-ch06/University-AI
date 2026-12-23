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
from app.services import crm_cleanup, crm_exports, crm_reports, crm_tracking, crm_work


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


async def thread(db, when):
    cid = uuid4()
    await db.execute(
        text(
            "INSERT INTO conversations(id,session_id,title,created_at,updated_at) VALUES(:id,:sid,'Test',:ts,:ts)"
        ),
        {"id": cid, "sid": uuid4().hex, "ts": when},
    )
    return cid


async def msg(db, cid, when, origin=None, edited=False):
    await db.execute(
        text("""INSERT INTO messages(id,conversation_id,role,content,metadata,created_at)
        VALUES(:id,:cid,'user','Test',cast(:meta as jsonb),:ts)"""),
        {
            "id": uuid4(),
            "cid": cid,
            "ts": when,
            "meta": json.dumps({"origin": origin, "superseded": edited}),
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
