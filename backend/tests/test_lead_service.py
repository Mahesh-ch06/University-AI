"""Tests for Prospective Lead tracking, verification schema, and admin APIs."""

import pytest
import pytest_asyncio
from pydantic import ValidationError
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.main import app
from app.models.lead import ProspectiveLead
from app.models.memory import UserMemory
from app.schemas.lead import LeadCreate, LeadResponse, LeadStatsResponse, LeadStatusUpdate
from app.services.lead_service import named_programs, resolve_clean_program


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


@pytest.mark.parametrize("words", [
    "I am from Mumbai", "my recent marks are 85", "I received a call yesterday", "classes start in December?",
    "What is management quota?", "my father is in construction business", "I don't want CSE, tell me about the hostel",
    "Is there a mechanic near the campus?", "We visited recently", "not interested in MBA",
])
def test_a_programme_is_never_read_out_of_other_words(words):
    """Until Dec 2026 "Mumbai" became MBA and "recent" became B.Tech ECE on the lead the admissions team calls."""
    assert named_programs(words) == []
    assert resolve_clean_program(None, {"pending_question": words}) is None


@pytest.mark.parametrize("words,named", [
    ("What is the fee for MBA?", ["MBA"]),
    ("I want to join engineering", ["B.Tech"]),
    ("btech cse fee", ["B.Tech CSE"]),
    ("I don't want MBA, I want BBA", ["BBA"]),
    ("Is CSE better than ECE?", ["B.Tech CSE", "B.Tech ECE"]),
    ("B.Tech fee?\nI like mechanical engineering", ["B.Tech Mechanical"]),
    ("", []), (None, []),
])
def test_only_programmes_the_student_named(words, named):
    assert named_programs(words) == named


def test_a_comparison_is_not_a_choice():
    assert resolve_clean_program(None, {"pending_question": "Is CSE better than ECE?"}) is None


@pytest.mark.asyncio
async def test_opening_the_lead_list_shows_the_programme_honestly_and_saves_nothing(lead_database):
    """A chosen programme, the one on the student's own profile and one that was only asked about are told apart.
    Opening the list used to write a guess into the lead."""
    import csv
    import io
    import json
    import uuid

    from sqlalchemy import text
    from app.config import settings
    from app.db.session import async_session_factory, only_reading
    from app.services import conversation_service, crm_exports, lead_service

    mark = f"Test {uuid.uuid4().hex[:8]}".translate(str.maketrans("0123456789", "ghijklmnop"))
    cases = {  # what the lead holds, the profile, what the student wrote -> what staff see
        "chosen": ("btech_cse", None, "hello", ("B.Tech CSE", False)),
        "profile": (None, "mba", "what is the hostel like", ("MBA", False)),
        "asked": (None, None, "Is CSE better than ECE?", ("B.Tech CSE, B.Tech ECE", True)),
        "nothing": (None, None, "I am from Mumbai, my recent marks are 85", (None, False)),
        "general": ("General enquiry", None, "is there a gym", ("General enquiry", False)),
        "calculated": (None, None, "hello", ("B.Tech CSE", True)),
    }
    ids, chats, sessions = {}, [], []
    try:
        async with async_session_factory() as db:
            for name, (saved, profile, words, _) in cases.items():
                session = uuid.uuid4().hex
                chat = (await conversation_service.get_or_create_conversation(db, session)).id
                await conversation_service.add_message(db, chat, "user", words)
                if profile:
                    db.add(UserMemory(session_id=session, memory_key="agent.program_interest",
                                      memory_value=json.dumps(profile)))
                lead = ProspectiveLead(name=mark, phone="90" + str(uuid.uuid4().int)[:8], program_interest=saved,
                                       source="chat_inquiry", status="new", conversation_id=chat,
                                       score="Direct Inquiry" if name == "nothing" else "85%",
                                       exam_type="State Board",
                                       metadata_={"calculated_program": "btech_cse"} if name == "calculated" else {})
                db.add(lead)
                await db.flush()
                ids[name] = lead.id
                chats.append(chat)
                sessions.append(session)
            await db.commit()
        async with async_session_factory() as db:
            await only_reading(db)
            total, leads = await lead_service.list_leads(db, search=mark)
            assert total == len(cases)
            shown = {x.id: (x.program_interest, x.program_asked) for x in leads}
            assert {n: shown[ids[n]] for n in cases} == {n: c[3] for n, c in cases.items()}
            marks = {x.id: (x.score, x.exam_type) for x in leads}
            assert marks[ids["nothing"]] == (None, None)            # the calculator's old words for "no marks"
            assert marks[ids["chosen"]] == ("85%", "State Board")
            assert not db.dirty
            found = {p: {x.id for x in (await lead_service.list_leads(db, search=mark, program=p))[1]} for p in ("CSE", "MBA")}
            assert found == {"CSE": {ids["chosen"]}, "MBA": {ids["profile"]}}
            assert await lead_service.list_leads(db, page=9, search=mark) == (len(cases), [])
        async with async_session_factory() as db:
            rows = list(csv.DictReader(io.StringIO("".join([part async for part in (await crm_exports.leads(
                db, settings.ADMIN_API_KEY, True, search=mark)).body_iterator]))))
            assert sorted((r["Program Interest"], r["Programme Asked About"]) for r in rows) == sorted(
                ("", c[3][0]) if c[3][1] else (c[3][0] or "", "") for c in cases.values())
        async with async_session_factory() as db:
            kept = dict((await db.execute(text("SELECT id, program_interest FROM prospective_leads WHERE name=:n"),
                                          {"n": mark})).all())
        assert kept == {ids[n]: c[0] for n, c in cases.items()}
    finally:
        async with async_session_factory() as db:
            await db.execute(text("DELETE FROM prospective_leads WHERE name=:n"), {"n": mark})
            await db.execute(text("DELETE FROM user_memories WHERE session_id=ANY(:s)"), {"s": sessions})
            await db.execute(text("DELETE FROM messages WHERE conversation_id=ANY(:c)"), {"c": chats})
            await db.execute(text("DELETE FROM conversations WHERE id=ANY(:c)"), {"c": chats})
            await db.commit()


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
