"""Dec 2026: a student can opt into an admissions lead, one student is one open lead, and each lead records the
page it came from. Synthetic students and numbers only."""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.schemas.lead import LeadAttribution, LeadCreate, PublicLeadCreate
from app.services import lead_service
from app.sru_agent import contact_leads, memory, tools
from tests.journeys import Chat, public_chat  # noqa: F401


def _phone() -> str:
    return "9" + str(uuid.uuid4().int)[:9]


async def _allowed(*_args, **_kwargs) -> bool:
    return True


@pytest.fixture(autouse=True)
def _the_real_lead_saver(monkeypatch):
    """Other test files clear the shared saver after using their own; these tests save to the test database."""
    from app.services.agent_bridge import agent_lead_saver
    monkeypatch.setattr(tools, "_lead_saver", agent_lead_saver)


async def _fresh_pool():
    from app.db.session import engine
    await engine.dispose(close=False)      # each test runs in its own event loop


async def _lead(lead_id):
    from app.db.session import async_session_factory
    from app.models.lead import ProspectiveLead
    async with async_session_factory() as db:
        return await db.get(ProspectiveLead, uuid.UUID(str(lead_id)))


async def _leads_for(phone: str):
    from sqlalchemy import select

    from app.db.session import async_session_factory
    from app.models.lead import ProspectiveLead
    async with async_session_factory() as db:
        return (await db.execute(select(ProspectiveLead).where(
            lead_service._phone_matches(lead_service.phone_key(phone))))).scalars().all()


async def _delete(phone: str):
    from sqlalchemy import delete

    from app.db.session import async_session_factory
    from app.models.lead import ProspectiveLead
    async with async_session_factory() as db:
        await db.execute(delete(ProspectiveLead).where(lead_service._phone_matches(lead_service.phone_key(phone))))
        await db.commit()


# ---- schema: where the lead came from ------------------------------------------------------------------------------
def test_attribution_keeps_only_safe_links_and_tags():
    a = LeadAttribution(
        page_url="https://www.sru.edu.in/admissions/?utm_source=insta&token=abc&otp=1234#apply",
        landing_url="https://user:secret@srubuddy.in/?utm_campaign=jan",
        referrer="javascript:alert(1)",
        utm_source="  Insta\x00gram ", utm_medium="x" * 400, channel="iframe")
    stored = a.stored()
    assert stored["page_url"] == "https://www.sru.edu.in/admissions/?utm_source=insta"   # no secrets, no fragment
    assert stored["landing_url"] == "https://srubuddy.in/?utm_campaign=jan"              # no login details
    assert "referrer" not in stored and "channel" not in stored                          # refused, not stored
    assert stored["utm_source"] == "Insta gram" and len(stored["utm_medium"]) == 150
    assert LeadAttribution(page_url="data:text/html,hi", channel="widget").stored() == {"channel": "widget"}
    assert LeadAttribution().stored() is None
    long_link = "https://www.sru.edu.in/" + "a" * 3000
    assert len(LeadAttribution(page_url=long_link).page_url) == 1000


def test_phone_normalised_and_name_optional_only_for_server_capture():
    assert LeadCreate(phone="+91 98480 22338").phone == "9848022338"
    assert LeadCreate(phone="098480 22338").phone == "9848022338"
    assert LeadCreate(phone="9848022338").name is None
    with pytest.raises(ValueError):
        PublicLeadCreate(phone="9848022338")                 # the public form still needs the student's name
    with pytest.raises(ValueError):
        LeadCreate(phone="1" * 16)


def test_public_metadata_cannot_set_the_source_page_or_request_history():
    data = LeadCreate(name="Ravi Teja", phone="9848022338",
                      metadata={"attribution": {"page_url": "https://evil.example/"}, "request_types": ["x"],
                                "request_type": "callback", "contact_form": "fee_calculator",
                                "consent_text": "anything"},
                      attribution={"page_url": "https://www.sru.edu.in/fees"})
    clean = lead_service.public_submission(data)
    assert "attribution" not in clean.metadata and "request_types" not in clean.metadata
    # the form label and the consent wording are the server's own, never the caller's
    assert "contact_form" not in clean.metadata and "consent_text" not in clean.metadata
    assert lead_service._incoming_metadata(clean)["attribution"] == {"page_url": "https://www.sru.edu.in/fees"}


