"""Hostel interest and regional personalization: what happens around a chat turn (docs/74).

  * after_turn(): after the agent has answered the student's question, read the conversation for hostel interest
    (hostel_interest.assess + the model's note), keep the student's profile and lead in step, and add ONE card:
    the home state form (confirmed interest, state not known yet) or the "Home Away From Home" card (state known).
  * handle_submission(): the form's Continue / Maybe later / Change state, sent as structured data.
  * typed_submission(): a state typed (or "maybe later") while the form is open is treated like the form.

All state transitions and persistence happen here, in code. The model never writes to the database: it can only
note its reading of the student's interest (tools.note_hostel_interest), and write the welcome words, which are
checked before use (no numbers, no facts, nothing about language, religion, food, finances or culture).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from datetime import datetime, timezone

from . import home_states, hostel_interest, memory

log = logging.getLogger("sru_agent")

_lead_syncer = None


def set_lead_syncer(fn):
    """fn: async (profile: dict) -> int. Puts the profile's home state / hostel interest on the student's leads."""
    global _lead_syncer
    _lead_syncer = fn


async def sync_lead(profile: dict) -> None:
    """Best effort, never breaks the chat: the profile keeps the values, and a lead created later copies them."""
    from . import applicants
    if applicants.separate_contact():
        return  # a parent's shared number must not update a sibling's lead
    if _lead_syncer is None or not (profile.get("phone") or profile.get("last_lead_id")):
        return
    try:
        await asyncio.wait_for(_lead_syncer(dict(profile)), timeout=5)
    except Exception as exc:
        log.warning("hostel lead sync skipped: %s", type(exc).__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _state(conv_state: dict | None) -> dict:
    return dict((conv_state or {}).get("hostel") or {})


async def _set_state(session_id, conversation_id, hs: dict) -> None:
    await memory.update_conversation_state(session_id, conversation_id, hostel=hs)


def _user_messages(history: list | None, message: str) -> list[str]:
    said = [h.get("text", "") for h in (history or []) if h.get("role") == "user" and h.get("text")]
    if not said or said[-1] != message:
        said.append(message)
    return said[-12:]


async def save_home_state(session_id: str, state: home_states.HomeState) -> dict:
    profile = await memory.get_profile(session_id)
    if profile.get("home_state") == state.name and profile.get("state_captured_at"):
        return profile
    profile = await memory.update_profile(session_id, home_state=state.name, state_captured_at=_now())
    if profile.pop("state_form_declined", None) is not None:
        profile = await memory.replace_profile(session_id, profile)
    await sync_lead(profile)
    return profile


async def _record_interest(session_id: str, profile: dict, level: str) -> dict:
    if level == "confirmed" and profile.get("hostel_interested") is not True:
        profile = await memory.update_profile(session_id, hostel_interested=True,
                                              hostel_interest_at=profile.get("hostel_interest_at") or _now())
        await sync_lead(profile)
    elif level == hostel_interest.NOT_INTERESTED and profile.get("hostel_interested") is True:
        profile = await memory.update_profile(session_id, hostel_interested=False)
        await sync_lead(profile)
    return profile


# ---- the welcome words -------------------------------------------------------------------------------------------
_FALLBACK = {
    "out_of_state": (
        "Welcome! Moving from {state} to a new campus is a big step, and I'm glad to help you settle in.",
        "It's lovely to have someone from {state} joining us. Let's make your move to SR University a smooth one.",
        "{state} to Warangal: a new chapter begins. I'm here to help you feel at home on campus.",
    ),
    "home": (
        "Great to have you from {state}! You'll be close to home, with campus life right at your doorstep.",
        "A fellow {state} student! Staying on campus means comfort and convenience close to home.",
        "Welcome! Being from {state}, home is never too far, and campus life will be right around you.",
    ),
    "international": (
        "A warm welcome to you! We're glad you're considering SR University, and I'm here to help you settle in.",
        "Welcome! Joining us from outside India is exciting, and I'll help you feel at home on campus.",
        "It's wonderful to have you with us. Let's make your move to SR University as smooth as possible.",
    ),
}
_PARENT_FALLBACK = {
    "out_of_state": "Thank you! Moving from {state} is a big step for your child, and we're here to help them settle in.",
    "home": "Thank you! Your child will be close to home in {state}, with campus life right around them.",
    "international": "Thank you! We'll help your child feel welcome and settle in comfortably at SR University.",
}
# Words a welcome must never contain: it must not assume anything about the student from their state.
_WELCOME_BANNED = re.compile(
    r"\d|₹|\b(?:rs\.?|rupees?|lakh|fee|fees|scholarship|eligib\w*|booked|reserved|confirmed|guarantee\w*|"
    r"religio\w*|caste|temple|church|mosque|festival\w*|cuisine|food|dish\w*|biryani|dosa|idli|rice|spic\w*|"
    r"mother\s+tongue|your\s+language|speak\w*|culture|cultural|tradition\w*|rich|poor|"
    r"(?:your|their|his|her)\s+(?:community|people|caste|religion)|"
    r"afford\w*|km|kilomet\w*|hours?\s+away|distance)\b",
    re.IGNORECASE)


def fallback_welcome(state_name: str, session_id: str, parent: bool = False) -> str:
    category = home_states.category(state_name) or "out_of_state"
    if parent:
        return _PARENT_FALLBACK[category].format(state=state_name)
    options = _FALLBACK[category]
    pick = int(hashlib.sha256(f"{session_id}:{state_name}".encode()).hexdigest(), 16) % len(options)
    return options[pick].format(state=state_name)


def welcome_brief(state_name: str, parent: bool) -> str:
    from app.services.prompt_service import load_prompt

    category = home_states.category(state_name)
    note = {"home": "the university's own state", "international": "outside India: do not guess the country",
            "out_of_state": "a different state from the university's (Telangana)"}.get(category or "", "")
    cue = home_states.GREETING_CUES.get(state_name) or "none"
    return (load_prompt("home_state_welcome_v2")
            .replace("{{STATE}}", state_name if category != "international" else "Outside India")
            .replace("{{CATEGORY_NOTE}}", note)
            .replace("{{WHO}}", "a parent asking for their child" if parent else "the student")
            .replace("{{GREETING_CUE}}", cue))


def acceptable_welcome(text: str | None) -> str | None:
    """The welcome if it passes the check, else None. Only the first paragraph is used: the general chat prompt
    sometimes adds a follow-up offer ("Would you like to review the application steps?") after it."""
    text = re.split(r"\n\s*\n", (text or "").strip(), maxsplit=1)[0]
    text = re.sub(r"\s+", " ", text.strip().strip('"'))
    if not text or len(text.split()) > 55 or "?" in text or _WELCOME_BANNED.search(text) or "\n" in text:
        return None
    if re.search(r"[#*|•]", text):
        return None
    return text


async def welcome(state_name: str, message: str, session_id: str, *, history=None, profile=None,
                  conv_state=None, writer=None) -> str:
    """The personalised welcome: written by the model for this student and conversation, checked, and otherwise
    one of a few varied fallbacks for the state's category."""
    parent = bool((profile or {}).get("is_parent") or _state(conv_state).get("parent"))
    if writer is not None:
        try:
            words = await asyncio.wait_for(
                writer(welcome_brief(state_name, parent), message, session_id, history=history, profile=profile,
                       conv_state=conv_state), timeout=8)
            ok = acceptable_welcome(words)
            if ok:
                return ok
            if words:
                log.info("home state welcome rejected by the check; using a fallback")
        except Exception as exc:
            log.info("home state welcome not written by the model (%s)", type(exc).__name__)
    return fallback_welcome(state_name, session_id, parent)


