"""The owner's six "Why choose SR University?" drafts (Dec 2026).

The owner asked that a "why choose SRU" question is answered with one of these drafts, word for word, and that a
student who asks again gets the next draft, so the same text is not repeated until all six have been shown.
This applies to that question only; every other question, including "about SRU" and "is SRU good?", keeps the
answer built from the verified facts. The drafts live in knowledge_base/why_sru_drafts.json (source metadata
included) so a wording or figure can be changed without touching code.
"""
from __future__ import annotations

import json
import re
import zlib
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("knowledge_base") / "why_sru_drafts.json"
SOURCE = {"document_id": DATA.name, "title": "Why choose SR University (owner drafts, Dec 2026)"}
PROFILE_KEY = "why_sru_draft"   # number (1-6) of the last draft this student was shown
CHIPS = ("B.Tech CSE fees", "Calculate my scholarship", "Placement record", "Plan a campus visit")

_SRU = r"(?:the\s+)?(?:sr|s\s+r)\s*(?:u|univ|university)(?:\s+(?:university|college))?"
_ASKER = r"(?:i|we|one|you|someone|students?|my\s+(?:son|daughter|child|kid|ward|brother|sister))"
_CHOOSE = (r"(?:choose|chose|pick|select|join|prefer|consider|go\s+(?:for|with)|opt\s+for|study\s+(?:at|in)|"
           r"take\s+(?:an\s+)?admission\s+(?:at|in))")
_FILLER = r"(?:(?:ok(?:ay)?|so|and|but|hi|hey|hello|please|pls|plz|bro|sir|madam|tell\s+me|can\s+you\s+tell\s+me|"\
          r"could\s+you\s+tell\s+me|explain|kindly)\s+)*"
_END = r"(?:\s+(?:only|then|please|pls|plz|bro|sir|madam|exactly|really))*"
_FOR = r"(?:\s+(?:for\s+(?:me|us|my\s+(?:son|daughter|child|kid|ward|brother|sister))|over\s+(?:the\s+)?other(?:s|\s+(?:colleges|universities|institutions))))?"
_QUESTION = re.compile(
    rf"^{_FILLER}(?:"
    rf"why\s+(?:(?:should|would|must|shall|do|can)\s+{_ASKER}\s+)?(?:to\s+)?{_CHOOSE}\s+(?:only\s+)?{_SRU}"
    rf"|why\s+(?:only\s+)?{_SRU}"
    rf"|(?:what\s+are\s+(?:the\s+)?|give\s+me\s+(?:some\s+|the\s+)?|any\s+)?reasons?\s+(?:to|why\s+{_ASKER}\s+should|"
    rf"why\s+should\s+{_ASKER})\s+{_CHOOSE}\s+{_SRU}"
    rf"|{_SRU}\s+(?:ni|ne|nu)?\s*enduku\s+(?:choose|join|select)\s+(?:cheyy?ali|cheskovali|avvali)"
    rf"|{_SRU}\s+(?:hi|ko)?\s*kyu+n?\s+(?:choose|join|select)\s+(?:kar(?:e|en|ein|na|u|oon)|kiya\s+jaye)"
    rf"){_FOR}{_END}$",
    re.IGNORECASE,
)


@lru_cache(maxsize=1)
def drafts() -> tuple[dict, ...]:
    return tuple(json.loads(DATA.read_text(encoding="utf-8"))["drafts"])


def asks(message: str) -> bool:
    """True when the message is a "why choose SRU" question and nothing more ("why SRU for CSE fees?" is not)."""
    text = re.sub(r"[?!.,;:'\"’“”]+", " ", (message or "").casefold())
    text = re.sub(r"\s+", " ", text).strip()
    return len(text) <= 120 and bool(_QUESTION.match(text))


def render(draft: dict) -> str:
    points = "\n".join(f"- {point}" for point in draft["points"])
    return f"### {draft['title']}\n\n{draft['intro']}\n\n{points}"


def next_number(session_id: str, last: object) -> int:
    """The draft to show next (1-6): the one after the last shown, so all six appear before any repeats.
    A first ask starts at a draft chosen from the session id, so students do not all see the same one first."""
    count = len(drafts())
    try:
        last_number = int(last)
    except (TypeError, ValueError):
        last_number = 0
    if 1 <= last_number <= count:
        return last_number % count + 1
    return zlib.crc32((session_id or "").encode("utf-8")) % count + 1


def answer(session_id: str, profile: dict | None) -> tuple[int, str]:
    number = next_number(session_id, (profile or {}).get(PROFILE_KEY))
    draft = next(d for d in drafts() if int(d["id"]) == number)
    return number, render(draft)
