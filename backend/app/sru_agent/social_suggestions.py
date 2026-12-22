"""An optional footnote on an answer, or a direct request for SRU's accounts.

Only platform identifiers leave the agent. The chat owns the two fixed destinations.
No model output, retrieved link or admin-supplied URL can select a destination.
"""
from __future__ import annotations

import re
from typing import Literal, TypedDict

from app.services import app_settings, video_service
from . import campus_life, card_budget, conduct, guidance, memory, suggestion_policy
from .lingo.normalize import understood

Platform = Literal["instagram", "youtube"]


class CampusLinks(TypedDict):
    platforms: list[Platform]
    requested: bool


_BOTH: tuple[Platform, ...] = ("instagram", "youtube")
_MEDIA = {"campus_tour", "event_highlights", "video_recommendations", "get_university_videos"}
_INSTAGRAM = re.compile(r"\b(?:instagram|insta|ig)\b|ఇన్\u200c?స్టాగ్రామ్|इंस्टाग्राम")
_YOUTUBE = re.compile(r"\b(?:you ?tube|yt)\b|యూట్యూబ్|यूट्यूब")
_SOCIAL = re.compile(r"\bsocial(?: media|s|(?= (?:links?|accounts?|suggestions?|updates?)))\b|సోషల్ మీడియా|सोशल मीडिया")
_CAMPUS = re.compile(r"\b(?:campus|student life|student activities|clubs?|fests?|festivals?|events?)\b|ఫెస్ట్|कैंपस")
_STOP = re.compile(r"\b(?:no more|no|stop|hide|avoid|don'?t|do not|never|not interested|vaddu|oddu|mat dikhao|nahi chahiye)\b|వద్దు|मत दिखा|नहीं चाहिए")
_UPDATES = re.compile(r"\b(?:(?:stay|keep|get) (?:me )?updated|(?:get|see|find|follow) (?:\w+ ){0,4}updates|where (?:can|do) (?:i|we) follow)\b")
# A closed vocabulary prevents an incidental mention ("I saw an Instagram ad ...")
# or a second, sensitive question from being treated as a request for an account.
_REQUEST_WORDS = frozenset("""
a an the for of to on at in and or is are does do have has you your i we can could would how where
what s me please send share give tell show find get see check stay keep updated updates about follow
sru sr university official social media socials accounts account links link channel page pages handle
handles profile id url campus life student activities fest fests events event clubs subscribe
lo ki kavali ivvu cheppu pampu ela chudali ka ke hai kya mujhe chahiye batao bhejo dijiye
""".split())
_DECLINE_WORDS = frozenset("""
no more stop hide avoid don t dont do not never interested want any these those again sending showing
suggesting suggest suggestions updates videos please now anymore vaddu oddu mat dikhao nahi chahiye
""".split())
_EXPLORE_WORDS = frozenset("""
what s which how is are do can does a the any at in on for of you your i we have there here happen
happens like available tell me about more show give please describe explore list know want to and
sr sru university college student students campus life experience culture vibes activities events event
fest fests festival festivals annual cultural technical clubs club tech dance music coding sports
fun after classes outside beyond lo ela undi untayi unnayi untundi em emi cheppu gurinchi
mein me kaise kaisa hai hain kya batao
""".split())


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