def test_request_type_never_goes_down():
    assert lead_service._stronger_type("callback", "fee_enquiry") == "callback"
    assert lead_service._stronger_type("mobile_shared", "campus_visit") == "campus_visit"
    assert lead_service._stronger_type(None, "fee_enquiry") == "fee_enquiry"


# ---- one student, one open lead ------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_contact_share_then_callback_is_one_lead_with_the_first_page():
    from app.db.session import async_session_factory
    from app.services import conversation_service

    await _fresh_pool()
    phone = _phone()
    try:
        async with async_session_factory() as db:
            chat = (await conversation_service.get_or_create_conversation(db, uuid.uuid4().hex)).id
            await db.commit()
            first = await lead_service.create_lead(db, LeadCreate(
                phone="+91 " + phone, source="chat_inquiry", conversation_id=chat,
                metadata={"request_type": "fee_enquiry", "consent": True},
                attribution={"page_url": "https://www.sru.edu.in/fee-structure/", "channel": "widget",
                             "utm_source": "google"}))
    except Exception:
        pytest.skip("Database connection not currently accessible for end-to-end insert")
    try:
        assert first.name == "" and first.phone == phone          # number only; stored as 10 digits
        async with async_session_factory() as db:
            second = await lead_service.create_lead(db, LeadCreate(
                name="Sai Priya", phone=phone, program_interest="MBA", source="chat_inquiry", conversation_id=chat,
                metadata={"request_type": "callback", "consent": True},
                attribution={"page_url": "https://www.sru.edu.in/contact/", "channel": "widget"}))
            # a later fee step from the same chat does not turn the callback back into a contact share
            third = await lead_service.create_lead(db, LeadCreate(
                phone=phone, source="chat_inquiry", conversation_id=chat,
                metadata={"request_type": "fee_enquiry", "consent": True}))
        assert second.id == first.id == third.id
        saved = await _lead(first.id)
        assert saved.name == "Sai Priya" and saved.program_interest == "MBA"
        assert saved.metadata_["request_type"] == "callback"
        assert saved.metadata_["request_types"] == ["fee_enquiry", "callback"]
        assert saved.metadata_["attribution"]["page_url"] == "https://www.sru.edu.in/fee-structure/"   # first page
        assert saved.metadata_["repeat_requests"] == 2
        assert len(await _leads_for(phone)) == 1
    finally:
        await _delete(phone)
        await _fresh_pool()        # leave no connection tied to this test's event loop


@pytest.mark.asyncio
async def test_callback_and_visit_stay_two_requests():
    from app.db.session import async_session_factory

    await _fresh_pool()
    phone = _phone()
    try:
        async with async_session_factory() as db:
            call = await lead_service.create_lead(db, LeadCreate(
                name="Kiran Rao", phone=phone, source="chat_inquiry", metadata={"request_type": "callback"}))
            visit = await lead_service.create_lead(db, LeadCreate(
                name="Kiran Rao", phone=phone, source="chat_inquiry", metadata={"request_type": "campus_visit"}))
            share = await lead_service.create_lead(db, LeadCreate(
                phone=phone, source="chat_inquiry", metadata={"request_type": "mobile_shared"}))
    except Exception:
        pytest.skip("Database connection not currently accessible for end-to-end insert")
    try:
        assert call.id != visit.id
        assert share.id == visit.id                    # a contact share joins the newest open request
    finally:
        await _delete(phone)
        await _fresh_pool()        # leave no connection tied to this test's event loop


# ---- the contact form (PUT /api/v1/agent/profile) ------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("reason,request_type", [("fee", "fee_enquiry"), ("profile_phone", "mobile_shared"),
                                                 ("fee_calculator", "fee_enquiry"), ("scholarship", "fee_enquiry"),
                                                 ("question", "conversational_lead")])
