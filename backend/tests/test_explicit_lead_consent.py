"""The mobile needed for a quote is separate from permission to contact a student."""
import asyncio
import uuid
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.schemas.lead import PublicLeadCreate
from app.sru_agent import contact_leads, memory, router, tools

PHONE = "9000000021"


@pytest.mark.parametrize("metadata", [
    None, {}, {"consent": False}, {"consent_given": 1}, {"consent": "true"},
    {"consent": False, "consent_given": True}, {"consent_given": False, "request_type": "callback"},
])
def test_public_form_requires_an_unambiguous_opt_in(metadata):
    with pytest.raises(ValidationError, match="consent"):
        PublicLeadCreate(name="Asha Verma", phone=PHONE, metadata=metadata)


@pytest.mark.parametrize("body", [{"lead": {"consent": True}}, {"phone": PHONE, "lead": {"consent": 1}}])
def test_contact_opt_in_requires_the_submitted_number_and_true(body):
    with pytest.raises(ValidationError):
        router.ProfileUpdate(session_id=uuid.uuid4().hex, **body)


@pytest.mark.asyncio
async def test_remember_phone_is_profile_only(monkeypatch):
    save = AsyncMock(return_value={"id": "synthetic"})
    monkeypatch.setattr(tools, "_lead_saver", save)
    sid = uuid.uuid4().hex
    await tools.tool_remember_student_details({"phone": PHONE}, {
        "session_id": sid, "message": f"My number is {PHONE}, please don't call me"})
    assert (await memory.get_profile(sid))["phone"] == PHONE
    await contact_leads.ensure(sid)
    save.assert_not_called()


@pytest.mark.asyncio
async def test_form_replay_saves_one_lead(monkeypatch):
    save = AsyncMock(return_value={"id": "synthetic"})
    monkeypatch.setattr(tools, "_lead_saver", save)
    body = router.ProfileUpdate(session_id=uuid.uuid4().hex, phone=PHONE, lead={"consent": True, "reason": "fee"})
    results = await asyncio.gather(router.update_profile(body), router.update_profile(body))
    assert all(r["lead_saved"] for r in results)
    save.assert_awaited_once()


@pytest.mark.asyncio
async def test_deferred_consent_does_not_transfer_to_another_number(monkeypatch, caplog):
    save = AsyncMock(side_effect=RuntimeError("private form contents"))
    monkeypatch.setattr(tools, "_lead_saver", save)
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, phone=PHONE)
    await contact_leads.share(sid)
    await memory.update_profile(sid, phone="9000000022")
    await contact_leads.ensure(sid)
    save.assert_awaited_once()
    assert "private form contents" not in caplog.text


@pytest.mark.asyncio
async def test_refusal_precedes_a_deferred_retry(monkeypatch):
    save = AsyncMock(return_value={"id": "synthetic"})
    monkeypatch.setattr(tools, "_lead_saver", save)
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, phone=PHONE)
    await contact_leads.record_consent(sid)
    await contact_leads.ensure(sid, message="Please don't call me")
    await contact_leads.ensure(sid, message="What courses are available?")
    save.assert_not_called()
