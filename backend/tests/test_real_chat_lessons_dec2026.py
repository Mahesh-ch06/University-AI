"""Lessons from the export of 1,007 real student chats (10 Dec 2026). Each test is a failure seen in those chats,
rewritten with synthetic details (no real names or numbers)."""
from __future__ import annotations

import asyncio
import json
import uuid

from google.genai import types

from app.services import app_settings
from app.sru_agent import agent, answer_check, fee_intake, fees, intents, memory


# ---- programme matching ----------------------------------------------------------------------------------------
def test_a_named_branch_beats_a_specialisation_word():
    # "join in ece aiml" was read as B.Tech CSE because "aiml" is a longer alias than "ece"
    assert fees.find_program("join in ece aiml") == "btech_ece"
    assert fees.find_program("ece data science") == "btech_ece"
    assert fees.find_program("B.Tech ECE (AIML, VLSI, Robotics)") == "btech_ece"
    # a specialisation alone, or with CSE, is still CSE
    assert fees.find_program("aiml") == "btech_cse"
    assert fees.find_program("cse aiml") == "btech_cse"
    assert fees.find_program("B.Tech CSE (AIML, Data Science)") == "btech_cse"


def test_a_specialisation_the_branch_does_not_offer_is_named():
    spec, others = fees.specialisation_not_offered("btech_eee", "join in eee robotics")
    assert spec == "Robotics and Automation"
    assert "B.Tech ECE" in others and "B.Tech Mechanical" in others and "B.Tech EEE" not in others
    assert fees.specialisation_not_offered("btech_ece", "ece robotics") is None
    assert fees.specialisation_not_offered("btech_mech", "mech robotics") is None
    assert fees.specialisation_not_offered("btech_eee", "eee electric vehicles") is None
    assert fees.specialisation_not_offered("bba", "bba data science") is None


# ---- names ---------------------------------------------------------------------------------------------------------
def test_a_description_is_not_a_name():
    # "I'm new to SR University..." saved the name "New", and a callback was offered to "New"
    for msg in ("I'm new to SR University and curious to explore the campus", "I am new here",
                "I'm curious about hostels", "I am lost in this website"):
        assert intents.extract_name(msg, bare_ok=True) is None, msg
    assert intents.extract_name("I am Arjun", bare_ok=True) == "Arjun"
    assert intents.extract_name("I am Arjun from Warangal") == "Arjun"
    assert intents.extract_name("i am ravi kumar, 9876543210") == "Ravi Kumar"


# ---- marks ---------------------------------------------------------------------------------------------------------
def test_marks_after_the_word_marks_are_read():
    assert fee_intake.parse_details("naku cse lo join kavali kani na inter marks 450").get("raw_marks") == 450
    assert fee_intake.parse_details("my marks are 930").get("raw_marks") == 930
    # a total is never read as the marks
    assert "raw_marks" not in fee_intake.parse_details("total marks 1000")
    assert "raw_marks" not in fee_intake.parse_details("marks 1000 ki 450")


# ---- reactions -----------------------------------------------------------------------------------------------------
def test_reactions_are_small_talk_but_answers_are_not():
    for msg in ("Haha 😂", "That soo funny", "👋", "ohho nice", "hehe", "wow!", "😂😂", "hmm"):
        assert intents.small_talk(msg) == "reaction", msg
    # "haa" is Telugu for yes, and "ok" / "yes" / "no" answer an offer: never a reaction
    for msg in ("haa", "ok", "yes", "no", "nice, what about hostel fees?"):
        assert intents.small_talk(msg) != "reaction", msg
    assert intents.small_talk("hi") == "greeting"


class _Model:
    def __init__(self):
        self.prompts = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="😄 Glad you liked it! What would you like to know next?")]))])


def _fake_model(monkeypatch):
    app_settings.set_for_tests(ai_answers=True)
    fake = _Model()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEYS", [], raising=False)
    monkeypatch.setattr(agent._ring, "next_key", lambda: None)
    return fake


def _turns(messages, *, profile=True):
    async def go():
        sid, conv = f"lesson-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        if profile:
            await memory.update_profile(sid, name="Asha Verma", phone="9000012345", welcome_actions_shown=True)
        out = []
        for m in messages:
            events = [ev async for ev in agent.run_agent(m, sid, conv, source="typed", require_contact_details=True)]
            out.append(next((e for e in reversed(events) if e.get("type") == "done"), {}))
        return out
    return asyncio.run(go())


