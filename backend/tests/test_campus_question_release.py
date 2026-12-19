"""Release check (Dec 2026): facilities AND student life asked in one message are both answered, and nothing is
booked or requested.

"I'm new to SR University and curious to explore the campus. Can you tell me about the campus facilities, student
life, clubs and events?" sent from a tile or chip (source "button") got only the fixed "two ways to explore: Virtual
Tour / In-Person Visit" reply: the words "explore the campus" picked the tour menu. Now a question about the campus is
answered from the verified facts and handbook passages, typed or tapped, and no visit or callback is created.
Through /agent/stream with the test PostgreSQL database and a fake model; synthetic student.
"""
import random
import uuid

import pytest
from google.genai import types
from sqlalchemy import func, select

import app.main  # noqa: F401  (wires the turn logger, conversation resolver and history loader)
from app.sru_agent import agent, memory
from app.sru_agent import router as agent_router
from tests.test_edit_lifecycle import _fresh_db_connections, _turn, production_wiring  # noqa: F401  (fixtures + stream helper)

pytestmark = pytest.mark.asyncio(loop_scope="session")

QUESTION = ("I'm new to SR University and curious to explore the campus. Can you tell me about the campus "
            "facilities, student life, clubs and events?")
TOUR_MENU = "We offer two ways to explore"


class EvidenceModel:
    """Answers each topic only when its verified evidence is in the prompt (so 'both answered' means both had it)."""

    def __init__(self):
        self.aio = self
        self.models = self
        self.prompts = []

    async def generate_content(self, model, contents, config):
        prompt = str(config.system_instruction)
        self.prompts.append(prompt)
        parts = []
        if "maker spaces" in prompt or "research centers" in prompt:
            parts.append("Facilities: 11 interdisciplinary research centers and 14+ maker spaces at SRiX.")
        if "student clubs" in prompt:
            parts.append("Student life: 39 student clubs, sports facilities, hostels and 50+ events a year.")
        text = "\n\n".join(parts) or "I could not find that information."
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text=text)]))])


@pytest.fixture
def model(monkeypatch):
    m = EvidenceModel()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: m)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")
    return m


async def _leads(phone: str) -> int:
    from app.db.session import async_session_factory
    from app.models.lead import ProspectiveLead
    async with async_session_factory() as db:
        return (await db.execute(select(func.count()).select_from(ProspectiveLead)
                                 .where(ProspectiveLead.phone == phone))).scalar() or 0


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["typed", "button"])
async def test_facilities_and_student_life_are_both_answered_and_nothing_is_booked(model, source):
    sid = f"campus-rel-{uuid.uuid4().hex}"
    phone = f"90000{random.randint(10000, 99999)}"                 # synthetic test number
    await memory.update_profile(sid, name="Asha Verma", phone=phone, welcome_actions_shown=True)
    events = await _turn(sid, QUESTION, source=source)
    done = events[-1]
    assert done["type"] == "done", done
    answer = done["answer"]
    assert TOUR_MENU not in answer                                   # not the tour menu
    assert "Facilities:" in answer and "Student life:" in answer      # both parts answered from evidence
    assert model.prompts, "the question must reach the model with the facts"
    state = await memory.get_conversation_state(sid, done["conversation_id"])
    assert state.get("pending_action") not in ("campus_visit", "callback")
    assert not any(t.get("is_action") for t in done.get("tools_used") or [])
    assert (await memory.get_profile(sid)).get("last_lead_id") is None
    assert await _leads(phone) == 0                                  # no visit or callback request saved


@pytest.mark.parametrize("message,intent", [
    ("campus tour", "CAMPUS_TOUR_DISPATCH"),                         # a request for the tour itself still gets it
    ("explore the campus", "CAMPUS_TOUR_DISPATCH"),
    (QUESTION, "GENERAL"),
    ("Tell me about campus facilities and student life", "GENERAL"),
])
def test_tour_menu_only_for_tour_requests(message, intent):
    from app.sru_agent.intents import classify_agent_intent
    assert classify_agent_intent(message.lower()) == intent
