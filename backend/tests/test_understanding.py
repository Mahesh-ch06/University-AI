"""The understanding pass (docs/90): read the turn, plan the reply, fail open. Synthetic messages only."""
from __future__ import annotations

import asyncio
import json
import uuid

from google.genai import types

from app.services import app_settings
from app.sru_agent import agent, config, memory, understanding
from app.sru_agent.response_builder import _reply_brief


def _plan(**over) -> str:
    data = {
        "resolved": "Is there a hostel for B.Tech CSE students at SRU?",
        "asks": [{"ask": "Is there a hostel", "cover": "boys and girls blocks, rooms"}],
        "leave_out": ["fees", "apply offers", "placements"],
        "clarify": "",
        "shape": "short",
        "end_with": "none",
        "who": "parent",
        "tone": "neutral",
    }
    data.update(over)
    return json.dumps(data)


# ---- parse -----------------------------------------------------------------------------------------------------------
def test_a_plan_is_parsed_and_capped():
    raw = _plan(asks=[{"ask": f"ask {i}", "cover": "x"} for i in range(6)],
                leave_out=["fees", "Fees", "a", "b", "c", "d", "e"])
    u = understanding.parse(raw)
    assert u is not None
    assert len(u.asks) == 3 and u.asks[0] == {"ask": "ask 0", "cover": "x"}
    assert u.leave_out == ["fees", "a", "b", "c", "d"]          # duplicates dropped, at most five
    assert (u.shape, u.end_with, u.who, u.tone) == ("short", "none", "parent", "neutral")


def test_a_plan_never_carries_figures():
    u = understanding.parse(_plan(
        resolved="What is the fee? It is ₹2,50,000 per year",
        asks=[{"ask": "Average package", "cover": "mention 6 LPA and 1,20,000 rupees"}]))
    text = understanding.render(u)
    assert "₹" not in text and "2,50,000" not in text and "6 LPA" not in text and "1,20,000" not in text


def test_bad_or_empty_output_gives_no_plan():
    assert understanding.parse(None) is None
    assert understanding.parse("not json") is None
    assert understanding.parse("[1, 2]") is None
    assert understanding.parse(_plan(resolved="", asks=[], clarify="")) is None
    fenced = "```json\n" + _plan() + "\n```"
    assert understanding.parse(fenced) is not None
    odd = understanding.parse(_plan(shape="essay", end_with="pitch", who="robot", tone="hyped"))
    assert (odd.shape, odd.end_with, odd.who, odd.tone) == ("short", "none", "unknown", "neutral")


# ---- render ----------------------------------------------------------------------------------------------------------
def test_the_note_is_a_plan_without_facts():
    note = understanding.render(understanding.parse(_plan()))
    assert note.startswith("UNDERSTANDING OF THIS MESSAGE")
    assert "holds no facts" in note
    assert "They are asking (a parent or family member)" in note
    assert "Answer exactly this, in this order: 1) Is there a hostel (cover: boys and girls blocks, rooms)" in note
    assert "Leave out (not asked): fees; apply offers; placements" in note
    assert "no closing question or offer" in note
    assert "exactly as the sources word them" in note and "say so plainly" in note
    assert understanding.render(None) is None


def test_a_missing_detail_becomes_one_question_and_nothing_else():
    note = understanding.render(understanding.parse(_plan(
        resolved="What is the fee?", asks=[], clarify="Which programme are you asking about")))
    assert "ask only this, briefly, and answer nothing else yet: Which programme are you asking about?" in note
    assert "Answer exactly this" not in note


