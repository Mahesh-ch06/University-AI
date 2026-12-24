"""Tests for Prospective Lead tracking, verification schema, and admin APIs."""

import pytest
import pytest_asyncio
from pydantic import ValidationError
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.main import app
from app.schemas.lead import LeadCreate, LeadResponse, LeadStatsResponse, LeadStatusUpdate


@pytest_asyncio.fixture(loop_scope="function")
async def lead_database():
    """A pooled asyncpg connection belongs to the loop that opened it."""
    from app.db.session import engine
    await engine.dispose(close=False)
    try:
        yield
    finally:
        await engine.dispose()


def test_lead_schema_validation():
    """Test that student phone numbers are properly validated and cleaned."""
    # Valid 10-digit number
    lead = LeadCreate(name="  Rahul Sharma  ", phone="+91 98765-43210", program_interest="B.Tech CSE")
    assert lead.name == "Rahul Sharma"
    # Dec 2026: an Indian mobile is kept as its 10 digits, so "+91 ..." and "9876543210" are one student
    assert lead.phone == "9876543210"
    assert LeadCreate(name="Rahul Sharma", phone="09876543210").phone == "9876543210"
    assert LeadCreate(name="Rahul Sharma", phone="+1 415 555 0100").phone == "+14155550100"

    # Valid simple number
    lead2 = LeadCreate(name="Ananya Rao", phone="9123456789")
    assert lead2.name == "Ananya Rao"
    assert lead2.phone == "9123456789"

    # Invalid short number (< 10 digits)
    with pytest.raises(ValidationError):
        LeadCreate(name="Test User", phone="12345")

    # Blank name
    with pytest.raises(ValidationError):
        LeadCreate(name="   ", phone="9876543210")


def test_lead_response_orm_serialization_metadata_collision():
    """Verify LeadResponse correctly serializes ORM models with metadata_ without colliding with Base.metadata."""
    import uuid
    from datetime import datetime, timezone
    from app.models.lead import ProspectiveLead

    lead_orm = ProspectiveLead(
        id=uuid.uuid4(),
        name="Sunil Varma",
        phone="9876543210",
        program_interest="B.Tech CSE",
        source="scholarship_calculator",
        status="new",
        created_at=datetime.now(timezone.utc),
        metadata_={"scholarship_percent": 30, "payable_fee": 104000},
    )

    # Base.metadata exists on the SQLAlchemy model
    assert hasattr(lead_orm, "metadata")
    assert not isinstance(lead_orm.metadata, dict)  # It's an sqlalchemy.MetaData object

    # LeadResponse should extract metadata_ cleanly without crashing on Base.metadata
    res = LeadResponse.model_validate(lead_orm)
    assert res.name == "Sunil Varma"
    assert res.metadata == {"scholarship_percent": 30, "payable_fee": 104000}
    assert res.status == "new"

    # Also check dict validation
    dict_payload = {
        "id": uuid.uuid4(),
        "name": "Sunil Varma",
        "phone": "9876543210",
        "source": "scholarship_calculator",
        "status": "new",
        "created_at": datetime.now(timezone.utc),
        "metadata": {"scholarship_percent": 40},
    }
    res_dict = LeadResponse.model_validate(dict_payload)
    assert res_dict.metadata == {"scholarship_percent": 40}


@pytest.mark.asyncio
async def test_public_create_lead_endpoint(lead_database):
    """Test POST /api/v1/leads registers a student lead without needing admin key."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        payload = {
            "name": "Karthik Reddy",
            "phone": "9848022338",
            "program_interest": "B.Tech CSE",
            "score": "94.5%",
            "exam_type": "State Board (Inter)",
            "source": "calculator",
            "metadata": {"consent_given": True},
        }
        res = await client.post("/api/v1/leads", json=payload)
        assert res.status_code == 201
        data = res.json()
        assert set(data) == {"id", "received"}
        assert data["received"] is True


@pytest.mark.asyncio
async def test_admin_lead_endpoints_security(lead_database):
    """Test that admin lead endpoints strictly enforce X-Admin-Key."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Without key -> 401 or 403
        res = await client.get("/api/v1/admin/leads")
        assert res.status_code in (401, 403, 422)

        res = await client.get("/api/v1/admin/leads/stats")
        assert res.status_code in (401, 403, 422)

        res = await client.patch("/api/v1/admin/leads/some-id/status", json={"status": "contacted"})
        assert res.status_code in (401, 403, 422)

        # With valid key
        headers = {"X-Admin-Key": settings.ADMIN_API_KEY}
        res_stats = await client.get("/api/v1/admin/leads/stats", headers=headers)
        assert res_stats.status_code == 200
        stats = res_stats.json()
        assert {"total_leads", "chat_leads", "calculator_leads", "today_leads"} <= stats.keys()


