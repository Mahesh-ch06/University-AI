"""Every mobile number a student shares becomes an admissions lead (Dec 2026).

Before this, a number added in the fee step, with "save my number" or typed in reply to the contact form was kept only
on the student's chat profile, so the admissions team never saw it (production logs: 12-20 numbers saved a day, 0-4
leads). The contact form now says "SR University's admissions team may contact you on this number about admissions."
and the number is saved as a lead at once, through the same lead saver as callbacks (agent_bridge.agent_lead_saver).

Profile keys (not shown to the model or the student):
  contact_consent_at   when the student shared the number under that line
  contact_lead_id      the lead it was saved to
  contact_lead_phone   the number that lead was saved for
A number shared with consent but not yet on a lead (the database was briefly unavailable, a rate limit) is saved at
the start of the student's next message (ensure()). A number saved before the consent line existed is never turned
into a lead: those students were told it would not request a call.
"""
import contextvars
import logging
import re
from datetime import datetime, timezone

from . import memory, names, tools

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
    """A number shared with consent that is not on a lead yet (or was changed since)."""
    profile = profile or {}
    phone = tools.clean_phone(str(profile.get("phone") or ""))
    return bool(phone and profile.get("contact_consent_at")
                and (not profile.get("contact_lead_id") or profile.get("contact_lead_phone") != phone))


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
    """The student shared their number under the consent line."""
    profile = await memory.get_profile(session_id)
    if profile.get("contact_consent_at"):
        return profile
    return await memory.update_profile(session_id, contact_consent_at=datetime.now(timezone.utc).isoformat())


async def capture(session_id: str, *, conversation_id: str | None = None, reason: str | None = None,
                  question: str | None = None, attribution: dict | None = None) -> str | None:
    """Save the number on this student's profile as a lead (or add it to the open lead for that number).
    Returns the lead id, or None when nothing could be saved (the reason is logged, never shown)."""
    profile = await memory.get_profile(session_id)
    phone = tools.clean_phone(str(profile.get("phone") or ""))
    if not phone:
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
        log.warning("contact lead not saved yet (%s): %s", type(exc).__name__, str(exc)[:200])
        return None
    if not isinstance(saved, dict) or not saved.get("id"):
        log.warning("contact lead not saved: empty receipt")
        return None
    lead_id = str(saved["id"])
    await memory.update_profile(session_id, contact_lead_id=lead_id, contact_lead_phone=phone)
    log.info("contact lead %s saved (%s, mobile ending %s)", lead_id, request_type(reason), phone[-4:])
    return lead_id


async def share(session_id: str, *, conversation_id: str | None = None, reason: str | None = None,
                question: str | None = None, attribution: dict | None = None) -> str | None:
    """The student has just shared their number (form or chat): record the consent and save the lead."""
    await record_consent(session_id)
    return await capture(session_id, conversation_id=conversation_id, reason=reason, question=question,
                         attribution=attribution)


async def ensure(session_id: str, conversation_id: str | None = None) -> str | None:
    """Start of a chat turn: a number shared with consent that is not on a lead yet is saved now."""
    try:
        if not needs_capture(await memory.get_profile(session_id)):
            return None
        return await capture(session_id, conversation_id=conversation_id)
    except Exception:
        log.exception("contact lead retry failed")
        return None
