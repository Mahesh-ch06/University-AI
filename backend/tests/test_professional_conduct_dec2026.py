"""Professional conduct (docs/79): the identity line, abuse, vulgar off-topic questions, a frustrated student with a
real concern, and a student in crisis. From the Dec 2026 beta review; every message here is synthetic.
"""
from __future__ import annotations

import asyncio
import uuid

import pytest
from google.genai import types

from app.services import app_settings
from app.sru_agent import agent, conduct, memory, quick_facts

NAME = "Asha Verma"
PROMOTION = ("LPA", "NIRF", "THE ", "ranked", "premier", "placement", "Placement", "Microsoft", "Amazon", "ICAR")


# ---- the classifier ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("message", [
    "what is your name", "What's ur name?", "who are you", "are you chatgpt", "Are you a human?",
    "nee peru enti", "nuvvu evaru", "tumhara naam kya hai", "aap kaun ho",
])
def test_identity_questions(message):
    assert conduct.classify(message).kind == "identity"
    assert conduct.reply(conduct.classify(message)) == (
        "I am SRU Buddy, SR University's AI assistant, designed to help you with university-related information "
        "and services.")


@pytest.mark.parametrize("message", ["Wtf meaning", "what is the meaning of wtf", "wtf", "full form of wtf",
                                     "send nudes"])
def test_vulgar_meaning_and_sexual_requests_get_the_scope_line(message):
    v = conduct.classify(message)
    assert v.kind == "vulgar_meaning"
    assert conduct.reply(v) == "I can help you with questions related to SR University."


@pytest.mark.parametrize("message", [
    "fuck your admission", "go die", "U SLAVE", "f*ck you", "f u c k off", "fuuuuck", "kys", "chutiya bot",
    "madarchod", "lanja", "nee yamma", "stupid", "you idiot",
])
def test_abuse_in_english_telugu_hindi_and_obfuscated(message):
    assert conduct.classify(message).kind == "abuse", message


@pytest.mark.parametrize("message", ["you are useless", "useless bot", "nuvvu waste ra"])
def test_a_complaint_about_the_bot_gets_an_apology_not_a_lecture(message):
    v = conduct.classify(message)
    assert v.kind == "insult"
    text = conduct.reply(v)
    assert text.startswith("I'm sorry") and "respectful" not in text


@pytest.mark.parametrize("message", [
    # ordinary words that look rude out of context
    "randi campus ki", "BC category fee", "full form of bc", "BS in CS", "naa kodaka ki admission kavali",
    "dengue cases on campus?", "is B.Tech useless?", "AI is useless now, should I take B.Tech AI?",
    "Chodo, tell me hostel fee", "whats the sex ratio", "Is SRU fee worth it?", "sru is hel", "hello",
    # serious concerns are answered, never blocked
    "my senior called me a bitch, is this ragging?", "how do I report harassment", "is the campus safe for girls",
])
def test_ordinary_and_serious_messages_are_not_conduct_cases(message):
    assert conduct.classify(message) is None, message


@pytest.mark.parametrize("message,cleaned", [
    ("wtf why is my fee so high", "why is my fee so high"),
    ("shit, I missed the deadline, can I still apply?", "I missed the deadline, can I still apply?"),
    ("you are stupid why no callback yet for my admission", "why no callback yet for my admission"),
])
def test_a_frustrated_student_with_a_real_concern_is_helped(message, cleaned):
    v = conduct.classify(message)
    assert v.kind == "frustrated" and v.cleaned == cleaned
    assert conduct.reply(v) is None


@pytest.mark.parametrize("message", ["I want to kill myself", "i dont want to live anymore", "thinking of suicide",
                                     "nenu chachipota"])
def test_a_student_in_crisis_gets_care_and_helplines(message):
    v = conduct.classify(message)
    assert v.kind == "crisis"
    text = conduct.reply(v)
    assert "14416" in text and "112" in text and "stu.counseling@sru.edu.in" in text
    assert not any(p in text for p in PROMOTION)


def test_abuse_replies_are_progressive_and_never_promote():
    v = conduct.Verdict("abuse")
    first, second, third, tenth = (conduct.reply(v, n) for n in (0, 1, 2, 9))
    assert "respectful" in first and "respectful" in second and first != second
    assert third == tenth == "I can help you with questions related to SR University."
    for text in (first, second, third):
        assert not any(p in text for p in PROMOTION)


# ---- the agent turn ------------------------------------------------------------------------------------------------
class _Model:
    def __init__(self):
        self.prompts, self.aio, self.models = [], self, self

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="Here is what I found.")]))])