async def _home_away_card(state_name, message, session_id, conversation_id, hs, *, history, profile, conv_state,
                          writer) -> dict:
    from app.services import card_service

    greeting = await welcome(state_name, message, session_id, history=history, profile=profile,
                             conv_state=conv_state, writer=writer)
    hs.update(card_shown_for=state_name, form_open=False)
    await _set_state(session_id, conversation_id, hs)
    return card_service.build_home_away_card(state_name, greeting)


# ---- after the answer ------------------------------------------------------------------------------------------
async def after_turn(done: dict, message: str, session_id: str, conversation_id, *, writer=None) -> list[dict]:
    """The cards to add under this turn's answer (none, the form, or the Home Away card)."""
    from app.services import card_service

    if any(isinstance(c, dict) and c.get("type") in ("home_state_form", "home_away_card")
           for c in done.get("cards") or []):
        return []
    profile = await memory.get_profile(session_id)
    conv_state = await memory.get_conversation_state(session_id, conversation_id)
    history = await memory.get_history(session_id, conversation_id)
    hs = _state(conv_state)

    typed = home_states.find_in_text(message)
    if typed and typed.name != profile.get("home_state"):
        profile = await save_home_state(session_id, typed)
        hs["form_open"] = False

    rules = hostel_interest.assess(_user_messages(history, message))
    result = hostel_interest.combine(rules, hs.get("model_level"))
    if result.on_behalf_of_child:
        hs["parent"] = True
    hs["level"] = result.level
    profile = await _record_interest(session_id, profile, result.level)

    action = hostel_interest.decide(result, profile, {**conv_state, "hostel": hs})
    cards = []
    if action == "form":
        hs.update(form_shown=True, form_open=True)
        cards.append(card_service.build_home_state_form())
    elif action == "card":
        cards.append(await _home_away_card(profile["home_state"], message, session_id, conversation_id, hs,
                                           history=history, profile=profile, conv_state=conv_state, writer=writer))
    await _set_state(session_id, conversation_id, hs)
    return cards