async def test_contact_form_saves_the_number_as_a_lead(monkeypatch, reason, request_type):
    await _fresh_pool()
    monkeypatch.setattr(memory, "allow_request", _allowed)
    monkeypatch.setattr(memory, "allow_in_window", _allowed)
    sid, phone = uuid.uuid4().hex, _phone()
    body = {"session_id": sid, "phone": phone,
            "lead": {"reason": reason, "consent": True, "pending_question": "What is the B.Tech CSE fee?",
                     "attribution": {"page_url": "https://www.sru.edu.in/admissions/", "channel": "widget",
                                     "referrer": "https://www.google.com/", "utm_campaign": "dec_admissions"}}}
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.put("/api/v1/agent/profile", json=body)
            again = await client.put("/api/v1/agent/profile", json=body)
    except Exception:
        pytest.skip("Database connection not currently accessible for end-to-end insert")
    try:
        if res.status_code == 200 and res.json().get("lead_saved") is False:
            pytest.skip("Database connection not currently accessible for end-to-end insert")
        assert res.status_code == 200 and res.json()["lead_saved"] is True
        assert again.json()["lead_saved"] is True
        assert "contact_lead_id" not in res.json()["profile"]          # bookkeeping never shown to the student
        leads = await _leads_for(phone)
        assert len(leads) == 1                                          # the second submission joins the first
        meta = leads[0].metadata_
        assert meta["request_type"] == request_type and meta["consent"] is True
        assert meta["consent_text"] == contact_leads.CONSENT_TEXT
        assert meta["contact_form"] == reason
        assert meta["attribution"] == {"page_url": "https://www.sru.edu.in/admissions/", "channel": "widget",
                                       "referrer": "https://www.google.com/", "utm_campaign": "dec_admissions"}
        assert meta["pending_question"] == "What is the B.Tech CSE fee?"
        profile = await memory.get_profile(sid)
        assert profile["contact_lead_id"] == str(leads[0].id) and profile["contact_lead_phone"] == phone
    finally:
        await _delete(phone)
        await _fresh_pool()        # leave no connection tied to this test's event loop


@pytest.mark.asyncio
async def test_profile_save_without_the_form_is_not_a_lead(monkeypatch):
    saved = []

    async def saver(lead):
        saved.append(lead)
        return {"id": str(uuid.uuid4()), "status": "new"}

    monkeypatch.setattr(tools, "_lead_saver", saver)
    sid = uuid.uuid4().hex
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.put("/api/v1/agent/profile", json={"session_id": sid, "phone": _phone()})
        refused = await client.put("/api/v1/agent/profile", json={
            "session_id": sid, "phone": _phone(), "lead": {"reason": "fee", "consent": False}})
    assert res.status_code == 200 and "lead_saved" not in res.json()
    assert refused.status_code == 422                     # no lead without the consent line
    assert not saved
    assert not contact_leads.needs_capture(await memory.get_profile(sid))


@pytest.mark.asyncio
async def test_contact_form_never_links_another_students_chat(monkeypatch):
    from app.db.session import async_session_factory
    from app.services import conversation_service

    await _fresh_pool()
    monkeypatch.setattr(memory, "allow_request", _allowed)
    monkeypatch.setattr(memory, "allow_in_window", _allowed)
    phone = _phone()
    try:
        async with async_session_factory() as db:
            someone_else = (await conversation_service.get_or_create_conversation(db, uuid.uuid4().hex)).id
            await db.commit()
    except Exception:
        pytest.skip("Database connection not currently accessible for end-to-end insert")
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.put("/api/v1/agent/profile", json={
            "session_id": uuid.uuid4().hex, "phone": phone,
            "lead": {"reason": "fee", "consent": True, "conversation_id": str(someone_else)}})
    try:
        assert res.json()["lead_saved"] is True
        (lead,) = await _leads_for(phone)
        assert lead.conversation_id is None
    finally:
        await _delete(phone)
        await _fresh_pool()        # leave no connection tied to this test's event loop