def request(message: str) -> list[Platform] | None:
    """None leaves the original flow alone. An empty list is an explicit opt-out."""
    text = re.sub(r"\s+", " ", message.casefold().replace("’", "'")).strip()
    if len(text) > 150 or "?" in text.rstrip("?!.") or "://" in text:
        return None
    platforms = [p for p, rx in zip(_BOTH, (_INSTAGRAM, _YOUTUBE)) if rx.search(text)]
    social = _SOCIAL.search(text)
    updates = _UPDATES.search(text) and (_CAMPUS.search(text) or re.search(r"\bsru\b|sr university", text))
    decline = _STOP.search(text) and (platforms or social or (
        _CAMPUS.search(text) and re.search(r"videos?|updates|links?", text)))
    if not (platforms or social or updates or decline):
        return None
    rest = _YOUTUBE.sub(" ", _INSTAGRAM.sub(" ", _SOCIAL.sub(" ", text)))
    for word in ("లింక్", "ఇవ్వండి", "కావాలి", "పేజీ", "ఛానల్", "ఎక్కడ", "లింకు", "एसआरयू",
                 "लिंक", "चैनल", "का", "की", "पेज", "चाहिए", "बताओ", "भेजो", "क्या", "है"):
        rest = rest.replace(word, " ")
    if decline:
        rest = _STOP.sub(" ", rest)
        return None if _words(rest) - _REQUEST_WORDS - _DECLINE_WORDS else []
    if _words(rest) - _REQUEST_WORDS or not (platforms or updates or re.search(r"media|socials|links?|accounts?|మీడియా|मीडिया", text)):
        return None
    return platforms or list(_BOTH)


def exploring(message: str) -> bool:
    """Opt in only a single broad campus question. Dates, logistics and unknown words fail closed."""
    text = message.strip().casefold().rstrip("?.!")
    if not text or len(text) > 140 or "?" in text or card_budget.focused(text):
        return False
    for native, term in (("క్యాంపస్ లైఫ్", "campus life"), ("క్యాంపస్", "campus"), ("ఫెస్ట్స్", "fests"),
                         ("ఫెస్ట్", "fest"), ("ఎలా ఉంటుంది", "how"), ("ఎలా ఉంటాయి", "how"),
                         ("कैंपस लाइफ", "campus life"), ("कैसी है", "how"), ("फेस्ट", "fest")):
        text = text.replace(native, term)
    topic = campus_life.topic(understood(text), waiting=True) or ""
    if topic.startswith("event:"):
        event = campus_life.find_event(text)
        if event:
            for name in campus_life._names(event):
                text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "event", text)
    elif topic not in {"campus_life", "clubs", "events"} or not re.search(
            r"\b(?:life|clubs?|fests?|festivals?|events?|activities|culture|classes|vibes?|experience)\b", text):
        return False
    return not (_words(text) - _EXPLORE_WORDS or suggestion_policy.admissions_now(message)
                or guidance.concern(message) or conduct.classify(message)
                or video_service.is_explicit_video_query(message))


def attach(done: dict, platforms: list[Platform], *, requested: bool) -> None:
    """Reuse the surviving media card or take the vacant information slot. Never stack cards."""
    links: CampusLinks = {"platforms": platforms, "requested": requested}
    cards = done.get("cards") or [{"type": "campus_links"}]
    done["cards"] = card_budget.trim([{**cards[0], "campus_links": links}, *cards[1:]], done["answer"])


async def suggest(done: dict, message: str, session_id: str, conversation_id) -> None:
    if not app_settings.get("campus_social_suggestions"):
        return
    cards = done.get("cards") or []
    if len(cards) > 1 or any(c.get("type") not in _MEDIA for c in cards):
        return
    telemetry = done.get("telemetry") or {}
    answer = done.get("answer") or ""
    if (done.get("flow") or telemetry.get("fallback_decision") or telemetry.get("verification_failures")
            or telemetry.get("response_mode") in ("fallback", "plain") or len(answer) < 50
            or re.search(r"instagram|you ?tube|https?://|can't confirm|couldn.t verify|try again|sorry|"
                         r"harass|ragging|emergency|not (?:listed|available)|isn.t on|\bStep \d", answer, re.I)
            or not exploring(message)):
        return
    state = await memory.get_conversation_state(session_id, conversation_id)
    if (state.get("campus_links_status") or suggestion_policy.admissions_step_open(state)
            or any(state.get(k) for k in ("confirm_lead", "pending_phone", "awaiting_name", "pending_concession",
                                          "awaiting_date_confirmation", "rank_question"))
            or (state.get("dialogue") or {}).get("step")):
        return
    await memory.update_conversation_state(session_id, conversation_id, campus_links_status="shown")
    attach(done, list(_BOTH), requested=False)
