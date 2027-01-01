"""The six approved "Why Choose SR University?" answers, shown exactly as SRU approved them (docs/115, docs/116).

A standalone "why SRU?" question, or its tile, gets one of the six: its title, its introduction and its ten points, and
nothing else in the text. No translation, name, button or next question. Since 25 Dec 2026 SRU's campus tour video is
shown under it (agent._approved_reply), and that is the only thing under it. The six are drawn like cards from a shuffled bag
that belongs to the student's session: none comes back until all six were shown, and the first card of the next bag is
never the last one of the previous bag. The same send keeps the same card, so a retry never moves the bag on.

The wording lives in knowledge_base/why_sru_drafts.json. knowledge_base/why_sru_approved.json holds the fingerprint of
each approved answer: an answer that is missing, changed or duplicated is refused (NotApproved) and never replaced by
made-up text. When SRU approves new wording, both files change in the same commit (docs/116).

Only that question is covered. "Why SRU for MBA?", "Is SRU good?", a comparison or a question with a second part is
answered from the verified facts like any other question.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).with_name("knowledge_base") / "why_sru_drafts.json"
APPROVED = DATA.with_name("why_sru_approved.json")
SOURCE = {"document_id": DATA.name, "title": "Why choose SR University (owner drafts, Dec 2026)"}
KIND = "why_sru"               # the "protected" value of the final event and of the saved message
PROFILE_KEY = "why_sru_bag"    # {"left": numbers still to show, "last": last shown, "turns": {send: number}}
UNAVAILABLE = "I can’t show that answer right now. Please try again in a little while."
_POINTS = 10
_TURNS_KEPT = 8                # how many sends keep their number, for a retry that arrives late


class NotApproved(ValueError):
    """The stored wording is not the approved wording."""


_SRU = (r"(?:the\s+)?(?:(?:sr|s\s+r)\s*(?:u|univ|university)(?:\s+(?:university|college))?|"
        r"sr(?:i|ee)\s+raj[ea]sh?wara?\s+university)")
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
    rf"|{_SRU}\s+(?:hi|ko|me|mein)?\s*ky[ou]+n?\s+(?:choose|join|select|chun\w*)"
    rf"(?:\s+(?:kar(?:e|en|ein|na|u|oon)(?:\s+chahiye)?|kiya\s+jaye|chahiye))?"
    rf"|{_SRU}(?:\s*(?:ని|నే|ను|లో))?\s*ఎందుకు\s+(?:ఎంచుకోవాలి|ఎంచుకోవాలో\s+చెప్పండి|చేరాలి|ఎన్నుకోవాలి)"
    rf"|(?:ఎస్ఆర్\s*(?:యూనివర్సిటీ|విశ్వవిద్యాలయం)|ఎస్ఆర్యూ)(?:\s*(?:ని|నే|ను|లో))?\s*ఎందుకు\s+(?:ఎంచుకోవాలి|చేరాలి|ఎన్నుకోవాలి)"
    rf"|(?:{_SRU}|एसआर\s*(?:यूनिवर्सिटी|विश्वविद्यालय)|एसआरयू)\s*(?:को|ही|में)?\s*(?:क्यों|क्यूँ|क्यूं)\s+"
    rf"(?:चुनें|चुनना\s+चाहिए|चुनूँ|चुनूं|जॉइन\s+करें|जाएँ|जाएं)"
    rf"){_FOR}{_END}$",
    re.IGNORECASE,
)


def fingerprint(draft: dict) -> str:
    """One hash over everything the student sees, in the order it is shown."""
    shown = [draft.get("title"), draft.get("intro"), *(draft.get("points") or [])]
    return hashlib.sha256(json.dumps(shown, ensure_ascii=False).encode("utf-8")).hexdigest()


def check(drafts: list[dict], approved: dict[str, str]) -> None:
    """Raise NotApproved unless these are exactly the approved answers: none missing, changed, repeated or added."""
    numbers = [str(d.get("id")) for d in drafts]
    if not approved or sorted(numbers) != sorted(approved):
        raise NotApproved("the approved answers are not all there, or one was added")
    seen = set()
    for number, draft in zip(numbers, drafts):
        points = draft.get("points") or []
        if len(points) != _POINTS or not all(isinstance(t, str) and t.strip()
                                             for t in (draft.get("title"), draft.get("intro"), *points)):
            raise NotApproved(f"answer {number} needs a title, an introduction and {_POINTS} points")
        mark = fingerprint(draft)
        if mark in seen or mark != approved[number]:
            raise NotApproved(f"answer {number} is not the approved wording")
        seen.add(mark)


@lru_cache(maxsize=1)
def drafts() -> tuple[dict, ...]:
    """The approved answers. Raises NotApproved when the file is damaged; the caller then shows UNAVAILABLE."""
    try:
        rows = json.loads(DATA.read_text(encoding="utf-8"))["drafts"]
        approved = json.loads(APPROVED.read_text(encoding="utf-8"))["fingerprints"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise NotApproved("the approved answers cannot be read") from error
    check(rows, approved)
    return tuple(rows)


def asks(message: str) -> bool:
    """True when the message is the "why choose SRU" question and nothing more ("why SRU for CSE fees?" is not)."""
    text = re.sub(r"[?!.,;:'\"’“”।]+", " ", (message or "").casefold())
    text = re.sub(r"\s+", " ", text).strip()
    return len(text) <= 120 and bool(_QUESTION.match(text))


def render(draft: dict) -> str:
    points = "\n".join(f"- {point}" for point in draft["points"])
    return f"### {draft['title']}\n\n{draft['intro']}\n\n{points}"


def text_of(number: int) -> str:
    return render(next(d for d in drafts() if int(d["id"]) == int(number)))


def draw(bag: dict | None, send: str | None = None, rng: random.Random | None = None) -> tuple[int, dict]:
    """The next answer's number and the bag to keep. The same ``send`` always gets the number it got before."""
    numbers = [int(d["id"]) for d in drafts()]
    bag = bag if isinstance(bag, dict) else {}
    turns = {str(k): v for k, v in (bag.get("turns") or {}).items() if v in numbers}
    if send and turns.get(str(send)):
        return turns[str(send)], bag
    last = bag.get("last")
    left = [n for n in dict.fromkeys(bag.get("left") or []) if n in numbers]
    if not left:
        rng = rng or random.SystemRandom()
        left = rng.sample(numbers, len(numbers))
        if left[0] == last:            # the new bag must not open with the answer shown a moment ago
            swap = rng.randrange(1, len(left))
            left[0], left[swap] = left[swap], left[0]
    number, left = left[0], left[1:]
    if send:
        turns = dict([*turns.items(), (str(send), number)][-_TURNS_KEPT:])
    return number, {"left": left, "last": number, "turns": turns}