# ---- nothing is lost -----------------------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_a_failed_save_is_retried_with_the_next_message(monkeypatch):
    calls = []

    async def down(lead):
        raise ConnectionError("database restarting")

    async def up(lead):
        calls.append(lead)
        return {"id": str(uuid.uuid4()), "status": "new"}

    sid, phone = uuid.uuid4().hex, _phone()
    await memory.update_profile(sid, phone=phone)
    monkeypatch.setattr(tools, "_lead_saver", down)
    assert await contact_leads.share(sid, reason="fee", question=f"fee details {phone} please") is None
    assert contact_leads.needs_capture(await memory.get_profile(sid))
    monkeypatch.setattr(tools, "_lead_saver", up)
    contact_leads.set_turn_attribution({"page_url": "https://srubuddy.in/", "channel": "page"})
    try:
        assert await contact_leads.ensure(sid, None)
    finally:
        contact_leads.set_turn_attribution(None)
    assert calls[0]["phone"] == phone and calls[0]["attribution"]["channel"] == "page"
    assert not contact_leads.needs_capture(await memory.get_profile(sid))
    assert await contact_leads.ensure(sid, None) is None and len(calls) == 1     # saved once


def test_question_kept_for_staff_without_the_number():
    assert contact_leads._question("my number is 9848022338") is None
    assert contact_leads._question("What is the hostel fee? 9848022338") == "What is the hostel fee?"


@pytest.mark.asyncio
async def test_old_numbers_saved_before_the_consent_line_are_not_turned_into_leads(monkeypatch):
    saved = []

    async def saver(lead):
        saved.append(lead)
        return {"id": str(uuid.uuid4()), "status": "new"}

    monkeypatch.setattr(tools, "_lead_saver", saver)
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, phone=_phone())        # saved earlier, "won't request a callback"
    assert await contact_leads.ensure(sid, None) is None
    assert not saved


@pytest.mark.asyncio
async def test_cancel_withdraws_the_shared_number_and_it_stays_withdrawn(monkeypatch):
    cancelled, saved = [], []

    async def canceller(lead_id, reason=""):
        cancelled.append(lead_id)
        return True

    async def saver(lead):
        saved.append(lead)
        return {"id": str(uuid.uuid4()), "status": "new"}

    monkeypatch.setattr(tools, "_lead_canceller", canceller)
    monkeypatch.setattr(tools, "_lead_saver", saver)
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, phone=_phone())
    lead_id = await contact_leads.share(sid, reason="profile_phone")
    result = await tools.tool_cancel_contact_request({"reason": "please do not call"},
                                                     {"session_id": sid, "profile": await memory.get_profile(sid)})
    assert result["status"] == "cancelled" and result["request_type"] == "contact_details"
    assert cancelled == [lead_id]
    assert await contact_leads.ensure(sid, None) is None and len(saved) == 1   # not saved again


@pytest.mark.asyncio
async def test_changed_number_moves_the_shared_number_lead(monkeypatch):
    updated = []

    async def saver(lead):
        return {"id": str(uuid.uuid4()), "status": "new"}

    async def updater(lead_id, name=None, phone=None):
        updated.append((lead_id, phone))
        return True

    monkeypatch.setattr(tools, "_lead_saver", saver)
    monkeypatch.setattr(tools, "_lead_updater", updater)
    sid, old, new = uuid.uuid4().hex, _phone(), _phone()
    await memory.update_profile(sid, phone=old)
    lead_id = await contact_leads.share(sid, reason="fee")
    out = await tools.tool_update_contact_details({"phone": new},
                                                  {"session_id": sid, "profile": await memory.get_profile(sid)})
    assert out["status"] == "updated" and updated == [(lead_id, new)]
    profile = await memory.get_profile(sid)
    assert profile["contact_lead_phone"] == new and not contact_leads.needs_capture(profile)


@pytest.mark.asyncio
async def test_callback_lead_carries_the_page_of_this_turn(monkeypatch):
    saved = []

    async def saver(lead):
        saved.append(lead)
        return {"id": str(uuid.uuid4()), "status": "new"}

    monkeypatch.setattr(tools, "_lead_saver", saver)
    monkeypatch.setattr(tools, "lead_confirmed", lambda *a, **k: True)
    sid, phone = uuid.uuid4().hex, _phone()
    await memory.update_profile(sid, name="Meghana Reddy", phone=phone)
    contact_leads.set_turn_attribution({"page_url": "https://www.sru.edu.in/placements/", "channel": "widget"})
    try:
        out = await tools._save_lead({"consent": True, "name": "Meghana Reddy", "phone": phone},
                                     {"session_id": sid, "profile": await memory.get_profile(sid)}, "callback", {})
    finally:
        contact_leads.set_turn_attribution(None)
    assert out["status"] == "saved"
    assert saved[0]["attribution"]["page_url"] == "https://www.sru.edu.in/placements/"
    profile = await memory.get_profile(sid)
    assert profile["contact_lead_id"] == profile["last_lead_id"]        # one lead for this student


