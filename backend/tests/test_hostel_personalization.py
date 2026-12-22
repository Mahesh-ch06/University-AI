"""Hostel interest and regional personalization (docs/74).

Covers the approved state list, reading hostel interest from a conversation, what the chat shows (the home state
form, the Home Away From Home card), the form's choices, the lead sync, the admin insights / filters / CSV and the
API contracts. Students here are synthetic; no real names or numbers.
"""
import contextlib
import random
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import delete

from app.config import settings
from app.sru_agent import agent, home_states, hostel, hostel_interest, memory, tools
from app.sru_agent.router import AgentRequest
from app.schemas.lead import LeadCreate


# ---------------------------------------------------------------------------------------------- state list ----
def test_the_list_is_28_states_8_union_territories_and_outside_india():
    opts = home_states.options()
    assert len(opts) == 37
    kinds = [o["kind"] for o in opts]
    assert kinds.count("state") == 28 and kinds.count("union_territory") == 8
    assert opts[-1]["name"] == "Outside India"
    names = [o["name"] for o in opts[:-1]]
    assert names == sorted(names)
    assert "Other State" not in names


@pytest.mark.parametrize("state", home_states.ALL, ids=lambda s: s.code)
def test_every_state_is_recognised_by_name_and_code(state):
    assert home_states.normalize(state.name) == state
    assert home_states.normalize(state.name.upper()) == state
    assert home_states.normalize(state.code) == state
    assert home_states.find_in_text(f"I am from {state.name}") == state


@pytest.mark.parametrize("typed,expected", [
    ("telengana", "Telangana"), ("TS", "Telangana"), ("tg", "Telangana"), ("Orissa", "Odisha"),
    ("karnatka", "Karnataka"), ("west bangal", "West Bengal"), ("Pondicherry", "Puducherry"),
    ("J&K", "Jammu and Kashmir"), ("new delhi", "Delhi"), ("abroad", "Outside India"), ("Andhra", "Andhra Pradesh"),
    ("UP", "Uttar Pradesh"), ("uttaranchal", "Uttarakhand"),
])
def test_abbreviations_old_names_and_misspellings(typed, expected):
    assert home_states.normalize(typed).name == expected


@pytest.mark.parametrize("typed", ["", "hello", "Hyderabad", "up", "or", "x" * 80, "Other State", "123"])
def test_invalid_input_is_not_a_state(typed):
    assert home_states.normalize(typed) is None


@pytest.mark.parametrize("message,expected", [
    ("I'm from Kerala", "Kerala"), ("we live in Pune, Maharashtra", "Maharashtra"),
    ("my home state is Goa", "Goa"), ("My son is from Tamil Nadu and wants the hostel", "Tamil Nadu"),
    ("main Bihar se hoon", "Bihar"), ("nenu AP nunchi vachanu", "Andhra Pradesh"),
    ("I am from Hyderabad, Telangana", "Telangana"),
    # a state only mentioned, or the state of an exam / board, is not the student's home state
    ("Is Kerala far from Warangal?", None), ("I am from Telangana board", None),
    ("I'm from AP EAPCET with 5000 rank", None), ("I am from Hyderabad", None),
])
def test_only_an_explicit_statement_gives_the_home_state(message, expected):
    hit = home_states.find_in_text(message)
    assert (hit.name if hit else None) == expected


def test_categories():
    assert home_states.category("Telangana") == "home"
    assert home_states.category("Kerala") == "out_of_state"
    assert home_states.category("Outside India") == "international"


