"""Language-aware checks on a finished reply (spec section 15). No model call.

* script_report(): is the reply in the script it should be (Roman for Roman Telugu, Telugu script for native)?
* language_matches(): does the reply read as the language it should be (a Roman Telugu reply that came back as
  plain English is caught)?
* western_digits(): native digits (౧౨౩, १२३, ...) become 0-9, so a fee, a percentage or a phone number is never
  shown in a form that the fee card and the student's documents do not use. Only digits change, never words.
* facts_preserved(): every amount, percentage, phone number and link in the verified facts that the reply uses
  appears exactly; the reply may not contain an amount the facts do not have (answer_check also guards this).

The results go to the turn's telemetry (language_quality) and to the multilingual evaluation.
"""
from __future__ import annotations

import re

from . import registry
from .detect import detect, native_share, script_counts
from .registry import ENGLISH, ROMAN

_DIGIT_BLOCKS = (0x0966, 0x09E6, 0x0A66, 0x0AE6, 0x0B66, 0x0BE6, 0x0C66, 0x0CE6, 0x0D66, 0x06F0, 0x0660, 0x1C50,
                 0xABF0)
_DIGIT_MAP = {base + i: str(i) for base in _DIGIT_BLOCKS for i in range(10)}


def western_digits(text: str) -> str:
    return (text or "").translate(_DIGIT_MAP)


def script_report(text: str, script: str) -> dict:
    """{'ok': bool, 'native_share': float, 'expected': script}."""
    share = native_share(_strip_quoted(text))
    counts = script_counts(text)
    if script == ROMAN:
        ok = share <= 0.15
    else:
        own = counts.get(script, 0)
        letters = sum(counts.values()) or 1
        ok = own / letters >= 0.35          # names, URLs and B.Tech / CSE stay in English letters
    return {"ok": ok, "native_share": round(share, 3), "expected": script}


def foreign_scripts(text: str, script: str | None) -> set[str]:
    """Scripts in the text that do not belong in a reply written in `script` (14 Dec 2026).

    A Telugu or Tamil reply is its own script plus English letters (names, B.Tech, CSE); a Roman reply is English
    letters only. The lite model sometimes slips a word of another Indian script into a reply ("Mee mind lo ഏത്
    B.Tech branch undi?", Malayalam inside Roman Telugu; "பொருந்தும" with a Malayalam vowel sign inside Tamil):
    those scripts are returned here, so the reply can be repaired instead of shown with the stray word."""
    if not script:
        return set()
    allowed = {ROMAN} if script == ROMAN else {ROMAN, script}
    return {code for code in script_counts(_strip_quoted(text)) if code not in allowed}


def language_matches(text: str, language: str, script: str) -> bool | None:
    """True / False, or None when the reply is too short or too generic to tell."""
    body = _strip_quoted(text)
    if len(body.split()) < 6:
        return None
    if script != ROMAN:
        det = detect(body)
        lang = registry.get(language)
        return det.language == language or (lang is not None and det.script in lang.scripts)
    det = detect(body)
    if language == ENGLISH:
        return det.language in (ENGLISH, None) or not det.confident
    if det.language is None:
        return None
    return det.language == language or not (det.language == ENGLISH and det.confident)


_NUMBERS = re.compile(r"(?:₹\s?)?\d[\d,]*(?:\.\d+)?\s?%?|https?://\S+|\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def numbers_in(text: str) -> set[str]:
    return {re.sub(r"[\s,₹]", "", m.group(0)).rstrip(".") for m in _NUMBERS.finditer(western_digits(text or ""))}


def facts_preserved(reply: str, facts: str) -> list[str]:
    """Amounts / percentages / links in the reply that are not in the facts (empty list = fine)."""
    allowed = numbers_in(facts)
    out = []
    for n in numbers_in(reply):
        bare = n.rstrip("%")
        if n in allowed or bare in allowed or len(bare) <= 2:
            continue
        out.append(n)
    return out


def _strip_quoted(text: str) -> str:
    text = re.sub(r"https?://\S+", " ", text or "")
    text = re.sub(r"`[^`]*`", " ", text)
    return text


def report(text: str, language: str, script: str) -> dict:
    rep = script_report(text, script)
    rep["language_ok"] = language_matches(text, language, script)
    rep["foreign_scripts"] = sorted(foreign_scripts(text, script)) if language != ENGLISH else []
    return rep