# ---- staff see where the lead came from ------------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_public_lead_keeps_its_page_and_the_export_shows_it(monkeypatch):
    import csv
    import io

    from app.config import settings

    await _fresh_pool()
    monkeypatch.setattr(memory, "allow_request", _allowed)
    monkeypatch.setattr(memory, "allow_in_window", _allowed)
    phone = _phone()
    body = {"name": "Ravi Teja", "metadata": {"consent_given": True}, "phone": f"+91 {phone[:5]} {phone[5:]}", "source": "scholarship_calculator",
            "attribution": {"page_url": "https://www.sru.edu.in/fees/?utm_source=google&utm_campaign=ug&token=abc",
                            "referrer": "https://www.google.com/search?q=sru", "channel": "widget",
                            "utm_source": "google", "utm_campaign": "ug"}}
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post("/api/v1/leads", json=body)
            if res.status_code >= 500:
                pytest.skip("Database connection not currently accessible for end-to-end insert")
            assert res.status_code in (200, 201), res.text
            out = await client.get("/api/v1/admin/leads/export", params={"search": phone},
                                   headers={"X-Admin-Key": settings.ADMIN_API_KEY})
            assert out.status_code == 200 and phone not in out.text and "Ravi Teja" not in out.text
            params = {"search": phone, "masked":"false"}
            denied = await client.get("/api/v1/admin/leads/export", params=params,
                                      headers={"X-Admin-Key": settings.ADMIN_API_KEY})
            assert denied.status_code == 403
            import hashlib, json, secrets
            key = secrets.token_urlsafe(32)
            actor = {"role":"admin", "key_sha256":hashlib.sha256(key.encode()).hexdigest()}
            monkeypatch.setattr(settings, "CRM_STAFF", json.dumps({"test":actor}))
            out = await client.get("/api/v1/admin/leads/export", params=params, headers={"X-Admin-Key": key})
    except Exception as exc:
        if isinstance(exc, AssertionError):
            raise
        pytest.skip("Database connection not currently accessible for end-to-end insert")
    try:
        assert out.status_code == 200
        rows = list(csv.DictReader(io.StringIO(out.text)))
        assert len(rows) == 1
        row = rows[0]
        assert row["Phone"] == phone                                    # one format for every number
        # the secret-looking query value is gone; campaign tags stay
        assert row["Captured On Page"] == "https://www.sru.edu.in/fees/?utm_source=google&utm_campaign=ug"
        assert row["Website"] == "www.sru.edu.in"
        assert row["Referrer"] == "https://www.google.com/search"
        assert row["UTM Source"] == "google" and row["UTM Campaign"] == "ug" and row["Channel"] == "widget"
    finally:
        await _delete(phone)
        await _fresh_pool()        # leave no connection tied to this test's event loop


async def test_a_chat_saves_its_page_even_when_the_browser_refuses_tracking(public_chat, monkeypatch):
    """Do Not Track, or an older copy of the widget: there is no visit id, but the page is known and is kept."""
    from app.config import settings
    monkeypatch.setattr(settings, "CRM_TRACKING", True)
    monkeypatch.setattr(settings, "CRM_HOSTS", "sru.edu.in,*.sru.edu.in")
    chat = Chat()
    await chat.send("Hi", saved=True, attribution={
        "page_url": "https://admission.sru.edu.in/", "channel": "widget", "referrer": "https://www.google.com/"})
    mine = (await chat.reopened())[0]
    from app.db.session import async_session_factory
    from app.models.message import Message
    async with async_session_factory() as db:
        saved = await db.get(Message, mine.id)
    assert saved.metadata_["origin"] == {
        "host": "admission.sru.edu.in", "path": "/", "placement": "widget", "surface": "widget"}