# ---- input -----------------------------------------------------------------------------------------------------------
def test_the_input_holds_recent_turns_known_facts_and_the_message_but_no_contact_details():
    history = [{"role": "user", "text": f"old question {i}"} for i in range(10)]
    history.append({"role": "model", "text": "B.Tech CSE is a four-year programme. Would you like the hostel details?"})
    profile = {"name": "Asha Verma", "phone": "9000012345", "is_parent": True, "home_state": "Telangana"}
    text = understanding.build_input("yes", history, known=understanding.known_facts(
        profile, {"active_program": "btech_cse", "active_topic": "programme"}))
    assert "old question 4" not in text and "old question 9" in text    # the last six turns only
    assert "Assistant: B.Tech CSE is a four-year programme." in text
    assert '"asker": "parent"' in text and '"home_state": "Telangana"' in text and "btech_cse" in text
    assert "Asha" not in text and "9000012345" not in text
    assert text.endswith("THIS MESSAGE: yes")


# ---- the call fails open ---------------------------------------------------------------------------------------------
def test_the_call_fails_open():
    async def slow(instructions, payload):
        await asyncio.sleep(1)
        return _plan()

    async def broken(instructions, payload):
        raise RuntimeError("quota")

    seen = {}

    async def good(instructions, payload):
        seen["instructions"], seen["payload"] = instructions, payload
        return _plan()

    async def go():
        assert await understanding.understand("hostel?", [], call=None) is None
        assert await understanding.understand("  ", [], call=good) is None
        assert await understanding.understand("hostel?", [], call=slow, timeout=0.05) is None
        assert await understanding.understand("hostel?", [], call=broken) is None
        return await understanding.understand("and the hostel?", [], call=good)

    plan = asyncio.run(go())
    assert plan is not None and plan.asks
    assert "You do NOT answer" in seen["instructions"]          # prompts/understanding.md
    assert seen["payload"].endswith("THIS MESSAGE: and the hostel?")


# ---- the brief -------------------------------------------------------------------------------------------------------
def test_the_plan_leads_the_turn_notes_and_the_no_fee_rule_has_no_pitch():
    note = understanding.render(understanding.parse(_plan()))
    brief = _reply_brief("is there a hostel", None, understanding_note=note)
    assert brief.startswith("UNDERSTANDING OF THIS MESSAGE")
    assert "NO UNASKED FEE DISCLOSURE" in brief
    for pitch in ("Highlight value", "WhatsApp connect", "guide toward eligibility"):
        assert pitch not in brief
    assert "UNDERSTANDING" not in (_reply_brief("is there a hostel", None) or "")


# ---- end to end with a scripted model --------------------------------------------------------------------------------
class _Model:
    def __init__(self):
        self.prompts = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="Yes, SRU has separate hostel blocks for boys and girls.")]))])


def _run(monkeypatch, understander):
    app_settings.set_for_tests(ai_answers=True)
    fake = _Model()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(agent, "_understander", lambda client=None: understander)

    async def go():
        sid, conv = f"qa-understand-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_profile(sid, name="Asha Verma", phone="9000012345", welcome_actions_shown=True)
        events = [ev async for ev in agent.run_agent("does sru have hostels for first years and how are the rooms",
                                                     sid, conv, source="typed")]
        return next((e for e in reversed(events) if e.get("type") == "done"), {})
    return fake, asyncio.run(go())


def test_the_plan_reaches_the_answer_prompt(monkeypatch):
    calls = []

    async def understander(instructions, payload):
        calls.append(payload)
        return _plan()

    fake, done = _run(monkeypatch, understander)
    assert calls, "the understanding call ran for a typed question"
    assert done.get("answer")
    assert any("UNDERSTANDING OF THIS MESSAGE" in p and "Leave out (not asked): fees" in p for p in fake.prompts)


def test_a_failed_understanding_leaves_the_turn_as_before(monkeypatch):
    async def understander(instructions, payload):
        raise RuntimeError("model down")

    fake, done = _run(monkeypatch, understander)
    assert done.get("answer")
    assert fake.prompts and not any("UNDERSTANDING OF THIS MESSAGE" in p for p in fake.prompts)


def test_the_understander_is_never_used_with_a_scripted_client(monkeypatch):
    monkeypatch.setattr(config, "AGENT_UNDERSTANDING", True)
    assert agent._understander(client=object()) is None
    monkeypatch.setattr(config, "AGENT_UNDERSTANDING", False)
    assert agent._understander() is None
