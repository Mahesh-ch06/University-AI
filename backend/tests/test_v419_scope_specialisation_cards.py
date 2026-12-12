"""Mahesh's second chat (1 Dec 2026).

1. Typing "Mtech" listed the specialisations as text with "Yes / No" chips: it now shows a specialisation card
   (like the programme card) and specialisation chips; picking one ("M.Tech VLSI") continues with that choice.
2. After switching to M.Tech the chips still offered "B.Tech CSE fee and scholarship": chips follow the programme
   being discussed now (active_program).
3. "Hi" then "Hello" got the same fixed line: mid-chat small talk is written by the model (when AI answers are on).
4. A "✓ Callback Requested" card appeared under an unrelated answer: the model re-called the callback tool, the
   duplicate check answered "already saved", and that was drawn as a new card. A repeat never draws a card.
5. "Explain the LED and solar cell concept for my sem exam" was answered: the prompt's SCOPE block keeps SRU Buddy
   to admissions (no tutoring).
6. The welcome message got "I couldn't verify every amount" because of "₹6 to ₹6.5 LPA".
7. YouTube links opened from the widget showed "www.youtube.com is blocked" (sandboxed popup + COOP).
"""
from __future__ import annotations

import pathlib
import uuid

import pytest
from google.genai import types

from app.services.card_service import build_specialisation_card
from app.sru_agent import agent, answer_check, dialogue, fees, memory, tools
from app.sru_agent.prompt import build_static_prefix


# ------------------------------------------------------------------------------------------ specialisation card
def test_specialisation_card_lists_every_official_mtech_specialisation():
    card = build_specialisation_card("mtech")
    assert card["type"] == "counsellor_program_selection"
    names = [p["name"] for p in card["programs"]]
    assert len(names) == 9 and "M.Tech VLSI" in names and "M.Tech Power Electronics" in names
    for prog in card["programs"]:
        assert fees.find_program(prog["name"]) == "mtech"                 # the click names the programme...
        assert fees.named_specialisation("mtech", prog["name"]) == prog["short"]   # ...and the specialisation
        assert prog["annual_tuition"] == fees.inr(fees.load_data()["programs"]["mtech"]["tuition_per_year"])
    assert len({p["key"] for p in card["programs"]}) == 9


def test_no_specialisation_card_for_a_programme_without_specialisations():
    assert build_specialisation_card("bba") is None


@pytest.mark.parametrize("pick,label", [("M.Tech VLSI", "M.Tech (VLSI)"),
                                         ("M.Tech Construction Technology & Management",
                                          "M.Tech (Construction Technology & Management)"),
                                         ("M.Sc Agronomy", "M.Sc (Agronomy)")])
def test_a_picked_specialisation_continues_with_that_choice(pick, label):
    assert dialogue._broad_program(pick)[0] == fees.find_program(pick)
    reply = dialogue.decide(pick, {}, {})
    assert label in reply["text"] and reply["chips"][:2] == ["Eligibility", "Fees"]


# ------------------------------------------------------------------------------------------ amount check
def test_salary_ranges_are_not_flagged_as_unverified_fees():
    text = "Average package across engineering ranges from ₹6 to ₹6.5 LPA; top offer ₹51 LPA; ₹76+ Cr raised."
    assert answer_check.check(text)[1] == []
    assert answer_check.check("Average ₹6–6.5 LPA")[1] == []


def test_an_unknown_fee_is_still_flagged():
    out, problems = answer_check.check("The B.Tech CSE hostel fee is ₹12,345 a year.")
    assert problems and "couldn't verify" in out


# ------------------------------------------------------------------------------------------ scope
def test_prompt_keeps_sru_buddy_to_admissions():
    prompt = build_static_prefix()
    scope = prompt[prompt.index("SCOPE:"):prompt.index("ANTI-REPETITION")]
    assert prompt.index("SCOPE:") < prompt.index("TOOLS FIRST")          # read before everything else
    assert "Never teach subject or exam topics, even for SRU exams or as follow-ups" in scope
    assert "SRU's own rules are fine" in scope                            # attendance, grading... stay in scope