# --------------------------------------------------------------------------------------- interest reading ----
@pytest.mark.parametrize("message,level", [
    ("Does SRU have a hostel?", "exploration"),
    ("What is the hostel fee?", "exploration"),
    ("Are AC rooms available in the hostel?", "exploration"),
    ("How is the hostel food?", "exploration"),
    ("I want to know the hostel fees", "exploration"),
    ("I'm thinking about the hostel", "consideration"),
    ("Should I take the hostel or travel daily?", "consideration"),
    ("How do I book a hostel room?", "consideration"),
    ("I am planning to stay in the hostel", "confirmed"),
    ("I want to book a hostel room", "confirmed"),
    ("I want admission along with hostel accommodation", "confirmed"),
    ("I have decided to join the hostel", "confirmed"),
    ("My son will stay in the hostel", "confirmed"),
    ("I want to stay in the hostel, what is the CSE fee?", "confirmed"),   # multi-intent
    ("I want hostel but not AC", "confirmed"),
    ("I wnt hostel, I will stay in the hostel", "confirmed"),              # informal / typo
    ("hostel lo untanu", "confirmed"),                                       # Telugu (romanized)
    ("main hostel me rahunga", "confirmed"),                                 # Hindi (romanized)
    ("I don't want to join the hostel", "not_interested"),
    ("hostel nahi chahiye", "not_interested"),
    ("I'll be a day scholar", "not_interested"),
    ("What is the CSE fee?", "none"),
])
def test_interest_levels(message, level):
    assert hostel_interest.assess([message]).level == level


def test_interest_across_messages():
    assert hostel_interest.assess(["Tell me about the hostel", "ok, I'll stay there"]).level == "confirmed"
    assert hostel_interest.assess(["I will stay in the hostel", "what is the fee?"]).level == "confirmed"
    assert hostel_interest.assess(["I want to stay in the hostel",
                                   "actually I don't want the hostel, I will commute"]).level == "not_interested"
    assert hostel_interest.assess(["no hostel for me", "ok I have decided to join the hostel"]).level == "confirmed"


def test_a_parent_is_recognised():
    result = hostel_interest.assess(["My daughter wants admission with hostel"])
    assert result.confirmed and result.on_behalf_of_child


def test_combine_with_the_models_reading():
    rules = hostel_interest.assess(["Tell me about the hostel"])
    assert hostel_interest.combine(rules, "confirmed").level == "confirmed"
    assert hostel_interest.combine(rules, "not_interested").level == "not_interested"
    no = hostel_interest.assess(["I don't want the hostel"])
    assert hostel_interest.combine(no, "confirmed").level == "not_interested"   # an explicit no always wins


def test_decide():
    yes = hostel_interest.assess(["I will stay in the hostel"])
    assert hostel_interest.decide(yes, {}, {}) == "form"
    assert hostel_interest.decide(yes, {}, {"hostel": {"form_shown": True}}) is None
    assert hostel_interest.decide(yes, {"state_form_declined": True}, {}) is None
    assert hostel_interest.decide(yes, {"home_state": "Kerala"}, {}) == "card"
    assert hostel_interest.decide(yes, {"home_state": "Kerala"}, {"hostel": {"card_shown_for": "Kerala"}}) is None
    assert hostel_interest.decide(yes, {"home_state": "Goa"}, {"hostel": {"card_shown_for": "Kerala"}}) == "card"
    assert hostel_interest.decide(hostel_interest.assess(["What is the hostel fee?"]), {}, {}) is None


# ------------------------------------------------------------------------------------------------ the chat ----
class _FakeGemini:
    """A scripted model (no network): the hostel tests are about what happens around the answer, not the answer.
    Same shape as the fake in test_admission_hint_conversion.py."""

    def __init__(self):
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        from google.genai import types
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="SR University has separate hostels for boys and girls.")]))])


async def _turn(message, session, conv="conv-hostel", **kw):
    kw.setdefault("client", _FakeGemini())
    events = [ev async for ev in agent.run_agent(message, session, conv, **kw)]
    done = events[-1]
    assert done["type"] == "done", events[-1]
    card_events = [ev["card"] for ev in events if ev.get("type") == "card"]
    tokens = "".join(ev.get("delta", "") for ev in events if ev.get("type") == "token")
    return done, card_events, tokens


def _types(cards):
    return [c.get("type") for c in cards or []]


