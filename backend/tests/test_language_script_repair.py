"""14 Dec 2026: replies in the student's language never carry letters of another script.

Measured with the real lite model: Roman Telugu came back as "Mee mind lo ഏത് B.Tech branch undi?" (Malayalam letters),
so the whole reply fell back to English; a Tamil reply had a Malayalam vowel sign. These tests pin the check, the one
retry with the reason, the repair of a model-written reply and the corrected text saved in the history.
"""
from __future__ import annotations

import json
import uuid

import pytest

from app.sru_agent import agent, memory
from app.sru_agent.lingo import instruct, localize, quality
from app.sru_agent.lingo.detect import Detection
from app.sru_agent.lingo.resolve import Resolution

MALAYALAM_IN_ROMAN_TELUGU = "Mee mind lo ഏത് B.Tech branch undi?"
MALAYALAM_SIGN_IN_TAMIL = "இந்த கட்டணம் உங்களுக்கு பொരுந்தும்."      # the "ര" is Malayalam


def _res(language: str, script: str) -> Resolution:
    return Resolution(language=language, script=script, source="preferred", detection=Detection(None, None, 0.0))


# ---- 1. the check -------------------------------------------------------------------------------------------------
def test_foreign_scripts_finds_letters_of_another_script():
    assert quality.foreign_scripts(MALAYALAM_IN_ROMAN_TELUGU, "Latn") == {"Mlym"}
    assert quality.foreign_scripts(MALAYALAM_SIGN_IN_TAMIL, "Taml") == {"Mlym"}
    assert quality.foreign_scripts("మీకు B.Tech CSE లో సీటు ఉంది.", "Telu") == set()     # English terms are fine
    assert quality.foreign_scripts("Meeku B.Tech CSE lo seat undi.", "Latn") == set()
    assert quality.foreign_scripts("Meeku ఏ branch kavali?", "Latn") == {"Telu"}       # native letters in Roman
    assert quality.foreign_scripts(MALAYALAM_IN_ROMAN_TELUGU, None) == set()


def test_why_invalid_names_the_reason_told_to_the_model():
    assert "Indian-script" in localize.why_invalid("Which branch do you like?", MALAYALAM_IN_ROMAN_TELUGU, "Latn")
    assert "Malayalam" in localize.why_invalid("This fee applies to you.", MALAYALAM_SIGN_IN_TAMIL, "Taml")
    assert "number" in localize.why_invalid("Fee ₹1,20,000", "Fee ₹1,25,000 untundi", "Latn")
    assert localize.why_invalid("Fee ₹1,20,000", "Fee ₹1,20,000 untundi", "Latn") is None
    assert quality.report(MALAYALAM_IN_ROMAN_TELUGU, "te", "Latn")["foreign_scripts"] == ["Mlym"]


# ---- 2. one retry with the reason ---------------------------------------------------------------------------------
async def test_a_rejected_item_is_retried_once_with_the_reason():
    localize.clear_cache()
    prompts: list[str] = []
    replies = [[MALAYALAM_IN_ROMAN_TELUGU], ["Mee mind lo ye B.Tech branch undi?"]]

    async def fake(prompt: str) -> str:
        prompts.append(prompt)
        return json.dumps(replies[len(prompts) - 1], ensure_ascii=False)

    out = await localize.localize(["Which B.Tech branch do you have in mind?"], "te", "Latn", fake)
    assert out == ["Mee mind lo ye B.Tech branch undi?"]
    assert len(prompts) == 2
    assert "previous attempt was rejected" not in prompts[0]
    assert "previous attempt was rejected" in prompts[1] and "Indian-script letters" in prompts[1]


async def test_no_retry_when_the_time_budget_is_spent(monkeypatch):
    localize.clear_cache()
    monkeypatch.setattr(localize, "RETRY_BUDGET_SECONDS", -1.0)
    prompts: list[str] = []

    async def fake(prompt: str) -> str:
        prompts.append(prompt)
        return json.dumps([MALAYALAM_IN_ROMAN_TELUGU], ensure_ascii=False)

    out = await localize.localize(["Which B.Tech branch do you have in mind?"], "te", "Latn", fake)
    assert out == ["Which B.Tech branch do you have in mind?"] and len(prompts) == 1   # English kept, no wait


async def test_the_prompt_pins_the_script():
    roman = localize.build_prompt(["x"], "te", "Latn")
    assert "ONLY English letters" in roman and "Malayalam" in roman
    native = localize.build_prompt(["x"], "ta", "Taml")
    assert "ONLY Tamil script letters" in native and "Malayalam" in native


# ---- 3. repairing a model-written reply ---------------------------------------------------------------------------
async def test_repair_script_fixes_only_the_stray_words():
    async def fake(prompt: str) -> str:
        assert "wrong script (Malayalam script)" in prompt
        return json.dumps(["Mee mind lo ye B.Tech branch undi?"])

    assert await localize.repair_script(MALAYALAM_IN_ROMAN_TELUGU, "te", "Latn", fake) == \
        "Mee mind lo ye B.Tech branch undi?"


