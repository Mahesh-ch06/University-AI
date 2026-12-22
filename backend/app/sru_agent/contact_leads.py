"""Contact leads require a deliberate opt-in for the submitted number.

The private contact_lead_phone binds pending consent to that number even if
persistence failed. A saved contact_lead_id marks successful delivery.
"""
import contextvars
import logging
import re
from datetime import datetime, timezone

from . import intents, memory, names, tools

log = logging.getLogger(__name__)

# exactly as the forms show it (ChatLeadForm, the fee calculator)
CONSENT_TEXT = "SR University’s admissions team may contact you on this number about admissions."
# Why the number was shared -> the lead's request type (lead_service.CONTACT_TYPES)
REQUEST_TYPES = {"fee": "fee_enquiry", "fee_calculator": "fee_enquiry", "scholarship": "fee_enquiry",
                 "profile_phone": "mobile_shared"}
DEFAULT_REQUEST_TYPE = "conversational_lead"
PROFILE_KEYS = ("contact_consent_at", "contact_lead_id", "contact_lead_phone")

# Where the student is in this chat turn (the page, campaign tags), sent by the browser with the message.
_ATTRIBUTION: contextvars.ContextVar = contextvars.ContextVar("lead_attribution", default=None)


def request_type(reason: str | None) -> str:
    return REQUEST_TYPES.get(reason or "", DEFAULT_REQUEST_TYPE)


def set_turn_attribution(attribution: dict | None) -> None:
    _ATTRIBUTION.set(dict(attribution) if attribution else None)


def turn_attribution() -> dict | None:
    return _ATTRIBUTION.get()


def needs_capture(profile: dict | None) -> bool:
    """Retry only the actual number the student agreed to share."""
    profile = profile or {}
    phone = tools.clean_phone(str(profile.get("phone") or ""))
    return bool(phone and profile.get("contact_consent_at")
                and profile.get("contact_lead_phone") == phone and not profile.get("contact_lead_id"))


def _question(text: str | None) -> str | None:
    """The student's question without their number in it, for staff (None when nothing else was said)."""
    if not text:
        return None
    cleaned = tools._PHONE_IN_TEXT.sub(" ", str(text))
    cleaned = " ".join(cleaned.split())[:500]
    rest = _NUMBER_WORDS.sub(" ", cleaned)
    return cleaned if len(re.findall(r"[^\W\d_]{2,}", rest)) >= 2 else None


# "my number is", "here is my mobile", "call me on": words about the number itself, not a question
_NUMBER_WORDS = re.compile(r"\b(?:(?:here\s+is|this\s+is|it\s+is|it's|my|mobile|phone|contact|whatsapp|cell|"
                           r"number|no|num|is|call|me|on|at|please|pls|plz|sir|madam|ok|okay)\b[\s.,:-]*)+", re.I)


async def record_consent(session_id: str) -> dict:
    """Bind the opt-in to the exact number, including while delivery is pending."""
    profile = await memory.get_profile(session_id)
    phone = tools.clean_phone(profile.get("phone") or "")
    if not phone:
        return profile
    if phone != profile.get("contact_lead_phone") and profile.get("contact_lead_id"):
        await memory.remove_profile_keys(session_id, "contact_lead_id")
    return await memory.update_profile(session_id, contact_lead_phone=phone,
                                       contact_consent_at=datetime.now(timezone.utc).isoformat())


def recent_receipt(profile: dict) -> str | None:
    """A double tap or an immediate retry after a lost response needs only the receipt."""
    if not profile.get("contact_lead_id") or profile.get("phone") != profile.get("contact_lead_phone"):
        return None
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(profile["contact_consent_at"])
    except (KeyError, ValueError, TypeError):
        return None
    return profile["contact_lead_id"] if 0 <= age.total_seconds() <= 30 else None


async def capture(session_id: str, *, conversation_id: str | None = None, reason: str | None = None,
                  question: str | None = None, attribution: dict | None = None) -> str | None:
    """Save the number on this student's profile as a lead (or add it to the open lead for that number).
    Returns the lead id, or None when nothing could be saved (the reason is logged, never shown)."""
    profile = await memory.get_profile(session_id)
    phone = tools.clean_phone(str(profile.get("phone") or ""))
    if not phone or not profile.get("contact_consent_at") or profile.get("contact_lead_phone") != phone:
        return None
    raw_name = str(profile.get("name") or "").strip()
    name = names.storable(raw_name) if raw_name and not tools.is_placeholder_name(raw_name) else None
    lead = {
        "name": name, "phone": phone,
        "program_interest": profile.get("program_interest"),
        "score": tools._score_text(profile),
        "exam_type": profile.get("board"),
        "source": "chat_inquiry",
        "conversation_id": conversation_id,
        "metadata": {"request_type": request_type(reason), "consent": True, "consent_text": CONSENT_TEXT,
                     # which form or step the number came from (Admin > Leads shows it)
                     "contact_form": reason or "chat",
                     "is_parent": profile.get("is_parent"), "pending_question": _question(question)},
        # the conversation is linked only if it is this student's own (agent_bridge checks)
        "session_id_check": session_id,
        **tools.profile_lead_fields(profile),
    }
    where = attribution or turn_attribution()
    if where:
        lead["attribution"] = where
    try:
        saved = await (tools._lead_saver or tools._default_lead_saver)(lead)
    except Exception as exc:
        # kept on the profile with the consent, so the next message saves it (ensure())
        log.warning("contact lead not saved yet (%s)", type(exc).__name__)
        return None
    if not isinstance(saved, dict) or not saved.get("id") or saved.get("status") in ("failed", "error", "rejected"):
        log.warning("contact lead not saved: empty receipt")
        return None
    lead_id = str(saved["id"])
    await memory.update_profile(session_id, contact_lead_id=lead_id, contact_lead_phone=phone)
    log.info("contact lead saved (%s)", request_type(reason))
    return lead_id


async def share(session_id: str, *, conversation_id: str | None = None, reason: str | None = None,
                question: str | None = None, attribution: dict | None = None) -> str | None:
    """Record an explicit opt-in and attempt delivery."""
    await record_consent(session_id)
    return await capture(session_id, conversation_id=conversation_id, reason=reason, question=question,
                         attribution=attribution)


async def ensure(session_id: str, conversation_id: str | None = None, *, message: str = "") -> str | None:
    """Start of a chat turn: a number shared with consent that is not on a lead yet is saved now."""
    try:
        if not needs_capture(await memory.get_profile(session_id)):
            return None
        if intents.is_cancel_contact(message, has_open_request=True):
            await memory.remove_profile_keys(session_id, "contact_consent_at", "contact_lead_phone")
            return None
        return await capture(session_id, conversation_id=conversation_id)
    except Exception as exc:
        log.warning("contact lead retry failed (%s)", type(exc).__name__)
        return None