def _session():
    return "hostel_test_" + uuid.uuid4().hex[:16]


@pytest.fixture
def no_lead_sync(monkeypatch):
    calls = []

    async def fake(profile):
        calls.append(dict(profile))
        return 1
    monkeypatch.setattr(hostel, "_lead_syncer", fake)
    return calls


async def _student(session):
    await memory.update_profile(session, name="Asha Verma", phone="9000000001")


async def test_confirmed_interest_shows_the_form_after_the_answer(no_lead_sync):
    s = _session()
    await _student(s)
    done, cards, tokens = await _turn("I am planning to stay in the hostel", s)
    assert tokens.strip(), "the student's question is answered first"
    assert _types(done["cards"])[-1] == "home_state_form" and _types(cards)[-1] == "home_state_form"
    form = done["cards"][-1]
    assert form["title"] == "Let's get to know you better" and form["subtitle"] == "Personalized hostel assistance"
    assert form["placeholder"] == "Select your state" and form["later_label"] == "Maybe later"
    assert form["privacy_note"] == "Used to personalize your university guidance."
    assert len(form["options"]) == 37
    profile = await memory.get_profile(s)
    assert profile["hostel_interested"] is True and profile["hostel_interest_at"]
    assert no_lead_sync and no_lead_sync[-1]["hostel_interested"] is True
    # never twice in the same conversation
    done2, _, _ = await _turn("I will definitely stay in the hostel", s)
    assert "home_state_form" not in _types(done2["cards"])


@pytest.mark.parametrize("message", ["Does SRU have a hostel?", "What is the hostel fee?",
                                     "I don't want to join the hostel", "Should I take the hostel?"])
async def test_no_form_without_a_confirmed_interest(message, no_lead_sync):
    s = _session()
    await _student(s)
    done, _, _ = await _turn(message, s)
    assert "home_state_form" not in _types(done["cards"]) and "home_away_card" not in _types(done["cards"])
    assert not (await memory.get_profile(s)).get("hostel_interested")


async def test_choosing_a_state_shows_the_home_away_card_once(no_lead_sync):
    s = _session()
    await _student(s)
    await _turn("I want to book a hostel room", s)
    done, _, tokens = await _turn("My home state: Kerala", s, source="button",
                                  home_state={"choice": "select", "state_code": "KL"})
    card = done["cards"][-1]
    assert card["type"] == "home_away_card"
    assert card["title"] == "Your Home Away From Home"
    assert card["subtitle"] == "A new place. New friendships. A new beginning."
    assert card["from"]["name"] == "Kerala" and card["to"]["name"] == "SR University"
    assert card["category"] == "out_of_state" and card["greeting"]
    assert [a["title"] for a in card["actions"]] == ["Your New Home", "Comfort & Food", "Find Your Community",
                                                     "Plan Your Journey"]
    profile = await memory.get_profile(s)
    assert profile["home_state"] == "Kerala" and profile["state_captured_at"]
    assert no_lead_sync[-1]["home_state"] == "Kerala"
    # a second submission (double tap, resent after a refresh) adds nothing
    done2, cards2, _ = await _turn("My home state: Kerala", s, source="button",
                                   home_state={"choice": "select", "state_code": "KL"})
    assert cards2 == [] and "home_away_card" not in _types(done2["cards"])
    # and the card is not shown again on later hostel talk
    done3, _, _ = await _turn("I will stay in the hostel for sure", s)
    assert "home_away_card" not in _types(done3["cards"])


async def test_maybe_later_is_respected(no_lead_sync):
    s = _session()
    await _student(s)
    await _turn("I have decided to join the hostel", s)
    done, _, tokens = await _turn("Maybe later", s, source="button", home_state={"choice": "later"})
    assert "No problem" in tokens and done["cards"] == []
    assert (await memory.get_profile(s))["state_form_declined"] is True
    done2, _, _ = await _turn("I want to book a hostel room", s, conv="another-conv")
    assert "home_state_form" not in _types(done2["cards"])