# ------------------------------------------------------------------------------------------ widget
def test_widget_popups_escape_the_sandbox():
    widget = (pathlib.Path(__file__).resolve().parents[2] / "frontend" / "public" / "widget.js").read_text()
    line = next(ln for ln in widget.splitlines() if 'setAttribute("sandbox"' in ln)
    assert "allow-popups-to-escape-sandbox" in line and "allow-top-navigation" not in line


# ------------------------------------------------------------------------------------------ whole turns
def _text(text: str) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_text(text=text)]))])


def _call(name: str, args: dict) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_function_call(name=name, args=args)]))])


class _Client:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


async def _turn(text, sid, conv, client, source="typed"):
    return [ev async for ev in agent.run_agent(text, sid, conv, client=client, source=source)][-1]


@pytest.mark.asyncio
async def test_typed_mtech_shows_the_specialisation_card_and_chips():
    sid, conv = f"spec-{uuid.uuid4().hex[:8]}", f"conv-spec-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Mahesh", phone="9876545712", welcome_actions_shown=True,
                                program_interest="btech_cse")
    done = await _turn("Mtech", sid, conv, _Client(_text("Which M.Tech specialisation are you interested in?")))
    card = next(c for c in done["cards"] if c.get("type") == "counsellor_program_selection")
    assert card["title"].startswith("Which M.Tech specialisation")
    assert done["suggestions"] and all(s.startswith("M.Tech ") for s in done["suggestions"])
    assert "Yes" not in done["suggestions"] and not any("B.Tech" in s for s in done["suggestions"])


@pytest.mark.asyncio
async def test_chips_follow_the_programme_being_discussed():
    sid, conv = f"chip-{uuid.uuid4().hex[:8]}", f"conv-chip-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Mahesh", phone="9876545712", welcome_actions_shown=True,
                                program_interest="btech_cse")
    await memory.update_conversation_state(sid, conv, active_program="mtech")
    done = await _turn("Tell me about the M.Tech VLSI programme structure", sid, conv,
                       _Client(_text("M.Tech is a two-year programme.")))
    assert not any("B.Tech CSE" in s for s in done.get("suggestions") or [])


@pytest.mark.asyncio
async def test_a_repeated_callback_call_draws_no_new_card_and_sends_nothing():
    sid, conv = f"cb-{uuid.uuid4().hex[:8]}", f"conv-cb-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Mahesh Kumar", phone="9876545712", welcome_actions_shown=True,
                                last_lead_id="lead-abc12345", last_lead_key="callback:5712:")
    sent = []

    async def saver(lead):
        sent.append(lead)
        return {"id": "lead-new"}
    tools.set_lead_saver(saver)
    try:
        client = _Client(_call("request_counsellor_callback",
                               {"name": "Mahesh Kumar", "phone": "9876545712", "consent": True}),
                         _text("As per the fee circular, one special concession category per year applies."))
        done = await _turn("University nominee says I can apply for 2, I am with the admission director", sid, conv,
                           client)
    finally:
        tools.set_lead_saver(None)
    assert sent == []
    assert not any(c.get("type") == "request_counsellor_callback" for c in done.get("cards") or [])


@pytest.mark.asyncio
async def test_mid_chat_greetings_are_written_by_the_model(monkeypatch):
    seen = []
    original = agent._small_talk_reply

    def spy(kind, *a, **kw):
        seen.append(kw.get("no_llm"))
        return original(kind, *a, **kw)
    monkeypatch.setattr(agent, "_small_talk_reply", spy)
    sid, conv = f"hi-{uuid.uuid4().hex[:8]}", f"conv-hi-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Mahesh", phone="9876545712", welcome_actions_shown=True)
    await _turn("Hi", sid, conv, None)
    await _turn("Hello", sid, conv, None)
    assert seen == [True, False]     # the first greeting may use the quick line; the next one is the model's