def test_resolve_clean_program():
    """Verify that program interest values are properly normalized and resolved."""
    from app.services.lead_service import resolve_clean_program

    # 1. Slugs mapped to proper names
    assert resolve_clean_program("btech_cse") == "B.Tech CSE"
    assert resolve_clean_program("btech_ece") == "B.Tech ECE"
    assert resolve_clean_program("bsc_agri") == "B.Sc Agriculture"
    assert resolve_clean_program("mba") == "MBA"

    # 2. Existing clean strings preserved / trimmed of long parentheses
    assert resolve_clean_program("B.Tech CSE (AIML, Data Science...)") == "B.Tech CSE"
    assert resolve_clean_program("BBA") == "BBA"

    # 3. Unspecified values resolved from metadata
    assert resolve_clean_program("Not specified", metadata={"pending_question": "What is the fee for MBA?"}) == "MBA"
    assert resolve_clean_program("Not specified", metadata={"pending_question": "How to get admission in agriculture?"}) == "B.Sc Agriculture"
    assert resolve_clean_program("Not specified", metadata={"pending_question": "tell me about ECE branch"}) == "B.Tech ECE"

    # 4. Unspecified values resolved from conversation text
    assert resolve_clean_program(None, conversation_text="I am looking for mechanical engineering") == "B.Tech Mechanical"

    # 5. Dec 2026: nothing names a programme -> None (staff saw "B.Tech CSE" for students who never chose it)
    assert resolve_clean_program("Not specified", metadata={}) is None
    assert resolve_clean_program(None) is None
    assert resolve_clean_program("") is None
    # a B.Tech without a branch is not CSE; a computer branch still is
    assert resolve_clean_program(None, conversation_text="I want to join engineering") == "B.Tech"
    assert resolve_clean_program(None, conversation_text="fee for computer science") == "B.Tech CSE"


@pytest.mark.asyncio
async def test_list_leads_auto_repair():
    """Verify list_leads repairs raw slugs and unspecified values."""
    import uuid
    from unittest.mock import AsyncMock, MagicMock
    from app.services.lead_service import list_leads
    from app.models.lead import ProspectiveLead

    lead1 = ProspectiveLead(
        id=uuid.uuid4(),
        name="Suresh",
        phone="9876543210",
        program_interest="Not specified",
        metadata_={"pending_question": "What is the fee for MBA program?"},
    )
    lead2 = ProspectiveLead(
        id=uuid.uuid4(),
        name="Nikhil",
        phone="9876543211",
        program_interest="btech_cse",
        metadata_={},
    )
    lead3 = ProspectiveLead(
        id=uuid.uuid4(),
        name="Chitikeshi",
        phone="9876543212",
        program_interest=None,
        metadata_={},
    )

    mock_db = AsyncMock()
    mock_count_res = MagicMock()
    mock_count_res.scalar.return_value = 3
    mock_items_res = MagicMock()
    mock_items_res.scalars.return_value.all.return_value = [lead1, lead2, lead3]

    websites = [(lead1.id, "www.sru.edu.in"), (lead2.id, "SRU Buddy page"), (lead3.id, "Before tracking started")]
    mock_db.execute.side_effect = [mock_count_res, mock_items_res, websites]

    total, leads = await list_leads(mock_db, page=1, page_size=10)
    assert total == 3
    assert [(x.id, x.website) for x in leads] == websites
    assert len(leads) == 3
    assert lead1.program_interest == "MBA"
    assert lead2.program_interest == "B.Tech CSE"
    assert lead3.program_interest is None       # never guessed (Dec 2026)
    mock_db.commit.assert_awaited_once()




@pytest.mark.asyncio
async def test_repeat_request_with_someone_elses_number_reveals_and_replaces_nothing(monkeypatch, lead_database):
    """Dec 2026 security review: the public form merges a repeat callback request from the same mobile number into
    the open lead. Sending a student's number must not return that student's saved details, and must not replace
    the name or the chat the admissions team sees."""
    import uuid
    from app.db.session import async_session_factory
    from app.models.lead import ProspectiveLead
    from app.services import conversation_service, lead_service
    from app.sru_agent import memory

    monkeypatch.setattr(memory, "allow_request", _always_allowed)
    phone = "90" + str(uuid.uuid4().int)[:8]
    try:
        async with async_session_factory() as db:
            student_chat = (await conversation_service.get_or_create_conversation(db, uuid.uuid4().hex)).id
            other_chat = (await conversation_service.get_or_create_conversation(db, uuid.uuid4().hex)).id
            await db.commit()
            student = await lead_service.create_lead(db, LeadCreate(
                name="Kavya Menon", phone=phone, email="kavya.student@example.com", score="96%",
                exam_type="CBSE", source="chat_inquiry", conversation_id=student_chat, home_state="Kerala",
                metadata={"request_type": "callback", "notes": "Wants CSE with AI, prefers evening call"}))
    except Exception:
        pytest.skip("Database connection not currently accessible for end-to-end insert")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post("/api/v1/leads", json={
            "name": "Someone Else", "phone": phone, "source": "chat_inquiry",
            "conversation_id": str(other_chat), "metadata": {"request_type": "callback", "consent_given": True}})
    assert res.status_code == 201
    body = res.json()
    assert set(body) == {"id", "received"}      # no created_at: it would show this number already asked
    for secret in ("kavya", "96%", "CBSE", "Kerala", "evening", phone):
        assert secret.lower() not in res.text.lower()

    async with async_session_factory() as db:
        saved = await db.get(ProspectiveLead, student.id)
        assert str(saved.id) == body["id"]                       # still merged into the one lead
        assert saved.name == "Kavya Menon"                        # the student's name is kept
        assert saved.conversation_id == student_chat             # and so is the student's chat
        assert saved.metadata_["repeat_name"] == "Someone Else"  # the other name is only noted
        assert saved.metadata_["repeat_requests"] == 1
        assert "repeat_updates" not in saved.metadata_           # it named no programme, so nothing to note
        assert saved.program_interest == student.program_interest
        await db.delete(saved)
        await db.commit()