async def test_a_typed_state_answers_the_open_form(no_lead_sync):
    s = _session()
    await _student(s)
    await _turn("I want admission along with hostel accommodation", s)
    done, _, _ = await _turn("telengana", s)
    assert _types(done["cards"]) == ["home_away_card"] and done["cards"][0]["category"] == "home"
    assert (await memory.get_profile(s))["home_state"] == "Telangana"


async def test_typed_maybe_later_answers_the_open_form(no_lead_sync):
    s = _session()
    await _student(s)
    await _turn("I will stay in the hostel", s)
    done, _, _ = await _turn("not now", s)
    assert done["cards"] == [] and (await memory.get_profile(s))["state_form_declined"] is True


async def test_a_state_already_given_is_reused_and_a_correction_shows_the_card_again(no_lead_sync):
    s = _session()
    await _student(s)
    done, _, _ = await _turn("I'm from Karnataka and I will stay in the hostel", s)
    assert "home_state_form" not in _types(done["cards"])
    assert _types(done["cards"])[-1] == "home_away_card" and done["cards"][-1]["from"]["name"] == "Karnataka"
    done2, _, _ = await _turn("Sorry, actually I am from Goa", s)
    assert _types(done2["cards"])[-1] == "home_away_card" and done2["cards"][-1]["from"]["name"] == "Goa"
    assert (await memory.get_profile(s))["home_state"] == "Goa"


async def test_change_state_reopens_the_form_with_the_current_state(no_lead_sync):
    s = _session()
    await _student(s)
    await _turn("I'm from Kerala and I will stay in the hostel", s)
    done, _, _ = await _turn("Change my home state", s, source="button", home_state={"choice": "change"})
    assert done["cards"][-1]["type"] == "home_state_form" and done["cards"][-1]["selected"] == "Kerala"


async def test_an_unknown_code_returns_the_form_with_a_problem(no_lead_sync):
    s = _session()
    await _student(s)
    done, _, _ = await _turn("My home state: ?", s, source="button", home_state={"choice": "select",
                                                                                 "state_code": "ZZ"})
    assert done["cards"][-1]["type"] == "home_state_form" and done["cards"][-1]["problem"]
    assert not (await memory.get_profile(s)).get("home_state")


async def test_a_fresh_start_asks_again():
    s1, s2 = _session(), _session()
    for s in (s1, s2):
        await _student(s)
    await _turn("I will stay in the hostel", s1)
    await _turn("Maybe later", s1, source="button", home_state={"choice": "later"})
    done, _, _ = await _turn("I will stay in the hostel", s2)        # "Start fresh" = a new session
    assert "home_state_form" in _types(done["cards"])


async def test_parents_and_international_students(no_lead_sync):
    s = _session()
    await _student(s)
    await _turn("My son will stay in the hostel", s)
    done, _, _ = await _turn("Outside India", s)
    card = done["cards"][-1]
    assert card["category"] == "international" and card["from"]["label"] == "Your home country"
    assert "child" in card["greeting"]


async def test_a_lead_sync_failure_never_breaks_the_chat(monkeypatch):
    async def broken(profile):
        raise ConnectionError("database down")
    monkeypatch.setattr(hostel, "_lead_syncer", broken)
    s = _session()
    await _student(s)
    done, _, _ = await _turn("I will stay in the hostel", s)
    assert "home_state_form" in _types(done["cards"])
    done2, _, _ = await _turn("My home state: Kerala", s, source="button",
                              home_state={"choice": "select", "state_code": "KL"})
    assert done2["cards"][-1]["type"] == "home_away_card"
    assert (await memory.get_profile(s))["home_state"] == "Kerala"     # kept in the profile, synced later