def test_a_reaction_gets_a_short_reply_without_a_pitch(monkeypatch):
    fake = _fake_model(monkeypatch)
    done = _turns(["Tell me about placements at SRU", "Haha 😂"])
    # The public overview is now served from the verified guide without generation.
    assert done[0]["cards"][0]["view"] == "overview"
    reaction_prompts = fake.prompts
    assert reaction_prompts, "the reaction is written by the model for this conversation"
    for p in reaction_prompts:
        assert "only reacted" in p
        assert "HANDBOOK PASSAGES ALREADY FOUND FOR THIS MESSAGE" not in p
        assert "VERIFIED FACTS FOR THIS QUESTION (use these" not in p
    assert "verify" not in (done[-1].get("answer") or "").lower()


# ---- eligibility -----------------------------------------------------------------------------------------------------
def test_an_eligibility_question_is_answered_from_the_engine(monkeypatch):
    fake = _fake_model(monkeypatch)
    _turns(["naku cse lo join kavali kani na inter marks 450", "1000 ki nenu eligible kada?"])
    first, second = fake.prompts[0], fake.prompts[-1]
    assert "ELIGIBILITY ALREADY CHECKED" in first and '"minimum_percent": 55' in first
    assert "ELIGIBILITY ALREADY CHECKED" in second and "below_minimum" in second
    assert "never promise exceptions" in second


def test_a_generic_btech_eligibility_question_gets_the_branch_minimums(monkeypatch):
    fake = _fake_model(monkeypatch)
    _turns(["my daughter got 58%, can she join btech?"])
    p = fake.prompts[-1]
    assert "ELIGIBILITY RULES" in p and "55%" in p and "50%" in p


def test_a_branch_without_the_specialisation_is_flagged_to_the_model(monkeypatch):
    fake = _fake_model(monkeypatch)
    _turns(["join in eee robotics"])
    assert "does NOT list Robotics and Automation" in fake.prompts[-1]


# ---- contact gate ----------------------------------------------------------------------------------------------------
def test_a_number_with_the_wrong_length_is_named_and_the_name_kept(monkeypatch):
    _fake_model(monkeypatch)

    async def go():
        sid, conv = f"gate-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        out = []
        for m in ("why is the fee higher than other universities?", "arjun 98765432101"):
            events = [ev async for ev in agent.run_agent(m, sid, conv, source="typed", require_contact_details=True)]
            out.append(next((e for e in reversed(events) if e.get("type") == "done"), {}))
        return out, await memory.get_profile(sid)
    done, profile = asyncio.run(go())
    reply = done[-1].get("answer") or ""
    assert "11 digits" in reply and "10-digit" in reply
    assert "full name" not in reply                      # the name was given and kept
    assert (profile.get("name") or "").lower() == "arjun"
    assert not profile.get("phone")


# ---- internal tool names -----------------------------------------------------------------------------------------
def test_internal_tool_names_never_reach_the_student():
    text, leaked = answer_check.scrub_tool_names(
        "exact eligibility kosam **start_guided_check** dwara verify cheyyachu. 45% takkuva [check_eligibility].")
    assert leaked
    assert "start_guided_check" not in text and "check_eligibility" not in text and "[" not in text
    assert "a quick eligibility check" in text
    out, problems = answer_check.check("Shall I arrange `request_counsellor_callback`?", said="yes")
    assert "request_counsellor_callback" not in out and "internal tool name removed" in problems
    assert answer_check.scrub_tool_names("No tools here.") == ("No tools here.", False)


def test_the_prompt_and_turn_notes_ask_for_agent_behaviour():
    from app.sru_agent.prompt import build_system_prompt, build_static_prefix
    from app.sru_agent.response_builder import build_target_capture_brief, situation_note
    assert "Never invent the student's marks" in build_static_prefix()
    assert len(build_system_prompt()) < 10000                 # the static prompt stays small; turn notes carry the rest
    rec = situation_note("am asking u ? which one I have choose")
    assert rec and "never refuse" in rec and "ONE question" in rec
    assert "SAID NO" in (situation_note("No") or "") and "SAID NO" in (situation_note("ledu") or "")
    assert situation_note("No, I have not written EAPCET") is None
    assert situation_note("what is the fee for cse") is None
    contact = {"apply_online": "https://admission.sru.edu.in/", "whatsapp_number": "+91 83310 03030",
               "phone": "833 100 3030", "email": "admissions@sru.edu.in"}
    first = build_target_capture_brief("B.Tech ECE", contact)
    again = build_target_capture_brief("B.Tech ECE", contact, links_already_given=True)
    assert "admission.sru.edu.in" in first and "admission.sru.edu.in" not in again
    assert "do NOT list the links or numbers again" in again
    json.dumps(again)