# ---- the form --------------------------------------------------------------------------------------------------
_LATER = re.compile(r"^\s*(?:maybe\s+later|later|not\s+now|skip|no\s+thanks?|no\s+thank\s+you|i'?d\s+rather\s+not|"
                    r"prefer\s+not\s+to\s+say|don'?t\s+want\s+to\s+(?:say|share))\s*[.!]*\s*$", re.IGNORECASE)


def typed_submission(message: str, conv_state: dict) -> dict | None:
    """While the form is open, a typed state name or 'maybe later' answers it like the form would."""
    if not _state(conv_state).get("form_open"):
        return None
    if _LATER.match(message or ""):
        return {"choice": "later"}
    state = home_states.normalize(message) or home_states.find_in_text(message)
    if state and len((message or "").split()) <= 8:
        return {"choice": "select", "state_code": state.code}
    return None


_ACKS = ("Thank you for sharing that.", "Thanks, that helps me personalise things for you.",
         "Got it, thank you.")


async def handle_submission(sub: dict, message: str, session_id: str, conversation_id, *,
                            writer=None) -> tuple[str, list[dict]]:
    """(reply text, cards) for a form choice: select (with state_code), later or change."""
    from app.services import card_service

    choice = (sub or {}).get("choice")
    profile = await memory.get_profile(session_id)
    conv_state = await memory.get_conversation_state(session_id, conversation_id)
    history = await memory.get_history(session_id, conversation_id)
    hs = _state(conv_state)

    if choice == "later":
        hs.update(form_open=False, form_shown=True)
        await _set_state(session_id, conversation_id, hs)
        if not profile.get("home_state"):
            await memory.update_profile(session_id, state_form_declined=True)
        return ("No problem at all. I'm here whenever you'd like help with the hostel or anything else about "
                "SR University."), []

    if choice == "change":
        hs.update(form_open=True, form_shown=True)
        await _set_state(session_id, conversation_id, hs)
        return "Sure, choose your home state below.", [card_service.build_home_state_form(
            selected=profile.get("home_state"))]

    state = home_states.BY_CODE.get(str((sub or {}).get("state_code") or "").upper())
    if choice != "select" or state is None:
        hs.update(form_open=True, form_shown=True)
        await _set_state(session_id, conversation_id, hs)
        return "Please choose your home state from the list.", [card_service.build_home_state_form(
            problem="Please choose a state from the list.")]

    if profile.get("home_state") == state.name and hs.get("card_shown_for") == state.name:
        hs["form_open"] = False                      # a second tap / a resent form: nothing new to show
        await _set_state(session_id, conversation_id, hs)
        return f"You're all set: {state.name} is saved as your home state.", []

    profile = await save_home_state(session_id, state)
    hs.update(form_open=False, form_shown=True)
    ack = _ACKS[int(hashlib.sha256(session_id.encode()).hexdigest(), 16) % len(_ACKS)]
    card = await _home_away_card(state.name, message, session_id, conversation_id, hs, history=history,
                                 profile=profile, conv_state=conv_state, writer=writer)
    return ack, [card]


async def note_model_level(session_id: str, conversation_id, level: str, on_behalf_of_child: bool = False) -> None:
    """The model's reading of the student's hostel interest (tools.note_hostel_interest)."""
    conv_state = await memory.get_conversation_state(session_id, conversation_id)
    hs = _state(conv_state)
    hs["model_level"] = level
    if on_behalf_of_child:
        hs["parent"] = True
    await _set_state(session_id, conversation_id, hs)
