"""Consented staff tasks, transitions and access."""
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy import delete, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.session import get_database_url
from app.models.followup import FollowUp
from app.models.lead import ProspectiveLead
from app.schemas.followup import Change
from app.schemas.lead import LeadCreate
from app.services import followup_service as service, lead_service
from app.sru_agent.followup_topics import classify


@pytest.mark.parametrize("q,topic", [
    ("What is the placement median?", "Placement median"), ("How many placed?", "Students placed"),
    ("Hostel laundry cost", "Hostel laundry"), ("Is a campus visit accessible?", "Campus visits"),
    ("Any information?", "Other enquiries"), ("హాస్టల్", "Hostel facilities"),
    ("General admissions callback", "General callback"),
])
def test_topics(q, topic):
    assert classify(q) == topic


@pytest.mark.parametrize("fields", [
    {"action": "assign"}, {"action": "assign", "owner": "   "}, {"action": "assign", "owner": "123"},
    {"action": "resolve", "owner": "Owner"}, {"action": "reply", "phone": "123"},
])
def test_changes(fields):
    with pytest.raises(ValidationError):
        Change(version=1, **fields)


def test_order():
    task = FollowUp(version=1)
    def act(action, **kwargs):
        service.apply_action(task, Change(action=action, version=task.version, **kwargs))
    with pytest.raises(service.Conflict):
        act("reach")
    act("assign", owner=" Neha ")
    assert task.owner == "Neha"
    with pytest.raises(service.Conflict):
        act("resolve")
    act("reach")
    act("resolve")
    with pytest.raises(service.Conflict):
        act("assign", owner="Other")


def lead(phone, question):
    return LeadCreate(name="Asha Verma", phone=phone, metadata={
        "request_type": "callback", "consent": True, "update_questions": [question],
        "followup_topic": classify(question),
    })


def test_public_form_cannot_queue_questions():
    data = lead_service.public_submission(lead("9000012345", "Hostel meals?"))
    assert data.metadata == {"request_type": "callback", "consent": True}


async def test_requires_admin_key():
    from app.api.v1.admin import router
    app = FastAPI()
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        url = "/api/v1/admin/follow-ups"
        assert (await client.get(url)).status_code in {401, 403, 422}
        assert (await client.patch(f"{url}/{uuid4()}", json={"action": "reach", "version": 1})).status_code in {401, 403, 422}


async def test_queue_postgres():
    engine = create_async_engine(get_database_url())
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as db:
            try:
                if not await db.scalar(text("select to_regclass('public.counsellor_followups')")):
                    pytest.skip("Requires migrated test database")
            except (OSError, OperationalError):
                pytest.skip("Requires local PostgreSQL")
            phone = "9" + str(uuid4().int)[:9]
            identifier = (await lead_service.create_lead(db, lead(phone, "Hostel meals?"))).id
            try:
                for q in ("Hostel meals?", "Placement median?"):
                    assert (await lead_service.create_lead(db, lead(phone, q))).id == identifier
                tasks = list(await db.scalars(select(FollowUp).where(FollowUp.lead_id == identifier)))
                assert len(tasks) == 2
                owner = "Staff " + uuid4().hex
                one, two = tasks
                for task in tasks:
                    await service.update(db, task.id, Change(action="assign", owner=owner, version=1))
                result = await service.dashboard(db, "assigned", owner, 2, 1)
                assert len(result.items) == 1 and result.total == 2
                assert any(t.topic == "Placement median" and t.requests for t in result.topics)
                with pytest.raises(service.Conflict):
                    await service.update(db, one.id, Change(action="reach", version=1))
                await service.update(db, one.id, Change(action="wait", version=2))
                with pytest.raises(service.Conflict):
                    await service.update(db, one.id, Change(action="reach", version=3))
                for n, step in enumerate(["reply", "reach", "resolve"], 3):
                    await service.update(db, one.id, Change(action=step, version=n))
                assert (await service.dashboard(db, "resolved", owner, 1, 10)).items[0].phone == phone[-4:]
                await lead_service.cancel_lead(db, identifier)
                assert not (await service.dashboard(db, "all", owner, 1, 10)).items
                assert await service.update(db, two.id, Change(action="reach", version=2)) is None
            finally:
                await db.rollback()
                await db.execute(delete(ProspectiveLead).where(ProspectiveLead.id == identifier))
                await db.commit()
    finally:
        await engine.dispose()
