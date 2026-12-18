"""14 Dec 2026 live check: with Telugu chosen, "how many courses are available?" came back in English.

The model wrote the reply in English although the turn's language was Telugu (lingo.resolve gave te / Telu). A reply
that is clearly not in the turn's language is now translated once with the same checks as every localised text
(numbers, amounts, names and Markdown kept), and the saved history is corrected to match. These tests pin when the
check runs, what it keeps and what it never touches.
"""
from __future__ import annotations

import inspect
import json
import uuid

import pytest

from app.sru_agent import agent, memory
from app.sru_agent.lingo import localize
from app.sru_agent.lingo.detect import Detection
from app.sru_agent.lingo.resolve import Resolution

ENGLISH_COUNT = "SR University offers a total of **26** undergraduate and postgraduate programmes across various disciplines."
TELUGU_COUNT = "SR University లో మొత్తం **26** అండర్‌గ్రాడ్యుయేట్ మరియు పోస్ట్‌గ్రాడ్యుయేట్ ప్రోగ్రామ్‌లు ఉన్నాయి."
ROMAN_TELUGU_COUNT = "SR University lo mottham **26** undergraduate mariyu postgraduate programmes unnayi."


def _res(language: str, script: str) -> Resolution:
    return Resolution(language=language, script=script, source="preferred", detection=Detection(None, None, 0.0))


@pytest.fixture(autouse=True)
def _no_cache(monkeypatch):
    """Every test asks the (fake) model afresh: nothing from another test or an earlier run."""
    async def miss(key):
        return None

    async def keep(key, value):
        return None

    monkeypatch.setattr(localize, "_cache_get", miss)
    monkeypatch.setattr(localize, "_cache_put", keep)


def _translator(reply: str, calls: list):
    async def fake(prompt: str) -> str:
        calls.append(prompt)
        return json.dumps([reply], ensure_ascii=False)
    return fake


async def _seeded(answer: str):
    sid, conv = f"lang-{uuid.uuid4().hex[:10]}", f"c-{uuid.uuid4().hex[:8]}"
    await memory.append_history(sid, "how many courses are available?", answer, conv)
    return sid, conv


async def _last_reply(sid, conv) -> str:
    history = await memory.get_history(sid, conv)
    return [h["text"] for h in history if h.get("role") in ("model", "assistant")][-1]


async def test_an_english_reply_is_translated_when_telugu_was_chosen():
    sid, conv = await _seeded(ENGLISH_COUNT)
    calls: list = []
    ev = await agent._language_checked({"type": "done", "answer": ENGLISH_COUNT}, _res("te", "Telu"),
                                       _translator(TELUGU_COUNT, calls), sid, conv)
    assert ev["answer"] == TELUGU_COUNT
    assert len(calls) == 1 and ENGLISH_COUNT in calls[0] and "Telugu" in calls[0]
    assert await _last_reply(sid, conv) == TELUGU_COUNT          # the history matches what the student saw


async def test_an_english_reply_is_translated_for_roman_telugu_too():
    sid, conv = await _seeded(ENGLISH_COUNT)
    calls: list = []
    ev = await agent._language_checked({"type": "done", "answer": ENGLISH_COUNT}, _res("te", "Latn"),
                                       _translator(ROMAN_TELUGU_COUNT, calls), sid, conv)
    assert ev["answer"] == ROMAN_TELUGU_COUNT and len(calls) == 1


@pytest.mark.parametrize("answer, language, script", [
    (TELUGU_COUNT, "te", "Telu"),                 # already Telugu
    (ROMAN_TELUGU_COUNT, "te", "Latn"),           # already Roman Telugu, with English academic words
    ("Aapke dimaag mein kaun si B.Tech branch hai? SRU mein 26 programmes hain.", "hi", "Latn"),
    ("Okay, noted.", "te", "Telu"),               # too short to judge
])
async def test_a_reply_in_the_chosen_language_is_left_alone(answer, language, script):
    sid, conv = await _seeded(answer)
    calls: list = []
    ev = await agent._language_checked({"type": "done", "answer": answer}, _res(language, script),
                                       _translator("x", calls), sid, conv)
    assert ev["answer"] == answer and calls == []


async def test_english_turns_and_turns_without_a_model_are_left_alone():
    sid, conv = await _seeded(ENGLISH_COUNT)
    calls: list = []
    done = {"type": "done", "answer": ENGLISH_COUNT}
    assert (await agent._language_checked(dict(done), _res("en", "Latn"), _translator(TELUGU_COUNT, calls),
                                          sid, conv))["answer"] == ENGLISH_COUNT
    assert (await agent._language_checked(dict(done), _res("te", "Telu"), None, sid, conv))["answer"] == ENGLISH_COUNT
    assert (await agent._language_checked(dict(done), None, _translator(TELUGU_COUNT, calls), sid, conv)
            )["answer"] == ENGLISH_COUNT
    assert calls == []