@pytest.mark.parametrize("answer", [
    MALAYALAM_IN_ROMAN_TELUGU,                       # still the stray letters
    "Mee mind lo ye B.Tech branch undi? Fee ₹2,00,000.",   # a number added
    "",                                              # empty
])
async def test_an_unsafe_repair_keeps_the_original(answer):
    async def fake(prompt: str) -> str:
        return json.dumps([answer], ensure_ascii=False)

    assert await localize.repair_script(MALAYALAM_IN_ROMAN_TELUGU, "te", "Latn", fake) is None


async def test_nothing_to_repair_makes_no_call():
    async def fake(prompt: str) -> str:          # pragma: no cover - must not be called
        raise AssertionError("called")

    assert await localize.repair_script("Meeku B.Tech CSE lo seat undi.", "te", "Latn", fake) is None
    assert await localize.repair_script(MALAYALAM_IN_ROMAN_TELUGU, "en", "Latn", fake) is None
    assert await localize.repair_script(MALAYALAM_IN_ROMAN_TELUGU, "te", "Latn", None) is None


# ---- 4. the corrected reply is what the student sees and what is saved ---------------------------------------------
async def test_replace_last_reply_only_when_it_is_the_same_text():
    sid, conv = f"rep-{uuid.uuid4().hex[:10]}", f"c-{uuid.uuid4().hex[:8]}"
    await memory.append_history(sid, "which branch", MALAYALAM_IN_ROMAN_TELUGU, conv)
    assert await memory.replace_last_reply(sid, "some other text", "x", conv) is False
    assert await memory.replace_last_reply(sid, MALAYALAM_IN_ROMAN_TELUGU, "Mee mind lo ye branch undi?", conv)
    history = await memory.get_history(sid, conv)
    replies = [h["text"] for h in history if h.get("role") in ("model", "assistant")]
    assert replies[-1] == "Mee mind lo ye branch undi?"


async def test_done_event_answer_is_repaired_and_saved():
    sid, conv = f"rep-{uuid.uuid4().hex[:10]}", f"c-{uuid.uuid4().hex[:8]}"
    await memory.append_history(sid, "which branch", MALAYALAM_IN_ROMAN_TELUGU, conv)

    async def fake(prompt: str) -> str:
        return json.dumps(["Mee mind lo ye B.Tech branch undi?"])

    ev = await agent._script_repaired({"type": "done", "answer": MALAYALAM_IN_ROMAN_TELUGU}, _res("te", "Latn"),
                                      fake, sid, conv)
    assert ev["answer"] == "Mee mind lo ye B.Tech branch undi?"
    history = await memory.get_history(sid, conv)
    assert [h["text"] for h in history if h.get("role") in ("model", "assistant")][-1] == ev["answer"]
    # English turns and turns without a translator are left alone
    same = {"type": "done", "answer": MALAYALAM_IN_ROMAN_TELUGU}
    assert (await agent._script_repaired(dict(same), _res("en", "Latn"), fake, sid, conv))["answer"] == same["answer"]
    assert (await agent._script_repaired(dict(same), _res("te", "Latn"), None, sid, conv))["answer"] == same["answer"]


# ---- 5. the reply-language instruction ----------------------------------------------------------------------------
def test_instruction_pins_script_and_spellings():
    roman = instruct.instruction(_res("te", "Latn"))
    assert "ONLY English letters" in roman and "unnayi" in roman and "enni" in roman
    native = instruct.instruction(_res("ta", "Taml"))
    assert "ONLY Tamil script letters" in native and "Spell every word correctly" in native


# ---- 6. the retry names the words to fix; the Roman prompt carries the usual spellings ----------------------------
def test_retry_reason_names_the_wrong_script_words():
    why = localize.why_invalid("Which B.Tech branch do you have in mind?", "Meeku ఏ B.Tech branch mind లో ఉంది?", "Latn")
    assert why.endswith("write these words in English letters: ఏ, లో, ఉంది")
    why = localize.why_invalid("This fee applies to you.", MALAYALAM_SIGN_IN_TAMIL, "Taml")
    assert "write these words in Tamil script: பொരுந்தும்" in why
    # names and terms the original had are never listed
    assert localize._stray_words("SRU ఏ", "SRU ఏ", "Latn") == []


def test_roman_prompt_carries_the_usual_spellings_and_native_prompt_does_not():
    roman = localize.build_prompt(["x"], "te", "Latn")
    assert "Use the usual spellings:" in roman and "ye (which)" in roman
    assert "Use the usual spellings:" not in localize.build_prompt(["x"], "te", "Telu")
    assert instruct.ROMAN_SPELLINGS is localize.ROMAN_SPELLINGS
