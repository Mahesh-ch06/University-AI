"""Answers the university gave to a question SRU Buddy could not answer (docs/116).

Staff write one on purpose, with its source, scope, responsible owner and dates, and a named person approves it. Only
then may it be used, only between its two dates, and only for the same question: the content words must be equal, so
"Sunday's canteen menu" never answers "Monday's canteen menu". The dates are checked every time an answer is used, not
when the list is loaded, so a cached copy cannot outlive its expiry."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

log = logging.getLogger("sru_agent")

REFRESH_SECONDS = 60
_IST = timezone(timedelta(hours=5, minutes=30))
_FILLER = frozenset("""
a an the is are was be do does did can could will would should may i we you they it its there this that these those my me our us of in on
at for from to by with and or also so please tell know want need about any some what which who when where how why have has get got sr sru srus
university campus college s re serve serves served serving available availability currently current now exactly
""".split())
_loader = None
_cache: tuple[float, list["Reviewed"]] | None = None


@dataclass(frozen=True)
class Reviewed:
    id: str
    question: str
    answer: str
    source: str
    scope: str
    effective_from: date
    expires_on: date

    def live(self, today: date) -> bool:
        return self.effective_from <= today <= self.expires_on


def set_loader(fn) -> None:
    """fn() -> the approved answers. Without one (tests, no database) nothing is ever reused."""
    global _loader
    _loader = fn
    refresh()


def refresh() -> None:
    """Forget the loaded list: an answer was approved or withdrawn."""
    global _cache
    _cache = None


def today() -> date:
    return datetime.now(_IST).date()


_ASKS = (("time", r"\b(?:what time|when|timings?|hours?|open|close[sd]?|closing|opening)\b"), ("where", r"\bwhere\b|\blocat"),
         ("price", r"\b(?:price|cost|how much|rate|charge)"), ("who", r"\bwho\b"), ("count", r"\bhow many\b"), ("why", r"\bwhy\b"))


def key(question: str) -> frozenset[str]:
    """What a question is about, without its small words. "Sunday’s menu" and "the menu on Sundays" are the same."""
    text = re.sub(r"['’]s\b", "", (question or "").casefold())
    words = {w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
             for w in re.findall(r"[^\W_]+", text) if w not in _FILLER}
    kinds = {f"?{name}" for name, pattern in _ASKS if re.search(pattern, text)}
    negative = {"?not"} if re.search(r"\bnot?\b|n['’]t\b|\bwithout\b", text) else set()
    return frozenset(words | kinds | negative)


async def _approved() -> list[Reviewed]:
    global _cache
    if _loader is None:
        return []
    if _cache is None or time.monotonic() - _cache[0] > REFRESH_SECONDS:
        try:
            _cache = (time.monotonic(), await _loader())
        except Exception:
            log.exception("reviewed answers not loaded")
            _cache = (time.monotonic(), [])        # never serve an older list instead
    return _cache[1]


async def find(*questions: str | None) -> Reviewed | None:
    """The approved answer that is in force today for exactly this question, or None."""
    wanted = {k for q in questions if q and len(k := key(q)) >= 2}
    if not wanted or _loader is None:
        return None
    now = today()
    found = [item for item in await _approved() if item.live(now) and key(item.question) in wanted]
    return max(found, key=lambda item: item.effective_from) if found else None