async def test_an_unsafe_translation_keeps_the_english_reply():
    """A translation that changes a number (26 -> 25) is rejected, retried once, and English is kept."""
    sid, conv = await _seeded(ENGLISH_COUNT)
    calls: list = []
    wrong = TELUGU_COUNT.replace("26", "25")
    ev = await agent._language_checked({"type": "done", "answer": ENGLISH_COUNT}, _res("te", "Telu"),
                                       _translator(wrong, calls), sid, conv)
    assert ev["answer"] == ENGLISH_COUNT
    assert len(calls) == 2 and "previous attempt was rejected" in calls[1]
    assert await _last_reply(sid, conv) == ENGLISH_COUNT


async def test_a_failed_model_call_keeps_the_english_reply():
    sid, conv = await _seeded(ENGLISH_COUNT)

    async def broken(prompt: str) -> str:
        raise RuntimeError("quota")

    ev = await agent._language_checked({"type": "done", "answer": ENGLISH_COUNT}, _res("te", "Telu"), broken, sid,
                                       conv)
    assert ev["answer"] == ENGLISH_COUNT


async def test_translate_reply_returns_none_when_nothing_changes():
    calls: list = []
    assert await localize.translate_reply(ENGLISH_COUNT, "te", "Telu", _translator(ENGLISH_COUNT, calls)) is None
    assert await localize.translate_reply("", "te", "Telu", _translator(TELUGU_COUNT, calls)) is None
    assert await localize.translate_reply(ENGLISH_COUNT, "en", "Latn", _translator(TELUGU_COUNT, calls)) is None


def test_every_model_turn_is_checked_before_the_script_repair():
    """run_agent's done path: the language check first, then the stray-letter repair, then the chips, and the
    finished reply is what goes out (through the welcome back, 16 Dec 2026)."""
    src = inspect.getsource(agent.run_agent)
    checked = src.index("_language_checked(ev, turn_lang")
    repaired = src.index("_script_repaired(ev, turn_lang")
    chips = src.index("_localized_done(ev, turn_lang, translate)\n            for out in welcome.feed(ev):")
    assert checked < repaired < chips


# ---- a stray English letter inside a word of the reply's own script (measured: "అత్య aధిగా" for అత్యధిక) ---------
BROKEN_TELUGU = "Microsoft లో Software Engineer గా B. Shiva Krishna **51 LPA** అత్య aధిగా ప్యాకేజీని సాధించారు."
FIXED_TELUGU = "Microsoft లో Software Engineer గా B. Shiva Krishna **51 LPA** అత్యధిక ప్యాకేజీని సాధించారు."


@pytest.mark.parametrize("text, script, expected", [
    (BROKEN_TELUGU, "Telu", ["aధిగా"]),
    ("B.Tech CSEలో seat ఉంది. NAAC A++ grade.", "Telu", []),                         # an English part with a suffix
    ("Software Engineer ஆக **51 LPA** என்ற package-ஐ பெற்றுள்ளார்.", "Taml", []),     # hyphenated
    ("आपका B.Tech CSE में admission हो सकता है।", "Deva", []),
    ("Meeku ye B.Tech branch mind lo undi?", "Latn", []),                            # Roman replies are not judged
])
def test_broken_words(text, script, expected):
    from app.sru_agent.lingo.quality import broken_words
    assert broken_words(text, script) == expected


def test_a_broken_word_rejects_the_localised_text_and_names_it():
    why = localize.why_invalid("The highest package of **51 LPA** went to B. Shiva Krishna at Microsoft.",
                               BROKEN_TELUGU, "Telu")
    assert why and "aధిగా" in why
    assert localize.why_invalid("The highest package of **51 LPA** went to B. Shiva Krishna at Microsoft.",
                                FIXED_TELUGU, "Telu") is None


async def test_repair_fixes_a_broken_word_in_a_model_written_reply():
    calls: list = []
    fixed = await localize.repair_script(BROKEN_TELUGU, "te", "Telu", _translator(FIXED_TELUGU, calls))
    assert fixed == FIXED_TELUGU and len(calls) == 1 and "aధిగా" in calls[0]
    # a "repair" that keeps the broken word is not used
    assert await localize.repair_script(BROKEN_TELUGU, "te", "Telu", _translator(BROKEN_TELUGU, [])) is None
