"""Dec 2026 (real widget chat): after the UG programme list, the student TYPED "Cse" and got "Secure your seat for
B.Tech CSE" with Apply / WhatsApp cards and a marks question; tapping the same programme on the list did not.

The list asks "which programme?", so a reply naming one is read as a pick from it - typed or tapped, from the
Explore Programmes buttons or from the model's show_programmes tool - and answered with that programme's key facts
and what to explore next. A bare programme name from a student who never said they want to join is not an
admission choice.
"""
import uuid

import pytest

from app.sru_agent import agent, fees, memory
from tests.test_v410_fresh_answers_and_fee_plan import model  # noqa: F401


async def _turns(messages, sources=None, sid=None, conv=None):
    """Like test_v410's _chat, with each turn's source: "typed" is a message the student typed in the widget."""
    sid = sid or f"pick-{uuid.uuid4().hex[:10]}"
    await memory.update_profile(sid, name="Asha Verma", welcome_actions_shown=True)
    out = []
    for i, m in enumerate(messages):
        src = (sources or {}).get(i)
        done = None
        async for ev in agent.run_agent(m, sid, conv, client=None, **({"source": src} if src else {})):
            if ev["type"] == "done":
                done = ev
        conv = done.get("conversation_id") or conv
        out.append(done)
    return sid, conv, out


def _pushes_admission(done):
    return any(c.get("type") == "get_contact_and_apply_links" and (c.get("data") or {}).get("target_program")
               for c in done.get("cards") or [])


@pytest.mark.parametrize("pick,source", [
    ("Cse", "typed"),
    ("cse", "typed"),
    ("B.Tech Computer Science & Engineering (CSE)", "button"),
])
async def test_a_programme_picked_from_the_list_gets_its_facts_typed_or_tapped(model, pick, source):
    _, _, out = await _turns(["Explore programs offered at SR University", "Undergraduate (UG)", pick],
                             sources={0: "button", 1: "button", 2: source})
    done = out[-1]
    assert not _pushes_admission(done)
    text = done["answer"]
    assert "Secure your seat" not in text and "Apply Online" not in text
    # the programme's key facts from the fee circular, then what to explore next
    prog = fees.load_data()["programs"]["btech_cse"]
    assert "B.Tech Computer Science & Engineering (CSE)" in text
    assert f"at least {prog['min_percent']}%" in text
    assert "What would you like to explore about B.Tech CSE next" in text
    assert done.get("suggestions") and "Eligibility" in done["suggestions"]
    assert model.calls == 0          # a pick from our own list needs no model call


async def test_a_pick_with_a_goal_answers_that_goal(model):
    _, _, out = await _turns(["Explore programs offered at SR University", "Undergraduate (UG)", "cse eligibility"],
                             sources={0: "button", 1: "button", 2: "typed"})
    done = out[-1]
    assert not _pushes_admission(done)
    assert "What would you like to explore about" not in done["answer"]


async def test_the_list_question_closes_when_the_student_moves_on(model):
    sid, conv, out = await _turns(["Explore programs offered at SR University", "Undergraduate (UG)",
                                   "how is the hostel food?"], sources={0: "button", 1: "button", 2: "typed"})
    st = await memory.get_conversation_state(sid, conv)
    dlg = st.get("dialogue") or {}
    assert not dlg.get("catalogue") and dlg.get("step") != "program"


class ListingModel:
    """The model answers "what UG courses do you have?" with its show_programmes tool, then one sentence."""

    def __init__(self):
        self.calls = 0
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        from google.genai import types
        self.calls += 1
        if self.calls == 1:
            part = types.Part.from_function_call(name="show_programmes", args={"level": "ug"})
        else:
            part = types.Part.from_text(text="Here are our undergraduate programmes, grouped by area. Tap one!")
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[part]))])


async def test_the_list_shown_by_the_model_also_reads_a_typed_pick(monkeypatch):
    m = ListingModel()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: m)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")
    sid, conv, out = await _turns(["what UG courses do you have?"], sources={0: "typed"})
    assert any(c.get("type") == "programme_catalogue" for c in out[-1].get("cards") or [])
    st = await memory.get_conversation_state(sid, conv)
    assert (st.get("dialogue") or {}).get("catalogue") is True
    calls_before = m.calls
    _, _, out2 = await _turns(["Cse"], sources={0: "typed"}, sid=sid, conv=conv)
    done = out2[-1]
    assert not _pushes_admission(done)
    assert m.calls == calls_before                      # read as a pick from the list: no model call
    assert "What would you like to explore about B.Tech CSE next" in done["answer"]


def test_a_bare_programme_name_is_a_choice_only_with_admission_intent():
    prog = fees.find_program("MBA")
    assert agent._is_target_capture_turn("MBA", prog, {}) is False
    assert agent._is_target_capture_turn("Cse", fees.find_program("Cse"), {}) is False
    assert agent._is_target_capture_turn("MBA", prog, {"admission_intent": True}) is True
    assert agent._is_target_capture_turn("I want to join MBA", prog, {}) is True


@pytest.mark.parametrize("message,active,expected", [
    ("sorry I meant BBA", "fee", "fee"),                 # changes the programme of the fee question
    ("for agriculture", "fee", "fee"),
    ("what about MBA?", "scholarship", "scholarship"),
    ("and for b.tech cse?", "placements", "placements"),
    ("Tell me about BBA", "fee", "programs"),            # a new question about the programme
    ("placements for BBA", "fee", "placements"),
    ("BBA hostel", "fee", "hostel"),
    ("is bba good", "fee", "programs"),
])
def test_a_reply_that_only_changes_the_programme_keeps_the_topic(message, active, expected):
    from app.sru_agent import followups
    assert followups.topic_of(message, None, active_topic=active) == expected


# ---- 11 Dec (student chat export): simple buttons, and plain B.Tech CSE --------------------------------------------

def _buttons(level):
    from app.services import card_service
    card = card_service.build_programme_catalogue_card(level)
    return [p for g in card["groups"] for p in g["programs"]]


@pytest.mark.parametrize("level", ["ug", "pg"])
def test_every_programme_button_is_short_and_sends_that_exact_programme(level):
    for p in _buttons(level):
        assert p["label"] == p["message"]
        assert len(p["label"]) <= 48, p                     # a button, not a sentence
        # a tap opens the programme itself, never the first specialisation listed in its official name
        assert fees.find_program(p["message"]) == p["key"], p
        assert fees.named_specialisation(p["key"], p["message"]) is None, p


def test_plain_btech_cse_has_its_own_button():
    labels = {p["key"]: p["label"] for p in _buttons("ug")}
    assert labels["btech_cse"] == "B.Tech CSE"
    # the official name lists the specialisations; a tap on it opened "AI & ML" instead of core CSE
    full = fees.load_data()["programs"]["btech_cse"]["name"]
    assert fees.named_specialisation("btech_cse", full) == "AIML"


async def test_tapping_btech_cse_opens_core_cse_with_its_specialisations_listed(model):
    _, _, out = await _turns(["Explore programs offered at SR University", "Undergraduate (UG)", "B.Tech CSE"],
                             sources={0: "button", 1: "button", 2: "button"})
    text = out[-1]["answer"]
    assert "B.Tech Computer Science & Engineering (CSE)" in text
    assert "Specialisations:" in text and "one of the B.Tech CSE specialisations" not in text
    assert "What would you like to explore about B.Tech CSE next" in text
    assert model.calls == 0