async def test_card_actions_ask_the_agent():
    s = _session()
    await _student(s)
    from app.services import card_service
    for action in card_service.HOME_AWAY_ACTIONS:
        done, _, tokens = await _turn(action["prompt"], s, source="button")
        assert done["type"] == "done" and (tokens.strip() or done.get("answer")), action["key"]


# ------------------------------------------------------------------------------------------- the welcome ----
@pytest.mark.parametrize("state", ["Telangana", "Kerala", "Outside India", "Tamil Nadu"])
def test_fallback_welcomes_vary_and_assume_nothing(state):
    seen = {hostel.fallback_welcome(state, f"session-{i}") for i in range(30)}
    assert len(seen) > 1
    for text in seen | {hostel.fallback_welcome(state, "x", parent=True)}:
        assert hostel.acceptable_welcome(text) == text
    if state == "Outside India":
        assert all("Outside India" not in t for t in seen)


@pytest.mark.parametrize("text", [
    "Welcome! The hostel fee is 1,20,000 a year.", "Vanakkam! You will love the idli and dosa here.",
    "Welcome! Your room has been booked.", "As a Telugu speaker you'll fit right in, your language is common.",
    "Welcome! Have you packed?", "Welcome! You'll find your community here.", "",
])
def test_unsafe_model_welcomes_are_rejected(text):
    assert hostel.acceptable_welcome(text) is None


async def test_the_model_writes_the_welcome_when_available(no_lead_sync):
    briefs = []

    async def writer(brief, message, session_id, **kw):
        briefs.append(brief)
        return "Namaskara! Moving from Karnataka is a big step, and you'll soon feel at home here."
    card_text = await hostel.welcome("Karnataka", "My home state: Karnataka", "s1", writer=writer)
    assert card_text.startswith("Namaskara")
    assert "Karnataka" in briefs[0] and "Namaskara" in briefs[0] and "Never" in briefs[0]

    async def bad_writer(brief, message, session_id, **kw):
        return "Welcome! Karnataka students love our 4,000-seat dining hall."
    fallback = await hostel.welcome("Karnataka", "x", "s1", writer=bad_writer)
    assert hostel.acceptable_welcome("Welcome to campus life!\n\nWould you like the application steps?") == \
        "Welcome to campus life!"
    assert fallback in {t.format(state="Karnataka") for t in hostel._FALLBACK["out_of_state"]}


# --------------------------------------------------------------------------------------------- the model ----
async def test_the_model_tool_notes_its_reading():
    s = _session()
    ctx = {"session_id": s, "conversation_id": "c1", "message": "x"}
    assert (await tools.run_tool("note_hostel_interest", {"level": "maybe"}, ctx))["status"] == "invalid"
    res = await tools.run_tool("note_hostel_interest", {"level": "confirmed", "on_behalf_of_child": True}, ctx)
    assert res["status"] == "noted" and "form" in res["note"]
    st = (await memory.get_conversation_state(s, "c1"))["hostel"]
    assert st["model_level"] == "confirmed" and st["parent"] is True
    assert "note_hostel_interest" in tools.select_tools_for_message("I want to book a hostel room")


# ------------------------------------------------------------------------------------------------ the API ----
def test_agent_request_accepts_only_a_valid_home_state_shape():
    ok = AgentRequest(session_id="a" * 20, message="My home state: Kerala",
                      home_state={"choice": "select", "state_code": "KL"})
    assert ok.home_state.state_code == "KL"
    for bad in ({"choice": "book"}, {"choice": "select", "state_code": "kl; drop"}):
        with pytest.raises(ValidationError):
            AgentRequest(session_id="a" * 20, message="x", home_state=bad)


def test_lead_create_validates_the_home_state():
    assert LeadCreate(name="Asha Verma", phone="9000000001", home_state="telangana").home_state == "Telangana"
    assert LeadCreate(name="Asha Verma", phone="9000000001").home_state is None
    with pytest.raises(ValidationError):
        LeadCreate(name="Asha Verma", phone="9000000001", home_state="Atlantis")


