"""The short fixed sentences of the chat, in the student's own language (docs/116).

"By the way, what should I call you?", "You're welcome", "Thanks for correcting that." These few lines carry no facts
about the university. They are kept as reviewed text in knowledge_base/*.json, because a machine translation of
a five-word sentence is slow and often sounds wrong. The keys are: en, te-Latn (Telugu in English letters), te,
hi-Latn, hi. For any other language the English line is returned with native=False, and the caller's normal
translation step handles it.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from pathlib import Path

_FOLDER = Path(__file__).parent / "knowledge_base"
PHRASES = "interaction_phrases"


@lru_cache(maxsize=None)
def _phrases(book: str) -> dict:
    return json.loads((_FOLDER / f"{book}.json").read_text(encoding="utf-8"))


def book(name: str) -> dict:
    """The whole phrase book, for the small word lists next to the lines (days, dishes)."""
    return _phrases(name)


def language(book: str = PHRASES) -> tuple[str, bool]:
    """(the phrase set for this turn, whether it is the student's own language). English when there is no set."""
    from . import language_turn
    turn = language_turn.current()
    if turn is None or turn.is_english:
        return "en", True
    key = f"{turn.language}-Latn" if turn.script == "Latn" else turn.language
    return (key, True) if key in _phrases(book)["languages"] else ("en", False)


def line(key: str, *, seed: str = "", english: bool = False, book: str = PHRASES, **values) -> tuple[str, bool]:
    """(the sentence, whether it is already in the student's language). seed picks one of several equal wordings;
    english=True is for a sentence that is joined to an English text the caller will translate as a whole."""
    lang, native = ("en", language(book)[0] == "en" and language(book)[1]) if english else language(book)
    entry = _phrases(book)["lines"][key]
    text = entry.get(lang) or entry["en"]
    native = native and lang in entry
    if isinstance(text, list):
        text = text[hashlib.sha256(seed.encode()).digest()[0] % len(text)]
    text = text.format(**values) if values else text
    return text[:1].upper() + text[1:], native


def options(key: str, book: str = PHRASES) -> list[str]:
    """Every equal English wording of a line that has several."""
    text = _phrases(book)["lines"][key]["en"]
    return list(text) if isinstance(text, list) else [text]


def about(topic: str) -> str | None:
    """What a conversation is about ("hostel life"), as it stands inside a sentence of this turn's language."""
    names = _phrases(PHRASES)["topics"].get(topic)
    return (names.get(language()[0]) or names["en"]) if names else None


def from_book(text: str, book: str = PHRASES) -> bool:
    """Whether a reply is one of this book's own lines, in any language: words about the chat ("I’m busy", "enter your
    number", "no problem"), never an answer to a question about the university."""
    start = (text or "").strip()
    return bool(start) and any(shape.match(start) for shape in _shapes(book))


def without_introductions(history: list) -> list:
    """The messages without the turn that only gave a name ("Name saved", "Rahul": "Nice to meet you, Rahul."). The
    question before it is still the student's last question."""
    greetings = [w for key in ("met", "met_quietly") for entry in book(PHRASES)["lines"][key].values()
                 for w in ([entry] if isinstance(entry, str) else entry)]
    greeted = re.compile("|".join(".{1,80}?".join(re.escape(p) for p in re.split(r"\{\w+\}", w)) for w in greetings))
    kept: list = []
    for item in history or []:
        said = (kept[-1].get("text") or "") if kept and kept[-1].get("role") == "user" else ""
        if (item.get("role") in ("model", "assistant") and said and len(said.split()) <= 5 and "?" not in said
                and greeted.match((item.get("text") or "").strip())):
            kept.pop()
            continue
        kept.append(item)
    return kept


def ends_with(text: str, *keys: str) -> bool:
    """Whether a reply closes with one of these lines of ours, in any language."""
    last = (text or "").strip().rsplit("\n", 1)[-1].strip()
    lines = [w for key in keys for entry in book(PHRASES)["lines"][key].values() for w in ([entry] if isinstance(entry, str) else entry)]
    return any(re.fullmatch(".{1,200}?".join(re.escape(p) for p in re.split(r"\{\w+\}", w)), last, re.S) for w in lines)


@lru_cache(maxsize=4)
def _shapes(book: str) -> tuple:
    texts = [w for line in _phrases(book)["lines"].values() for entry in line.values()
             for w in ([entry] if isinstance(entry, str) else entry)]
    return tuple(re.compile(".{1,200}?".join(re.escape(part) for part in re.split(r"\{\w+\}", w)), re.S) for w in texts)


def label(button: str) -> str | None:
    """A button's reviewed label in the student's language, or None when it has none (then it is translated)."""
    lang, native = language()
    return _phrases(PHRASES)["buttons"].get(button, {}).get(lang) if native and lang != "en" else None
