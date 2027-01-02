"""Stateless flow, video, marks-form, and variation helpers for the SRU agent."""

import hashlib
import re

from . import fee_coordinator, fee_intake, fee_journey, fees, memory

_INFO_CARDS = {"placement_highlights", "hostel_facilities", "campus_tour", "curriculum"}
_VIDEO_CARDS = {"video_recommendations", "get_university_videos", "event_highlights"}
_ASKS_MARKS = re.compile(
    r"\b(?:what|which|share|enter|send|tell\s+me|type|give\s+me)\b[^?\n]{0,70}\b(?:marks|percentage|score|aggregate)\b[^?\n]*\?"
    r"|\bwhat\s+percentage\s+did\s+you\s+(?:score|get)\b",
    re.I,
)
_MARKS_CARD_TYPES = {"counsellor_marks_input", "academic_details_form", "fee_scholarship_form"}


def _vary(options: list[str], *seed) -> str:
    """Deterministically pick one natural phrasing variation for a line."""
    key = "|".join(str(x) for x in seed)
    return options[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(options)]


def _other_program_named(message: str, conv_state: dict) -> bool:
    """True when a student asks about a different programme during an active fee evaluation."""
    named = fees.find_program(message or "")
    current = fees.find_program(str((conv_state.get(fee_journey.KEY) or {}).get("program") or ""))
    return bool(named and current and named != current and not fee_journey._SWITCH.search(message or ""))


def _open_step(profile: dict, conv_state: dict) -> dict | None:
    """Delegate to fee_coordinator.open_step."""
    return fee_coordinator.open_step(profile, conv_state)


# A yes / no question ("Do you have a gym?", "Is there a coding club?", "Are AC rooms available?") is answered in
# words; a video does not answer it (Dec 2026).
_CLOSED_QUESTION = re.compile(r"^\W*(?:do|does|did|is|are|was|were|can|could|will|would|has|have|should)\b", re.I)


def _seen_video(v: dict, shown: set, topics: list, video_service) -> bool:
    return v.get("id") in shown or any(video_service._same_category(v.get("category") or "", t) for t in topics)


_MONEY_TOPICS = {"fee", "fee_personal", "scholarship", "concessions", "eligibility", "transport"}


async def _with_topic_videos(message: str, text: str, cards: list, session_id: str, conversation_id) -> list:
    """Attach up to 2 official SRU videos for informational topics, once per topic per chat. Video cards added by
    another path keep to the same rule unless the student asked for videos: never a video or a video topic the
    chat has already shown (Dec 2026: hostel follow-ups showed the same hostel videos again)."""
    from app.services import video_service
    from . import card_budget, university_overview
    if card_budget.focused(message) and not video_service.is_explicit_video_query(message or ""):
        return card_budget.relevant(cards, message)

    types = {c.get("type") for c in cards if isinstance(c, dict)}
    explicit = video_service.is_explicit_video_query(message or "")
    if types & _VIDEO_CARDS and not explicit:
        state = await memory.get_conversation_state(session_id, conversation_id)
        shown, topics = set(state.get("videos_shown") or []), list(state.get("video_topics") or [])
        kept = []
        for c in cards:
            if isinstance(c, dict) and c.get("type") in _VIDEO_CARDS:
                holder = c.get("data") if isinstance(c.get("data"), dict) else c
                vids = [v for v in holder.get("videos") or [] if isinstance(v, dict)]
                fresh = [v for v in vids if not _seen_video(v, shown, topics, video_service)]
                if vids and not fresh:
                    continue
                if fresh != vids:
                    c = {**c, "data": {**holder, "videos": fresh}} if holder is not c else {**c, "videos": fresh}
            kept.append(c)
        cards = kept
        types = {c.get("type") for c in cards if isinstance(c, dict)}
    if types & _VIDEO_CARDS:
        vids = [
            v
            for c in cards
            if isinstance(c, dict) and c.get("type") in _VIDEO_CARDS
            for v in ((c.get("data") or c).get("videos") or [])
            if isinstance(v, dict)
        ]
        if vids:
            state = await memory.get_conversation_state(session_id, conversation_id)
            topic = video_service.video_topic(message) or vids[0].get("category")
            await memory.update_conversation_state(
                session_id,
                conversation_id,
                video_topics=(list(state.get("video_topics") or []) + ([topic] if topic else []))[-12:],
                videos_shown=(list(state.get("videos_shown") or []) + [v.get("id") for v in vids])[-30:],
            )
        return cards
    if types - _INFO_CARDS:
        return cards
    if re.search(r"(?:^|\n)\s*Step\s+\d|\bwhich\s+(?:programme|program|board|branch)\b", text or "", re.I):
        return cards
    # A question about SRU's rankings or its founder is a new topic of its own: its videos show even when it is put as
    # yes / no ("Is SRU ranked in NIRF?") or comes after fee questions (15 Dec 2026: ranking answers had no videos).
    # Placements ("Is placement good at SRU?") and what students and parents say ("Is SRU good?") too (16 Dec 2026).
    # A general question about SRU ("Tell me about SRU", "Why this university?") too: the campus tour (25 Dec 2026).
    about_sru = university_overview.matches(message or "")
    own_topic = about_sru or video_service.video_topic(message) in (
        video_service.RANKINGS_TOPIC, video_service.FOUNDER_TOPIC, video_service.PLACEMENTS_TOPIC,
        video_service.TESTIMONIALS_TOPIC)
    if _CLOSED_QUESTION.match(message or "") and not explicit and not own_topic:
        return cards
    state = await memory.get_conversation_state(session_id, conversation_id)
    if state.get("fee_intake", {}) and (state.get("fee_intake") or {}).get("waiting_for") not in (None, "done"):
        return cards
    if state.get("active_topic") in _MONEY_TOPICS and not explicit and not own_topic:
        # the conversation is about fees / scholarships / eligibility: "sorry I meant BBA" changes the programme of
        # that question; programme videos under the answer are not what was asked (Dec 2026)
        return cards
    topics = list(state.get("video_topics") or [])
    shown = set(state.get("videos_shown") or [])
    topic, vids = video_service.topic_videos(message, exclude=shown, limit=2, about_sru=about_sru)
    if not vids or topic in topics:
        return cards
    await memory.update_conversation_state(
        session_id,
        conversation_id,
        video_topics=(topics + [topic])[-12:],
        videos_shown=(list(shown) + [v["id"] for v in vids])[-30:],
    )
    return cards + [video_service.create_video_card(vids, topic=topic)]