def test_the_migration_is_idempotent_and_keeps_existing_data():
    import pathlib
    text = (pathlib.Path(__file__).parents[1] / "alembic" / "versions" /
            "m3n4o5p6q789_add_lead_home_state_and_hostel_interest.py").read_text()
    for col in ("home_state VARCHAR(100)", "hostel_interested BOOLEAN NOT NULL DEFAULT FALSE",
                "hostel_interest_at TIMESTAMPTZ", "state_captured_at TIMESTAMPTZ"):
        assert f"ADD COLUMN IF NOT EXISTS {col}" in text
    assert "CREATE INDEX IF NOT EXISTS idx_leads_home_state" in text
    assert "WHERE hostel_interested = TRUE" in text
    assert "DELETE" not in text.upper().replace("ON DELETE", "")


# ------------------------------------------------------------------------- the database (leads, admin) ----
def _phone():
    return "9" + "".join(random.choice("0123456789") for _ in range(9))


@contextlib.asynccontextmanager
async def _db():
    """A database session for one test (opened inside the test's own event loop); its leads are removed after."""
    from app.db.session import async_session_factory, engine
    from app.models.lead import ProspectiveLead
    made: list[str] = []
    # each test runs in its own event loop: start from a fresh pool (connections of another loop are dropped,
    # not closed) and leave none behind for the next test
    await engine.dispose(close=False)
    async with async_session_factory() as session:
        try:
            yield session, made
        finally:
            await session.rollback()
            if made:
                await session.execute(delete(ProspectiveLead).where(ProspectiveLead.phone.in_(made)))
                await session.commit()
    await engine.dispose()


async def _lead(session, made, phone=None, **kw):
    from app.services import lead_service
    phone = phone or _phone()
    made.append(phone)
    return await lead_service.create_lead(session, LeadCreate(name="Asha Verma", phone=phone, **kw))


async def test_create_lead_copies_the_chat_values():
    async with _db() as (session, made):
        lead = await _lead(session, made, home_state="KA", hostel_interested=True)
        assert lead.home_state == "Karnataka" and lead.hostel_interested is True
        assert lead.hostel_interest_at and lead.state_captured_at
        plain = await _lead(session, made)
        assert plain.home_state is None and plain.hostel_interested is False


async def test_sync_updates_the_students_leads_and_keeps_the_rest():
    async with _db() as (session, made):
        from app.services import lead_service
        phone = _phone()
        a = await _lead(session, made, phone=phone, program_interest="B.Tech CSE", score="90%")
        b = await _lead(session, made, phone="+91 " + phone)
        other = await _lead(session, made)
        n = await lead_service.sync_hostel_fields(session, phone=phone, home_state="Kerala", hostel_interested=True)
        assert n == 2
        for lead in (a, b):
            await session.refresh(lead)
            assert lead.home_state == "Kerala" and lead.hostel_interested and lead.hostel_interest_at
        assert a.program_interest == "B.Tech CSE" and a.score == "90%" and a.name == "Asha Verma"
        await session.refresh(other)
        assert other.home_state is None and other.hostel_interested is False
        first_interest = a.hostel_interest_at
        # the same values again: nothing changes; a correction moves the state, the interest time stays
        assert await lead_service.sync_hostel_fields(session, phone=phone, home_state="Kerala", hostel_interested=True) == 0
        await lead_service.sync_hostel_fields(session, phone=phone, home_state="Goa", hostel_interested=True)
        await session.refresh(a)
        assert a.home_state == "Goa" and a.hostel_interest_at == first_interest
        # the student later says no
        await lead_service.sync_hostel_fields(session, phone=phone, hostel_interested=False)
        await session.refresh(a)
        assert a.hostel_interested is False and a.home_state == "Goa"


