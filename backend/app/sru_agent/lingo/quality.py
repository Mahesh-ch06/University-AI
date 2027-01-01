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


# Letters no Indian language of the chat uses (1 Jan 2027: "シート availability" for "seat availability" in Roman Telugu).
# detect.script_counts() knows only the chat's own scripts, so these passed as no letters at all.
_OTHER_LETTERS = (("Cyrillic", 0x0400, 0x052F), ("Hebrew", 0x0590, 0x05FF), ("Sinhala", 0x0D80, 0x0DFF), ("Thai", 0x0E00, 0x0E7F),
                  ("Lao", 0x0E80, 0x0EFF), ("Tibetan", 0x0F00, 0x0FFF), ("Burmese", 0x1000, 0x109F), ("Georgian", 0x10A0, 0x10FF),
                  ("Korean", 0x1100, 0x11FF), ("Khmer", 0x1780, 0x17FF), ("Japanese", 0x3040, 0x30FF), ("Korean", 0x3130, 0x318F),
                  ("Chinese or Japanese", 0x3400, 0x9FFF), ("Korean", 0xAC00, 0xD7AF), ("Chinese or Japanese", 0xF900, 0xFAFF),
                  ("Japanese", 0xFF66, 0xFF9F))


def _other_letters(text: str) -> set[str]:
    return {name for ch in text if ch > "\u03ff" and ch.isalpha() for name, lo, hi in _OTHER_LETTERS if lo <= ord(ch) <= hi}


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
    body = _strip_quoted(text)
    return {code for code in script_counts(body) if code not in allowed} | _other_letters(body)


_WORD_SPLIT = re.compile(r"[\s\-\u2010-\u2015'\u2019/.,!?;:()\[\]{}\"*]+")


def broken_words(text: str, script: str | None) -> list[str]:
    """Words where one English letter is stuck to letters of the reply's own script, at most five (14 Dec 2026: the
    lite model wrote "అత్య aధిగా" for అత్యధిక). Longer English parts with a suffix ("CSEలో") are normal and allowed."""
    if not script or script == ROMAN:
        return []
    found: list[str] = []
    for word in _WORD_SPLIT.split(_strip_quoted(text or "")):
        kinds: list[list] = []                       # runs of [script code, length]; other marks are skipped
        for ch in word:
            counts = script_counts(ch)
            if not counts:
                continue
            code = next(iter(counts))
            if kinds and kinds[-1][0] == code:
                kinds[-1][1] += 1
            else:
                kinds.append([code, 1])
        for i, (code, length) in enumerate(kinds):
            if code == ROMAN and length == 1 and any(0 <= j < len(kinds) and kinds[j][0] == script
                                                     for j in (i - 1, i + 1)):
                if word not in found:
                    found.append(word)
                break
    return found[:5]


def language_matches(text: str, language: str, script: str) -> bool | None:
    """True / False, or None when the reply is too short or too generic to tell."""
    body = _strip_quoted(text)
    if len(body.split()) < 6:
        return None
    det = detect(body)
    # Hindi and Marathi share a script. Roman replies share one with English.
    # A confident language mismatch cannot be excused by matching letters.
    if det.language and det.confident and det.language != language:
        return False
    if script == ROMAN:
        if native_share(body) > 0.15:
            return False
        return True if det.language else None
    lang = registry.get(language)
    return bool(lang and det.script in lang.scripts and det.script == script)


_NUMBERS = re.compile(r"(?:₹\s?)?\d[\d,]*(?:\.\d+)?\s?%?|https?://\S+|\b[\w.+-]+@[\w-]+\.[\w.]+\b")


_PROGRAMME_CODES = re.compile(r"\b(?:CSE|ECE|EEE|IEP|MPC|BiPC|BBA|BCA|MBA|MCA|CBSE|EAPCET|JEE|AC)\b")


def protected_values(text: str) -> tuple[list[str], list[str]]:
    """Exact digits and academic abbreviations, in order and with multiplicity.

    Comparing sets alone lets swapped fees, repeated amounts and the loss of a
    rupee sign pass. Allow spacing and Indic digits without relaxing units.
    """
    text = western_digits(text or "")
    values = [re.sub(r"\s", "", m.group().rstrip("., ")) for m in _NUMBERS.finditer(text)]
    return values, _PROGRAMME_CODES.findall(text)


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
