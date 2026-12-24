"""The question a friendly person asks after answering yours (docs/116, SRU, 23 Dec 2026: "make it interactive").

"The hostel mess serves four meals a day …" is followed by "Are you planning to stay in the hostel? I can show you the
room options or what hostel life is like." The question is about the student and the subject they brought up, and every
button under it is something Buddy has a checked answer for. The questions are data (knowledge_base/next_questions.json),
in the student's language, and carry no facts of their own.

When it stays quiet: an answer that already asks something, a form, a call offer or the name question on the screen, a
goodbye, a refusal, a complaint, a sensitive subject, a language without reviewed wording. A question about the canteen,
the cafeteria or a kiosk is answered and left there (SRU's own example of a small question that stays small). Each question comes once per
chat, and after two that were passed over the next answer simply stands."""
from __future__ import annotations

import re
from functools import lru_cache

from . import interaction, suggestion_policy, wording

BOOK = "next_questions"
PASSED_OVER = 2


@lru_cache(maxsize=1)
def _subjects() -> list[tuple[re.Pattern, list[str]]]:
    return [(re.compile(s["when"], re.I), s["ask"]) for s in wording.book(BOOK)["subjects"]]


@lru_cache(maxsize=1)
def _quiet() -> re.Pattern:
    return re.compile(wording.book(BOOK)["quiet"], re.I)


# "Let me know if you'd like the room options." already leaves the student a way on
_OFFERS = re.compile(r"\b(?:(?:choose|pick|select|type|tap)\s+(?:a|an|any|one|your|its|the)|let me know|feel free|just ask|tell me (?:if|which|your)|(?:if|would) you(?:['’]d| would)? like|i can (?:also )?(?:help|tell|show|share|guide))\b", re.I)


def _norm(text: str) -> str:
    return re.sub(r"[^\w&]+", " ", text or "").casefold().strip()


def _fits(key: str, message: str, asked: list[str], used: list[str]) -> bool:
    entry = wording.book(BOOK)["questions"][key]
    chips = {_norm(c) for c in entry["chips"]}
    return key not in asked and not chips & {_norm(message), *used} and not (
        entry.get("unless") and re.search(entry["unless"], message, re.I))


_ASKS = re.compile(r"[?？](?=[\s*_)]|$)")               # "Which course ...? I can help you with ..." asks already


def choose(message: str, answer: str, state: dict) -> str | None:
    """The key of the question that fits under this answer, or None."""
    text = (answer or "").strip()
    last = text.split("\n")[-1]
    if not text or _OFFERS.search(last) or _ASKS.search(last) or _quiet().search(message):
        return None
    asked, used = list(state.get("next_asked") or []), list(state.get("next_used") or [])
    for when, keys in _subjects():
        if when.search(message):
            return next((k for k in keys if _fits(k, message, asked, used)), None)
    return None


_YES = re.compile(r"\W*(?:yes|yeah|yep|sure|ok(?:ay)?|avunu|haa?n?|అవును|हाँ|हां)(?:[\s,]+(?:please|pls|andi|ji|sure))?\W*", re.I)
_NO = re.compile(r"\W*(?:no|nope|nah|ledu|kaadu|vaddu|nahi+n?|లేదు|కాదు|వద్దు|नहीं)(?:[\s,]+(?:thanks?|thank\s+you|andi|ji|please))?\W*", re.I)


def buttons(choices: list[str], shown: list[str]) -> list[str]:
    """The choices of the question. A student who keeps to one subject was also being shown a way to another
    (suggestion_policy.vary_browsing): that one stays."""
    elsewhere = [c for c in shown if c not in choices and any(c == other for _, other in suggestion_policy._OTHER_TOPICS)][:1]
    return [*choices[:suggestion_policy.MAX_CHIPS - len(elsewhere)], *elsewhere] if choices else list(shown)


def taken(message: str, state: dict) -> str | None:
    """"Yes" to the question under the last answer means its first choice; None when nothing was asked."""
    first = (state.get("next_open") or {}).get("first")
    return first if first and (interaction.agrees(message) or _YES.fullmatch(message or "")) else None


def refused(message: str, state: dict) -> bool:
    """"No" to it: nothing is looked up, and the next subject is theirs to choose."""
    return bool(state.get("next_open")) and bool(_NO.fullmatch(message or "") or interaction.not_now(message))


def follow(message: str, meaning: str | None, answer: str, state: dict, *, seed: str = "", quiet: bool = False) -> tuple[dict | None, dict]:
    """({"text", "chips"} or None, the state changes of this turn)."""
    waiting, used = state.get("next_open") or {}, [*(state.get("next_used") or []), _norm(message)][-20:]
    left = int(state.get("next_left") or 0)
    if waiting:
        answered = _norm(message) in map(_norm, waiting.get("chips") or []) or bool(
            suggestion_policy.subject_words(message) & suggestion_policy.subject_words(waiting.get("said") or ""))
        left = 0 if answered else left + 1
    changes = {"next_open": None, "next_used": used, "next_left": left}
    if quiet:
        return None, changes
    if left >= PASSED_OVER:
        return None, {**changes, "next_left": 0}
    if meaning and _quiet().search(meaning):             # "What time will I reach home?" after the bus is about the bus
        return None, changes
    key = choose(message, answer, state) or (choose(meaning, answer, state) if meaning and meaning != message else None)
    if not key:
        return None, changes
    text, native = wording.line(key, seed=seed, book=BOOK)
    if not native:
        return None, changes
    chips = list(wording.book(BOOK)["questions"][key]["chips"])
    changes.update(next_asked=[*(state.get("next_asked") or []), key],
                   next_open={"first": chips[0] if chips else None, "chips": chips,
                              "said": " ".join([wording.line(key, seed=seed, english=True, book=BOOK)[0], *chips])})
    return {"text": text, "chips": chips}, changes