async def test_the_bridge_syncs_from_the_profile():
    async with _db() as (session, made):
        from app.services.agent_bridge import agent_hostel_syncer
        lead = await _lead(session, made)
        n = await agent_hostel_syncer({"phone": lead.phone, "home_state": "Telangana", "hostel_interested": True,
                                       "hostel_interest_at": datetime.now(timezone.utc).isoformat()})
        assert n == 1
        await session.refresh(lead)
        assert lead.home_state == "Telangana" and lead.hostel_interested


async def test_insights_count_unique_students():
    async with _db() as (session, made):
        from app.services import lead_service
        day = datetime(2001, 1, 1, tzinfo=timezone.utc) + timedelta(days=random.randint(0, 3000))
        p1, p2, p3, p4 = _phone(), _phone(), _phone(), _phone()
        await _lead(session, made, phone=p1, home_state="Telangana", hostel_interested=True, hostel_interest_at=day)
        await _lead(session, made, phone=p1, home_state="Telangana", hostel_interested=True, hostel_interest_at=day)
        await _lead(session, made, phone=p2, home_state="Kerala", hostel_interested=True, hostel_interest_at=day)
        await _lead(session, made, phone=p3, hostel_interested=True, hostel_interest_at=day)       # no state given
        await _lead(session, made, phone=p4, home_state="Outside India", hostel_interested=True, hostel_interest_at=day)
        await _lead(session, made, home_state="Goa", hostel_interest_at=day)                     # not interested
        data = await lead_service.hostel_insights(session, date_from=day, date_to=day + timedelta(hours=1))
        assert data["total_interested"] == 4
        assert (data["telangana"], data["other_states"], data["outside_india"], data["not_provided"]) == (1, 1, 1, 1)
        assert data["states_represented"] == 2 and data["completion_rate"] == 75.0
        assert {r["state"]: r["count"] for r in data["by_state"]} == {"Telangana": 1, "Kerala": 1, "Outside India": 1}
        empty = await lead_service.hostel_insights(session, date_from=day - timedelta(days=2),
                                                   date_to=day - timedelta(days=1))
        assert empty["total_interested"] == 0 and empty["completion_rate"] == 0.0


async def test_admin_routes_need_the_key_and_filter_and_export():
    async with _db() as (session, made):
        from app.main import app
        phone = _phone()
        await _lead(session, made, phone=phone, home_state="Mizoram", hostel_interested=True)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for path in ("/api/v1/admin/leads/hostel-insights", "/api/v1/admin/leads?home_state=Mizoram",
                         "/api/v1/admin/leads/export?hostel_interested=true"):
                assert (await client.get(path)).status_code in (401, 403, 422)   # no key: refused
            h = {"X-Admin-Key": settings.ADMIN_API_KEY}
            res = await client.get("/api/v1/admin/leads", params={"home_state": "Mizoram", "hostel_interested": "true",
                                                                  "search": phone}, headers=h)
            assert res.status_code == 200
            items = res.json()["items"]
            assert len(items) == 1 and items[0]["home_state"] == "Mizoram" and items[0]["hostel_interested"] is True
            assert items[0]["hostel_interest_at"] and items[0]["state_captured_at"]
            none = await client.get("/api/v1/admin/leads", params={"home_state": "not_provided", "search": phone},
                                    headers=h)
            assert none.json()["total"] == 0
            ins = await client.get("/api/v1/admin/leads/hostel-insights", headers=h)
            assert ins.status_code == 200 and ins.json()["total_interested"] >= 1
            csv = await client.get("/api/v1/admin/leads/export", params={"search": phone}, headers=h)
            assert csv.status_code == 200
            header, row = csv.text.strip().splitlines()[:2]
            assert header.startswith("ID,Name") and "Home State,Hostel Interested,Hostel Interest At,State Captured At" in header
            assert ",Mizoram,Yes," in row


async def test_public_lead_endpoint_refuses_an_unknown_state():
    from app.main import app
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.post("/api/v1/leads", json={"name": "Asha Verma", "phone": "9000000002",
                                                       "metadata": {"consent_given": True}, "home_state": "Atlantis"})
        assert res.status_code == 422
