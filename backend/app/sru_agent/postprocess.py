"""Post-processing constants and helpers for sru_agent responses."""
from __future__ import annotations

import asyncio
import hashlib
import re

from . import memory

CARD_TOOLS = {
    "calculate_fee",
    "check_eligibility",
    "request_counsellor_callback",
    "request_campus_visit_callback",
    "get_contact_and_apply_links",
    "get_university_videos",
    "find_faculty",
}
FEE_TOOLS = {"calculate_fee", "compare_programs", "get_program_info", "get_special_concessions"}
INFO_CARDS = {"placement_highlights", "hostel_facilities", "campus_tour", "curriculum"}
VIDEO_CARDS = {"video_recommendations", "get_university_videos", "event_highlights"}
HAS_MD_TABLE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$", re.MULTILINE)
_COMPOUND_TRAILING_Q = re.compile(
    r"\n+(?:Would\s+you\s+like|Do\s+you\s+want|Shall\s+I|Want\s+(?:me\s+to|to\s+know)|"
    r"Are\s+you\s+interested\s+in|Can\s+I\s+help\s+you\s+with)\b[^\n]*\b(?:or|and)\b[^\n]*\?\s*$",
    re.I,
)


def strip_trailing_filler_question(text: str, *, keep_question: bool = False) -> str:
    """Remove confusing compound ('A or B?' / 'A and B?') trailing questions while keeping single clear questions."""
    if not text:
        return text
    cleaned = text if keep_question else _COMPOUND_TRAILING_Q.sub("", text.rstrip()).rstrip()
    cleaned = re.sub(r"^\s*(?:great|excellent|fantastic|wonderful) question[!.]\s+", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s+(?:would you like to know more|is there anything else (?:i can help (?:you )?with|you.d like to know)|"
                     r"do you have any other questions|anything else i can help (?:you )?with)\?\s*$", "", cleaned, flags=re.I)
    return cleaned if cleaned else text


def vary(options: list[str], *seed) -> str:
    """Deterministic per-turn wording variation."""
    key = "|".join(str(x) for x in seed)
    return options[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(options)]


async def with_topic_videos(message: str, text: str, cards: list, session_id: str, conversation_id) -> list:
    """Attach up to 2 official SRU videos on the topic asked, at most once per topic per chat."""
    from app.services import video_service

    types_set = {c.get("type") for c in cards if isinstance(c, dict)}
    if types_set & VIDEO_CARDS:
        vids = [
            v
            for c in cards
            if isinstance(c, dict) and c.get("type") in VIDEO_CARDS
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
    if types_set - INFO_CARDS:
        return cards
    if re.search(r"(?:^|\n)\s*Step\s+\d|\bwhich\s+(?:programme|program|board|branch)\b", text or "", re.I):
        return cards
    state = await memory.get_conversation_state(session_id, conversation_id)
    if state.get("fee_intake", {}) and (state.get("fee_intake") or {}).get("waiting_for") not in (None, "done"):
        return cards
    topics = list(state.get("video_topics") or [])
    shown = set(state.get("videos_shown") or [])
    topic = video_service.video_topic(message)
    if not topic or topic in topics:
        return cards
    topic, vids = video_service.topic_videos(message, exclude=shown, limit=2)
    if not vids:
        return cards
    await memory.update_conversation_state(
        session_id,
        conversation_id,
        video_topics=(topics + [topic])[-12:],
        videos_shown=(list(shown) + [v["id"] for v in vids])[-30:],
    )
    return cards + [video_service.create_video_card(vids, topic=topic)]


async def parallel_cards_and_suggestions(
    *,
    cards_coro,
    suggestions_coro,
) -> tuple[list, list]:
    """Run independent post-processing coroutines (topic videos & resume chip) concurrently."""
    cards_res, sugg_res = await asyncio.gather(cards_coro, suggestions_coro, return_exceptions=True)
    final_cards = cards_res if isinstance(cards_res, list) else []
    final_sugg = list(sugg_res) if isinstance(sugg_res, (list, tuple)) else []
    return final_cards, final_sugg


# ---- Dec 2026: no repeated answer, no question dressed as a "Note" --------------------------------------------
_ASKS_REPEAT = re.compile(r"\b(?:repeat|again|once\s+more|same\s+(?:answer|thing)|say\s+that\s+again)\b|"
                          r"\bmalli\s+cheppu|\bphir\s+se\b|\bdobara\b", re.I)


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9ऀ-ൿ]+", " ", (text or "").lower()).strip()


def repeats_previous(answer: str, previous: str, threshold: float = 0.8) -> bool:
    """True when a substantial answer is (nearly) the previous answer again ("yoo bro i just came here by seeing a
    reel" got the earlier answer about why to join SRU word for word)."""
    from difflib import SequenceMatcher

    a, b = _plain(answer), _plain(previous)
    if len(a) < 80 or len(b) < 80:
        return False
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= threshold


def asks_to_repeat(message: str) -> bool:
    return bool(_ASKS_REPEAT.search(message or ""))


_QUESTION_CALLOUT = re.compile(r"^>[ \t]*\[!(?:NOTE|TIP|IMPORTANT)\][ \t]*(?:\n>[ \t]*)?([^\n>][^\n]*\?)[ \t]*$",
                               re.I | re.M)


def accreditation_wording(text: str) -> str:
    """Keep the actual accreditation level and drop promotional modifiers.

    SR University describes itself as the only private university in Telangana with national and global ranks (handbook 14);
    no source says that about NBA, so "only" does not move over to it (24 Dec 2026)."""
    text = re.sub(r"\bthe only (private university in Telangana (?:with|holding|having|to (?:hold|have))\b[^.\n]{0,40}\bNBA\b)",
                  r"a \1", text or "", flags=re.I)
    return re.sub(r"\b(?:top[- ]tier|prestigious|premier)\s+(?=(?:\*\*)?(?:tier[- ](?:i|1)\s+)?nba\b)",
                  "", text, flags=re.I)


_SIGNS = {r"\geq": "≥", r"\ge": "≥", r"\leq": "≤", r"\le": "≤", r"\times": "×", r"\rightarrow": "→", r"\to": "→",
          r"\approx": "≈", r"\pm": "±", r"\%": "%", r"\$": "$", r"\cdot": "·"}


def said_once(text: str) -> str:
    """"as per 2027-28 fees, as per Admissions Office" -> "as per the Admissions Office’s 2027-28 fees"."""
    return re.sub(r"\bas per (?:the )?(\*{0,2}\d{4}-\d{2}\*{0,2}) (fees?|fee card),? as per (?:the )?Admissions Office\b",
                  r"as per the Admissions Office’s \1 \2", text or "", flags=re.I)


def plain_signs(text: str) -> str:
    """"CGPA $\\ge 3.50$" -> "CGPA ≥ 3.50": the chat shows text, not formulas. Dollar prices are left alone."""
    def plain(m: re.Match) -> str:
        inner = re.sub(r"\\(?:text|mathbf|mathrm)\{([^{}]*)\}", r"\1", m[1])
        for sign, shown in _SIGNS.items():
            inner = inner.replace(sign, shown)
        return inner.strip() if "\\" not in inner else m[0]
    return re.sub(r"\$([^$\n]{0,80}\\[^$\n]{1,80})\$", plain, text or "")


def unwrap_question_callouts(text: str) -> str:
    """'> [!NOTE] Shall I calculate your fee?' is a question, not a note: shown as plain text (the widget drew a
    lone "Note" heading above it)."""
    return _QUESTION_CALLOUT.sub(lambda m: m.group(1).strip(), text or "")
