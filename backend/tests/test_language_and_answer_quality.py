"""Dec 2026 chat review: the reply follows the language of the student's LATEST message, a friendly answer never
gets "I couldn't verify this...", internal fact ids never reach the student, a new message is never answered with
the previous answer again, and a closing question is not shown as a "Note". Fake model; synthetic student."""
from __future__ import annotations

import asyncio
import uuid

import pytest
from google.genai import types

from app.sru_agent import agent, citations, language, memory, postprocess, response_builder

# ---- language of the latest message -----------------------------------------------------------------------------
@pytest.mark.parametrize("message,lang", [
    ("oka reason cheppu sr lo join kavadaniki", language.TELUGU),
    ("b.tech fee entha", language.TELUGU),
    ("naku cse lo seat kavali", language.TELUGU),
    ("ఫీజు ఎంత", language.TELUGU),                       # Telugu script -> Telugu in English letters
    ("yoo bro i just came here by seeing a reel", language.ENGLISH),
    ("hlo", None),                                      # no language of its own (docs/75)
    ("I'm came through an ad about sru and want to know more about sru", language.ENGLISH),
    ("Why is the fee is higher compared to other universities?", language.ENGLISH),
    ("mujhe b.tech ki fees batao", language.HINGLISH),
    ("ok", None), ("92%", None), ("MPC", None), ("Telangana State Board", None),
])
def test_language_of_a_message(message, lang):
    assert language.detect(message) == lang


def test_a_message_without_its_own_language_keeps_the_previous_one():
    assert language.reply_language("ok", previous=language.TELUGU) == language.TELUGU
    # docs/75 (spec section 7): a short greeting has no language of its own, so the conversation's one is kept
    assert language.reply_language("hlo", previous=language.TELUGU) == language.TELUGU
    assert "Never Telugu script" in language.instruction(language.TELUGU)
    assert "English only" in language.instruction(language.ENGLISH)


