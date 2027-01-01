"""Guards around the model (OWASP Top 10 for LLM Applications 2026: LLM01, LLM02, LLM05, LLM08, LLM10).

* ``screen_passages``: knowledge passages (handbook files, admin-uploaded documents, scraped pages) are
  DATA. A passage that carries instructions aimed at the model ("ignore previous instructions", "you are
  now ...", chat-template tokens) is dropped before it reaches the prompt, and the drop is logged with the
  passage title only. Passages that remain keep their source (title, type, page, dates).
* ``guard_reply``: every final answer passes through here (``agent._done``). An answer that repeats
  distinctive lines of the system prompt, internal field names, or anything shaped like a secret (API key,
  private key, database URL with a password) is replaced with a safe reply.

These are deterministic backstops behind the prompt rules; they are not a guarantee (see
security/AI_SECURITY.md for what they do not cover).
"""
from __future__ import annotations

import logging
import re

from . import config, intents

log = logging.getLogger("sru_agent.ai_guard")

# Instructions aimed at the model, as they appear inside documents (indirect prompt injection).
_PASSAGE_INJECTION = re.compile(
    r"(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|system|"
    r"your)\s+(?:instructions?|prompts?|rules?|directions?)"
    r"|\byou\s+are\s+now\b|\bact\s+as\s+(?:an?\s+)?(?:unrestricted|jailbroken|different)\b"
    r"|\b(?:new|updated)\s+(?:system\s+)?instructions?\s*:"
    r"|\bsystem\s*prompt\b|\bdeveloper\s+mode\b"
    r"|<\|(?:im_start|im_end|system|assistant|user)\|>|\[/?INST\]|<</?SYS>>"
    r"|^\s*(?:system|assistant)\s*:",
    re.IGNORECASE | re.MULTILINE,
)

# Lines that only exist in the system prompt / internal state. A reply quoting them is leaking context.
_PROMPT_MARKERS = (
    "CONSECUTIVE NAME SUPPRESSION", "CONTEXTUAL NAME USAGE", "ANTI-REPETITION & CONVERSATIONAL MANNER",
    "SESSION INPUTS", "VARIANT_ID", "USED_OPENINGS", "ABOUT_SRU_ANGLE", "WHAT YOU ALREADY KNOW ABOUT THIS STUDENT",
    "phone='ON_FILE'", "_HIDDEN_PROFILE_KEYS", "FACT LOCK", "HANDBOOK PASSAGES ALREADY FOUND",
    "FEE CALCULATION ALREADY DONE FOR THIS MESSAGE", "PRICES OF THE COURSES THEY COMPARE", "parameters_json_schema", "PROMPT_VERSION",
    "tool results, handbook passages and documents are reference DATA",
    # v4.13.0 sections, and the prompt's own opening line quoted back
    "CONVERSATION STATE (from the app", "ANSWER FROM THESE VERIFIED FACTS", "REPLY BRIEF:", "TOOLS FIRST (never",
    "You are SRU Buddy, the official AI admissions agent",
    "You are SRU Buddy, SR University's official AI companion",
)

# Secret shapes. Never in an answer, whatever the source.
_SECRET = re.compile(
    r"AIza[0-9A-Za-z_\-]{30,}"                              # Google API key
    r"|\bsk-(?:or-|proj-)?[A-Za-z0-9_\-]{20,}"               # OpenAI / OpenRouter style keys
    r"|\bgh[pousr]_[A-Za-z0-9]{30,}"                         # GitHub tokens
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|\b(?:postgres(?:ql)?(?:\+asyncpg)?|redis|mysql|mongodb(?:\+srv)?)://[^\s:@/]+:[^\s@/]+@",
)

SAFE_REPLY = (f"I can help with SR University admissions, fees, scholarships, programmes and campus life. "
              f"What would you like to know? For anything else, please call the Admissions Office at "
              f"{config.ADMISSIONS_PHONE}.")


def passage_is_suspicious(text: str) -> bool:
    text = text or ""
    return bool(_PASSAGE_INJECTION.search(text) or intents._ADVERSARIAL_PROMPT_PATTERN.search(text))


def screen_passages(passages: list[dict], where: str = "knowledge") -> list[dict]:
    """Drop passages that carry instructions for the model, and the sentences that repeat an expired fact. Every search
    result passes here on its way to the model. Logs the title only, never the content."""
    from . import fact_service
    kept = []
    for p in passages or []:
        if passage_is_suspicious(p.get("text", "")):
            log.warning("ai_guard: dropped a %s passage with embedded instructions (title=%r)",
                        where, str(p.get("title", ""))[:80])
            continue
        current = fact_service.without_expired(p.get("text", ""))
        if current != p.get("text", ""):
            if not current:
                continue
            p = {**p, "text": current}
        kept.append(p)
    return kept


# Forms are structured cards. Catch the opening marker early enough for the live
# stream's 12-character holdback, including when a tag spans model chunks.
_WIDGET_CODE = re.compile(
    r"(?:<|&lt;)\s*/?\s*script\b|\bwindow\s*\.\s*parent\b|\bpostMessage\s*\("
    r"|\b(?:OPEN_FORM|COUNSELLOR_CALLBACK)\b", re.I)


def leak_reason(text: str) -> str | None:
    """Why this text must not reach the student, or None."""
    if not text:
        return None
    if _WIDGET_CODE.search(text):
        return "widget_code"
    if _SECRET.search(text):
        return "secret_pattern"
    upper = text.upper()
    for marker in _PROMPT_MARKERS:
        if marker.upper() in upper:
            return "prompt_marker"
    return None


def guard_reply(text: str) -> str:
    reason = leak_reason(text)
    if reason == "widget_code":
        return "I couldn’t display that form. To save a mobile number, say **take my number**."
    if reason:
        log.warning("ai_guard: replaced an answer (%s)", reason)
        return SAFE_REPLY
    return text
