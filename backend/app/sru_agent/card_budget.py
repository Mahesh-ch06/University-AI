"""One small card per reply (Dec 2026).

The 11 Dec chat export: replies came with a stack of cards (a topic card, then two videos, then a generic card), so
one answer filled the whole chat window. Every reply now keeps, in the order the turn produced them:

* at most ONE information or media card: the first one. The cards are ordered by how directly they answer the
  message (the card of the tool the model chose for this question, then cards matched on keywords, then topic
  videos), so the first is the answer's own card. An explicit "show me videos" gets the video card from its tool,
  which comes first.
  One exception (16 Dec 2026, owner): the placement poster keeps one video card beside it (poster first, then the
  official placement videos), because for placements the visual is the answer.
* at most ONE form (the next detail to fill in: marks, board, programme, contact details...);
* status cards (a callback or campus-visit request that was just made, "connecting you to a counsellor", the
  agent's visible plan, the saved profile): these report what happened in this turn and are always kept.

A reply that already has its own table in the text gets no generic table card (`fee_breakdown`, `comparison`):
that would be a second table of the same figures.

`response_builder._done` applies this to every reply, so no path (fast path, model, flow) can add a second card.
"""
from __future__ import annotations

import re

# The next detail to fill in or pick: the student acts on these.
FORMS = frozenset({
    "contact_details_form", "academic_details_form", "home_state_form", "home_away_card",
    "counsellor_board_selection", "counsellor_marks_input", "counsellor_program_selection",
    "counsellor_route_selection", "counsellor_stage_selection", "counsellor_choice",
    "course_selection", "school_selection", "programme_catalogue", "get_special_concessions", "welcome_actions",
})
# What this turn did: always kept.
STATUS = frozenset({
    "request_counsellor_callback", "request_campus_visit_callback", "counsellor_connect", "agent_plan", "profile",
})

# 16 Dec 2026 (owner: "the poster and the placement videos ... visual is more important than the text"): the placement
# poster may have ONE video card beside it, the official placement videos. Every other reply keeps one card.
POSTER = "placement_highlights"
VIDEOS = frozenset({"video_recommendations", "get_university_videos"})

# Generic tables matched on keywords: they repeat a table the reply already has.
TABLES = frozenset({"fee_breakdown", "comparison"})
_MD_TABLE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$", re.MULTILINE)


def _asked_videos(card) -> bool:
    return isinstance(card, dict) and (card.get("type") == "get_university_videos"
                                       or (card.get("type") in VIDEOS and bool(card.get("asked"))))


def trim(cards, answer: str | None = None) -> list:
    """The cards one reply shows: the first information/media card, the first form and every status card."""
    kept: list = []
    has_form = False
    info_kind = None
    paired = False
    has_table = bool(_MD_TABLE.search(answer or ""))
    # Videos the student asked to see ("show me hostel videos") are the answer: they go before a topic card that was
    # added on keywords (16 Dec 2026: the hostel card was kept and the asked-for videos dropped).
    cards = sorted(cards or (), key=lambda c: 0 if _asked_videos(c) else 1)
    for card in cards:
        kind = card.get("type") if isinstance(card, dict) else None
        if has_table and kind in TABLES:
            continue
        if kind in STATUS:
            kept.append(card)
        elif kind in FORMS:
            if not has_form:
                has_form = True
                kept.append(card)
        elif info_kind is None:
            info_kind = kind
            kept.append(card)
        elif not paired and ((info_kind == POSTER and kind in VIDEOS) or (info_kind in VIDEOS and kind == POSTER)):
            paired = True
            if kind == POSTER:   # the poster first, then its videos
                at = next(i for i, c in enumerate(kept) if isinstance(c, dict) and c.get("type") == info_kind)
                kept.insert(at, card)
            else:
                kept.append(card)
    return kept


_SIZE = re.compile(r"\b(?:how (?:big|large|long|far|old|tall|wide)|what(?: is|['’]?s) the (?:size|area))\b", re.I)
# "How big is the campus and what infrastructure does it have?" also asks for the overview.
_MORE_THAN_SIZE = re.compile(r"\b(?:and|also)\b.{0,40}\b(?:what|which|show|tell|facilities|infrastructure|look like)\b", re.I)


def focused(message: str) -> bool:
    """Specific constraints, dates, counts, sizes and locations don't need a general overview."""
    if _SIZE.search(message or "") and not _MORE_THAN_SIZE.search(message or ""):
        return True
    return bool(re.search(
        r"\b(?:how many (?:\w+ ){0,3}(?:students?|enrol\w*|learners?|seats?)|number of students|enrolment count|"
        r"where (?:is|are|can|do)|inside|within|located|in the (?:girls?|boys?)['’]? hostel|"
        r"which (?:building|block|floor)|when (?:can|does|is)|what time|"
        r"(?:visit|come to campus).{0,35}(?:today|tomorrow|weekend|(?:mon|tues|wednes|thurs|fri|satur|sun)day))\b",
        message or "", re.I))


def relevant(cards, message: str, *, narrow=False) -> list:
    """Run before the count budget, so an unrelated card never crowds out an actionable one."""
    from app.services import video_service
    if not (narrow or focused(message)) or video_service.is_explicit_video_query(message or ""):
        return list(cards or [])
    extras = {"hostel_facilities", "campus_tour", "video_recommendations", "get_university_videos",
              "curriculum", "event_highlights"}
    return [c for c in cards or [] if not isinstance(c, dict) or c.get("type") not in extras]