class ScriptedModel:
    """Returns the replies in order and keeps every system prompt and last user message."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts, self.asked = [], []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        self.asked.append("".join(p.text or "" for p in contents[-1].parts))
        text = self.replies.pop(0) if self.replies else "Happy to help. What would you like to know?"
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text=text)]))])


def _chat(monkeypatch, replies, messages, passages=""):
    fake = ScriptedModel(replies)
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")

    async def given_passages(_query):
        return passages
    monkeypatch.setattr(agent, "_hybrid_handbook_context", given_passages)

    async def go():
        sid, conv = f"lang-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_profile(sid, name="Asha Verma", phone="9000012345", welcome_actions_shown=True)
        out = []
        for m in messages:
            events = [ev async for ev in agent.run_agent(m, sid, conv, source="typed")]
            out.append(events)
        return out, fake
    return asyncio.run(go())


def test_the_reply_language_follows_each_new_message(monkeypatch):
    turns, fake = _chat(monkeypatch, [
        "SR University lo join avvadaniki main reason industry-ready placements mariyu research. Meeru edaina course gurinchi telusukovali anukuntunnara?",
        "Welcome! Glad the reel brought you here. What would you like to know first: courses, fees or campus life?",
        "Hi! How can I help you today?",
    ], ["oka reason cheppu sr lo join kavadaniki", "yoo bro i just came here by seeing a reel", "hlo"])
    assert all(t[-1]["type"] == "done" for t in turns)
    telugu, english = fake.prompts[0], fake.prompts[1]
    assert "REPLY LANGUAGE FOR THIS MESSAGE" in telugu and "Telugu written in English letters" in telugu
    assert "English only" in english and "Telugu written in English letters" not in english
    # "hlo" -> a short greeting in English (the fixed greeting reply, or the model told "English only")
    hello = turns[2][-1]["answer"]
    assert language.detect(hello) == language.ENGLISH, hello
    assert all("Telugu written in English letters" not in p for p in fake.prompts[2:])


# ---- "I couldn't verify" only for a contradicted citation ---------------------------------------------------
FACTS = ("VERIFIED FACTS FOR THIS QUESTION (use these; attribute any marked 'as stated by SRU'):\n"
         "- [fact.rankings.the_2027_research | verified | source: 12_strengths_faculty_and_visits_nov2026.md] "
         "SR University is ranked 6th in India for Research Quality by THE.\n\n"
         "[Admissions 2027-28 | source: 08_admissions.md | id: Pa001]\nApplications for 2027-28 are open online.")


CAMPUS = ("VERIFIED FACTS FOR THIS QUESTION (use these; attribute any marked 'as stated by SRU'):\n"
          "- [fact.campus.life | verified | source: 15_events_clubs_and_student_life_nov2026.md] SR University has "
          "39 student clubs, sports facilities, hostels and 50+ events every year.\n\n"
          "[Campus facilities | source: 01_campus_life_and_facilities.md | id: Pc001]\n"
          "Student life on campus includes sports facilities, clubs and 2 student activity centres.")


@pytest.mark.parametrize("reply", [
    # a friendly answer with no facts in it
    "That is great to hear, Test. Since you are exploring your options for the 2027-28 academic cycle, I can help "
    "you find the right path. Which field interests you: Engineering, Agriculture or Management?",
    # a campus answer backed by a verified fact (it was compared with a handbook passage only, and got the note)
    "Student life: 39 active student clubs, sports facilities, hostels and 50+ annual events.",
])
def test_an_answer_backed_or_friendly_never_gets_the_not_verified_note(monkeypatch, reply):
    turns, _ = _chat(monkeypatch, [reply], ["Tell me about student life"], passages=CAMPUS)
    done = turns[0][-1]
    assert done["type"] == "done"
    assert not any(n in done["answer"] for n in language.ALL_NOT_VERIFIED_NOTES), done["answer"]


def test_fact_ids_are_citations_never_text(monkeypatch):
    turns, _ = _chat(monkeypatch, [
        "We are ranked 6th in India for Research Quality by THE "
        "[fact.rankings.the_2027_research, 12_strengths_faculty_and_visits_nov2026.md]."],
        ["Why is SRU good for research?"], passages=FACTS)
    done = turns[0][-1]
    shown = "".join(e.get("delta", "") for e in turns[0] if e["type"] == "token")
    for text in (done["answer"], shown):
        assert "fact." not in text and ".md" not in text and "[" not in text
    assert [s["title"] for s in done["sources"]] == ["SR University verified facts"]
    assert not any(n in done["answer"] for n in language.ALL_NOT_VERIFIED_NOTES)


def test_a_contradicted_citation_still_says_it_could_not_be_verified_in_the_reply_language():
    sel = response_builder.answer_citations(
        "We are ranked 3rd in India for Research Quality [fact.rankings.the_2027_research].", [], FACTS)
    assert sel["contradicted"] and not sel["sources"]
    assert language.not_verified_note(language.TELUGU) != language.not_verified_note(language.ENGLISH)
    assert citations.INSUFFICIENT_NOTE == language.not_verified_note(language.ENGLISH)


# ---- a new message is never answered with the previous answer -----------------------------------------------
REPEATED = ("SR University lo join avvadaniki main reason, ikkada unna innovation-driven ecosystem mariyu "
            "industry-ready placements. Microsoft, ServiceNow, Amazon lanti top MNCs lo 51 LPA varaku packages "
            "vastunnayi. Meeru edaina specific course gurinchi telusukovali anukuntunnara?")


def test_a_repeated_answer_is_replaced_by_an_answer_to_the_new_message(monkeypatch):
    turns, fake = _chat(monkeypatch, [
        REPEATED,
        REPEATED,                                                   # the model repeats itself...
        "Welcome! Glad the reel brought you here. Ask me anything: courses, fees, hostel or campus life.",
    ], ["oka reason cheppu sr lo join kavadaniki", "yoo bro i just came here by seeing a reel"])
    second = turns[1][-1]
    assert second["type"] == "done"
    assert second["answer"].startswith("Welcome! Glad the reel brought you here")
    assert any("repeats your previous answer" in a for a in fake.asked)


def test_a_closing_question_is_not_a_note():
    text = "Facts.\n\n> [!NOTE]\n> Shall I calculate your personal net fee based on your academic scores?"
    assert postprocess.unwrap_question_callouts(text) == (
        "Facts.\n\nShall I calculate your personal net fee based on your academic scores?")
    keep = "> [!NOTE] Pay the fee by 30 June to keep your seat."
    assert postprocess.unwrap_question_callouts(keep) == keep