async def _offer_fee_chart(session_id, conversation_id, cards) -> bool:
    """True once per conversation when a fee card includes hostel or transport."""
    if not any(
        isinstance(c, dict)
        and c.get("type") == "calculate_fee"
        and isinstance(c.get("data"), dict)
        and (c["data"].get("has_hostel") or c["data"].get("transport_per_year"))
        for c in cards or ()
    ):
        return False
    state = await memory.get_conversation_state(session_id, conversation_id)
    if state.get("fee_chart_offered"):
        return False
    await memory.update_conversation_state(session_id, conversation_id, fee_chart_offered=True, offer="fee_chart")
    return True


def _with_marks_form(text: str, cards: list, session_id: str = "", profile: dict | None = None) -> list:
    """The marks card under a step that asks for marks or a percentage, when their total is known. The total is never
    asked for (docs/137): without it the student simply types the marks."""
    if any(isinstance(c, dict) and c.get("type") in _MARKS_CARD_TYPES for c in cards):
        return cards
    if not _ASKS_MARKS.search(text or "") or (
        re.search(r"\b(?:rank|percentile)\b[^?\n]*\?\s*$", text or "", re.I)
        and not re.search(r"\bmarks\b", text or "", re.I)
    ):
        return cards
    if re.search(r"\*\*\d+(?:\.\d+)?\s+(?:marks|మార్కులు|अंक)\*\*", text or ""):      # "What percentage is **450 marks**?": typed (docs/137)
        return cards
    if re.search(r"which\s+board|where\s+are\s+you\s+in\s+intermediate|which\s+group", text or "", re.I):
        return cards
    mx = None
    b_key = (profile or {}).get("board_key")
    m = re.search(r"\(out\s+of\s+(\d{3,4})\)", text or "")
    if m:
        mx = int(m.group(1))
    elif b_key:
        mx = fee_intake.get_max_marks(b_key, (profile or {}).get("academic_stage") or "completed")
    elif re.search(r"\bpercentage\b", text or "", re.I) and not re.search(r"\bmarks\b", text or "", re.I):
        mx = 100
    if not mx:
        return cards
    card = {
        "type": "counsellor_marks_input",
        "title": "Enter your marks",
        "max_marks": mx,
        "step_label": "Your marks",
        "hint": "You can also type them, e.g. 870 out of 1000 or 87%.",
    }
    if b_key:
        card["board_key"] = b_key
    return cards + [card]