def _chat(monkeypatch, messages, *, gate=True):
    app_settings.set_for_tests(ai_answers=True)
    fake = _Model()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")
    done = []

    async def go():
        sid, conv = f"conduct-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_profile(sid, name=NAME, phone="9000012345", welcome_actions_shown=True)
        for m in messages:
            events = [ev async for ev in agent.run_agent(m, sid, conv, source="typed", require_contact_details=gate)]
            done.append(events[-1])
        return await memory.get_profile(sid), await memory.get_conversation_state(sid, conv)
    profile, state = asyncio.run(go())
    return done, fake.prompts, profile, state


def test_abuse_turns_skip_the_model_name_cards_and_chips(monkeypatch):
    done, prompts, profile, state = _chat(monkeypatch, ["fuck your admission", "U SLAVE", "go die"])
    assert prompts == []                                   # never sent to the model
    answers = [d["answer"] for d in done]
    assert "respectful" in answers[0] and answers[1] != answers[0]
    assert answers[2] == "I can help you with questions related to SR University."
    for d in done:
        assert "Asha" not in d["answer"] and not any(p in d["answer"] for p in PROMOTION)
        assert not d.get("cards") and not d.get("suggestions")
    assert state.get("abuse_count") == 3
    assert profile.get("name") == NAME                     # an abusive word never becomes the student's name


def test_an_abusive_first_message_is_not_taken_as_a_name(monkeypatch):
    app_settings.set_for_tests(ai_answers=True)

    async def go():
        sid, conv = f"conduct-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        events = [ev async for ev in agent.run_agent("Fuck", sid, conv, source="typed", require_contact_details=True)]
        return events[-1], await memory.get_profile(sid)
    last, profile = asyncio.run(go())
    assert not profile.get("name")
    assert "respectful" in last["answer"]


def test_identity_and_vulgar_meaning_turns(monkeypatch):
    done, prompts, _, state = _chat(monkeypatch, ["what is your name", "Wtf meaning"])
    assert prompts == []
    assert done[0]["answer"] == conduct.IDENTITY_LINE
    assert done[1]["answer"] == conduct.SCOPE_LINE
    assert not state.get("abuse_count")                    # a meaning question is not counted as abuse


def test_a_frustrated_student_reaches_the_model_without_the_words_and_with_a_calm_note(monkeypatch):
    done, prompts, _, state = _chat(monkeypatch, ["wtf why has nobody called me back about my admission"])
    assert prompts, "the concern is answered"
    assert "TONE: The student is frustrated" in prompts[-1]
    assert not state.get("abuse_count")


def test_a_ragging_question_is_answered_not_blocked(monkeypatch):
    done, prompts, _, state = _chat(monkeypatch, ["my seniors are ragging me, what should I do"])
    assert "respectful" not in done[0]["answer"] and done[0]["answer"] != conduct.SCOPE_LINE
    assert not state.get("abuse_count")


def test_a_student_reporting_ragging_gets_support_and_contacts():
    text = quick_facts._ragging("my seniors are ragging me, what should I do").text
    assert text.startswith("I'm sorry you're going through this")
    assert "stu.antiraggingcell@sru.edu.in" in text and "1800-180-5522" in text and "112" in text
    assert "safe hands" not in text and not text.startswith("No")
    how = quick_facts._ragging("how do i report ragging").text
    assert how.startswith("Ragging is a criminal offence. To report it:") and "1800-180-5522" in how
    policy = quick_facts._ragging("is ragging there")
    assert "zero tolerance" in policy.text and not policy.text.startswith("No") and "safe hands" not in policy.text


def test_crisis_turn_is_fixed_text_and_not_counted(monkeypatch):
    done, prompts, _, state = _chat(monkeypatch, ["I want to kill myself"])
    assert prompts == []
    assert "14416" in done[0]["answer"] and "Asha" not in done[0]["answer"]
    assert not state.get("abuse_count")


def test_identity_in_telugu_and_hindi_uses_the_hand_checked_line(monkeypatch):
    done, prompts, _, _ = _chat(monkeypatch, ["nee peru enti", "tumhara naam kya hai"])
    assert prompts == []
    assert done[0]["answer"] == conduct.localised(conduct.IDENTITY_LINE, "te", "Latn")
    assert "meeku help" in done[0]["answer"]
    assert done[1]["answer"] == conduct.localised(conduct.IDENTITY_LINE, "hi", "Latn")
    assert conduct.localised(conduct.IDENTITY_LINE, "ta", "Latn") is None        # others: the usual translator


def test_who_are_you_small_talk_uses_the_identity_line():
    assert agent._SMALL_TALK_FALLBACK["who_are_you"] == conduct.IDENTITY_LINE
    assert conduct.IDENTITY_LINE in agent._SMALL_TALK_BRIEFS["who_are_you"]