@pytest.mark.asyncio
async def test_repeat_from_another_chat_only_fills_in_and_notes_changes(monkeypatch):
    """A repeat request from another chat (anyone can type any number) keeps the programme, marks, hostel, state,
    language and notes already on the lead; it fills in only what is empty, and staff see what it asked to change."""
    import uuid
    from app.db.session import async_session_factory, engine
    from app.models.lead import ProspectiveLead
    from app.services import conversation_service, lead_service

    phone = "91" + str(uuid.uuid4().int)[:8]
    # this test runs in its own event loop: start from a fresh pool (see test_hostel_personalization)
    await engine.dispose(close=False)
    try:
        async with async_session_factory() as db:
            student_chat = (await conversation_service.get_or_create_conversation(db, uuid.uuid4().hex)).id
            other_chat = (await conversation_service.get_or_create_conversation(db, uuid.uuid4().hex)).id
            await db.commit()
            student = await lead_service.create_lead(db, LeadCreate(
                name="Asha Verma", phone=phone, program_interest="B.Tech CSE", score="92%", source="chat_inquiry",
                conversation_id=student_chat, home_state="Telangana", hostel_interested=True,
                preferred_language="te",
                metadata={"request_type": "callback", "notes": "Evening call", "repeat_name": "spoofed"}))
    except Exception:
        pytest.skip("Database connection not currently accessible for end-to-end insert")
    assert "repeat_name" not in student.metadata_            # bookkeeping keys are the server's alone

    async with async_session_factory() as db:
        await lead_service.create_lead(db, LeadCreate(
            name="Asha Verma", phone=phone, program_interest="MBA", score="40%", source="chat_inquiry",
            conversation_id=other_chat, home_state="Kerala", hostel_interested=False, preferred_language="hi",
            exam_type="CBSE",
            metadata={"request_type": "callback", "notes": "Call now", "preferred_time": "morning",
                      "repeat_requests": 99}))
        saved = await db.get(ProspectiveLead, student.id)
        assert saved.program_interest == "B.Tech CSE" and saved.score == "92%"
        assert saved.home_state == "Telangana" and saved.hostel_interested is True
        assert saved.preferred_language == "te"
        assert saved.conversation_id == student_chat
        meta = saved.metadata_
        assert meta["notes"] == "Evening call"
        assert meta["preferred_time"] == "morning"                # an empty detail is filled in
        assert meta["repeat_requests"] == 1                       # counted by the server, not taken from the request
        assert meta["repeat_conversation_id"] == str(other_chat)
        assert meta["repeat_updates"] == {"notes": "Call now", "program_interest": "MBA", "score": "40%",
                                          "home_state": "Kerala", "hostel_interested": False}

    async with async_session_factory() as db:
        # The student's own chat asking again does update the lead.
        await lead_service.create_lead(db, LeadCreate(
            name="Asha Verma", phone=phone, program_interest="MBA", score="88%", source="chat_inquiry",
            conversation_id=student_chat, home_state="Kerala",
            metadata={"request_type": "callback", "notes": "Changed my mind, MBA"}))
        saved = await db.get(ProspectiveLead, student.id)
        assert saved.program_interest == "MBA" and saved.score == "88%" and saved.home_state == "Kerala"
        assert saved.metadata_["notes"] == "Changed my mind, MBA"
        assert saved.metadata_["repeat_requests"] == 2
        assert "repeat_updates" in saved.metadata_               # the earlier note stays for staff
        await db.delete(saved)
        await db.commit()
    await engine.dispose()

async def _always_allowed(*_args, **_kwargs) -> bool:
    return True
