"""Phase 2 of docs/101 (15 Dec 2026, owner): warm, professional replies without scripted text.

The owner's examples ("I came from your ad", "I'm impressed", "I'm just curious") are examples only: no reply
is written for them. The model gets one general rule (acknowledge what the student shares, genuinely, with no
unsourced claims) and the name brief asks it to thank the student for sharing their name. Fixed text is used only
by the deterministic joining steps and when the model can't be used.
"""
import uuid

import pytest
from google.genai import types

from app.sru_agent import agent, followups, prompt
from app.sru_agent.agent import run_agent


def _text(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part.from_text(text=text)]))])


class ProdModel:
    def __init__(self, reply="Here is what I found in the official sources."):
        self.reply, self.calls = reply, 0
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.calls += 1
        return _text(self.reply)


async def _say(message, session=None, conv=None, model=None):
    session = session or f"warm-{uuid.uuid4().hex[:10]}"
    conv = conv or f"conv-{uuid.uuid4().hex[:8]}"
    events = [e async for e in run_agent(message, session, conv, client=model or ProdModel())]
    return next(e for e in events if e["type"] == "done")


# ------------------------------------------------------------------ a question asking for a typed detail
@pytest.mark.parametrize("answer", [
    "Hello, and welcome to SR University! May I know your name?",
    "I'll help you with that right away. May I know your name first?",
    "Could you share your mobile number?",
    "Can you tell me your marks?",
])
def test_a_question_asking_for_a_detail_is_not_yes_no(answer):
    assert not followups.needs_yes_no(answer)
    assert followups.ensure_fixed_chips([], answer=answer) == []


@pytest.mark.parametrize("answer", [
    "Would you like me to prepare your fee chart?",
    "Shall I show you the hostel rooms?",
    "Do you want to check your eligibility?",
])
def test_real_yes_no_questions_keep_yes_and_no(answer):
    assert followups.needs_yes_no(answer)


@pytest.mark.asyncio
async def test_the_name_question_has_no_buttons():
    done = await _say("hi")
    assert "name" in done["answer"].lower()
    assert "Yes" not in (done.get("suggestions") or [])
    assert not done.get("suggestions")


# ------------------------------------------------------------------ the name brief and its fallback
def test_name_brief_thanks_the_student_without_scripted_words():
    brief = agent._SMALL_TALK_BRIEFS["name_given"]
    assert "thank them for sharing it" in brief and "first name once" in brief and "no nicknames" in brief
    assert agent._SMALL_TALK_FALLBACK["name_given"].format(name="Kiran").startswith("Thank you, Kiran")


# ------------------------------------------------------------------ the joining steps (deterministic)
@pytest.mark.asyncio
async def test_joining_is_welcomed_and_explains_the_steps():
    model = ProdModel()
    done = await _say("I want to join", model=model)
    assert done["answer"].startswith("That's great! I'd be glad to guide you through joining, step by step.")
    assert "Which programme or course" in done["answer"]
    assert model.calls == 0


@pytest.mark.asyncio
async def test_pg_joining_is_welcomed_too():
    done = await _say("I want to join a PG programme")
    assert "guide you through joining" in done["answer"] or "postgraduate" in done["answer"].lower()


# ------------------------------------------------------------------ the general rule, not scripts
def test_prompt_has_one_general_warmth_rule_and_no_scripted_replies():
    text = prompt.build_system_prompt()
    assert "first acknowledge it in one genuine sentence that fits what they said (no unsourced claims)" in text
    # 16 Dec 2026 (owner: "understand and answer, not blindly"): a bare acknowledgement ends the conversation
    assert "if they asked nothing, ask ONE question about their plans" in text
    for scripted in ("glad you came from our ads", "I'm really impressed", "Mr. Mahesh", "it's good to hear you are"):
        assert scripted.lower() not in text.lower()
    assert "never use informal nicknames" in text.lower()
    assert len(text) < 10_000
