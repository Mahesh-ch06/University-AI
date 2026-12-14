"""Details are asked for in forms only (Dec 2026).

The student's name, mobile number, marks, rank and board are never asked for in plain text: the reply says
"in the form below" and the matching form card is attached. This module is the one place that decides which
form goes with a reply, for replies the code writes and for the model's replies (a safety net, so a model
reply that still asks in text gets the form under it).

Cards:
- ``contact_details_form``: name and/or 10-digit mobile. The chat shows its contact form; a browser that
  already holds the details sends them again by itself and repeats the question once (docs/85).

When (Dec 2026, owner's rule, docs/85): the first questions are answered without any details. The chat asks the
name itself after a couple of answers ("What can I call you?"). The mobile number is asked only when the student
asks about fees, scholarships or concessions: **no fee details are given without a mobile number on file**
(``needs_phone`` here; the tools and the final cards check it again in ``tools.run_tool`` and ``agent.run_agent``).
- ``counsellor_board_selection`` / ``counsellor_marks_input``: the existing academic step cards.
"""
from __future__ import annotations

import re

CONTACT_CARD = "contact_details_form"

# A reply asking the student to type their name or number ("please share your full name and mobile number").
_ASKS_CONTACT = re.compile(
    r"\b(?:share|send|tell\s+me|give\s+me|provide|type|enter|need|may\s+i\s+have|what\s+is|what's)\b[^.?!\n]{0,60}"
    r"\b(?:full\s+name|your\s+name|mobile(?:\s+number)?|phone(?:\s+number)?|contact\s+number|whatsapp\s+number"
    r"|10-digit)\b",
    re.I,
)
# A reply asking which board ("Share your board name and percentage").
_ASKS_BOARD = re.compile(
    r"\bwhich\s+board\b|\b(?:share|send|tell\s+me|give\s+me|provide|enter|type)\b[^.?!\n]{0,40}\bboard\b", re.I)
# A reply asking for marks, a percentage or an entrance rank ("EAPCET rank or intermediate percentage").
_ASKS_SCORE = re.compile(
    r"\b(?:what|which|share|send|tell\s+me|give\s+me|provide|enter|type|need)\b[^.?!\n]{0,70}"
    r"\b(?:marks|percentage|score|aggregate|rank|percentile|cgpa|gpa)\b",
    re.I,
)
_ACADEMIC_CARDS = {"counsellor_marks_input", "counsellor_board_selection", "academic_details_form",
                   "fee_scholarship_form", "counsellor_stage_selection"}


# A question about fees, scholarships or concessions (English, Roman Telugu / Hindi / Tamil, native scripts).
_FEE_WORDS = re.compile(
    r"\b(?:fees?|fess|feez|tuition|cost(?:s|ing)?|costly|expensive|cheap(?:er|est)?|afford\w*|budget|price|"
    r"charges?|payable|payment|instal+ments?|scholar\s*ships?|concessions?|waiver|discount|"
    r"special\s+consideration|kharch\w*|karch\w*|kattal\w*|kattanam|dabbu\w*|paisa|paise|shulk\w*)\b"
    r"|₹|ఫీ[జస]|శుల్క|ఖర్చ|స్కాలర్|రాయితీ|शुल्क|फ़ीस|फीस|छात्रवृत्ति|खर्च|கட்டண|உதவித்தொகை|ಶುಲ್ಕ|ഫീസ്",
    re.I)
# "How much / entha / kitna" is a fee question unless it is about a package, marks, seats or time.
_HOW_MUCH = re.compile(r"\b(?:how\s+much|enta|entha|kitn[aie]|evlo|evvalavu)\b", re.I)
_NOT_MONEY = re.compile(
    r"\b(?:packages?|salary|salaries|ctc|lpa|stipend|placements?|marks?|percent\w*|rank|cut\s*off|seats?|"
    r"time|days?|hours?|years?|acres?|area|distance|far|km|students?|courses?|branch\w*|programs?|programmes?|"
    r"mandi|people|members?|clubs?|faculty|teachers?|labs?|buses|floors?|blocks?)\b", re.I)


def needs_phone(message: str) -> bool:
    """A question about fees, scholarships or concessions: answered only once a mobile number is on file."""
    text = message or ""
    if _FEE_WORDS.search(text):
        return True
    return bool(_HOW_MUCH.search(text)) and not _NOT_MONEY.search(text)


def fee_phone_text(profile: dict | None, bad_digits: int = 0) -> str:
    """What the reply says above the contact form when a fee question needs the mobile number."""
    profile = profile or {}
    has_name = len(str(profile.get("name") or "").strip()) >= 2
    if bad_digits:
        return (f"That number has {bad_digits} digits, so it doesn't look like a mobile number. Please enter your "
                f"10-digit mobile number{'' if has_name else ' and your name'} in the form below, and I'll share "
                "the fee details right after.")
    if not has_name:
        return ("Happy to help with the fees! Please add your name and 10-digit mobile number in the form below, "
                "and I'll share the fee details right after.")
    return "Happy to help with the fees! Please add your 10-digit mobile number in the form below, and I'll share " \
           "the fee details right after."


def is_fee_card(card) -> bool:
    """A card that shows fee amounts (not a form that asks for details)."""
    kind = str(card.get("type") or "") if isinstance(card, dict) else ""
    return "fee" in kind and "form" not in kind and kind != CONTACT_CARD


def contact_form_card(profile: dict | None = None, *, reason: str = "question") -> dict:
    """The contact form card, naming only what is still missing."""
    profile = profile or {}
    digits = re.sub(r"\D", "", str(profile.get("phone") or ""))
    missing = [k for k, ok in (("name", len(str(profile.get("name") or "").strip()) >= 2),
                               ("phone", len(digits) >= 10)) if not ok] or ["name", "phone"]
    return {"type": CONTACT_CARD, "missing": missing, "reason": reason}


def contact_gate_text(profile: dict | None, bad_digits: int = 0, pending: bool = False) -> str:
    """What the gate says above the contact form: what is missing, and that the answer follows."""
    profile = profile or {}
    has_name = len(str(profile.get("name") or "").strip()) >= 2
    has_phone = len(re.sub(r"\D", "", str(profile.get("phone") or ""))) >= 10
    after = " I'll answer your question right after." if pending else ""
    if bad_digits and not has_phone:
        return (f"That number has {bad_digits} digits, so it doesn't look like a mobile number. Please enter your "
                f"10-digit mobile number{'' if has_name else ' and your full name'} in the form below." + after)
    if not has_name and not has_phone:
        return ("Before I can help, please fill in your full name and 10-digit mobile number in the form below, and "
                "I'll take it from there.")
    if not has_name:
        return "Please add your full name in the form below, and I'll take care of that right away."
    return "Please add your 10-digit mobile number in the form below, and I'll take care of that right away."


def asks_contact(text: str) -> bool:
    return bool(_ASKS_CONTACT.search(text or ""))


def forms_for_reply(text: str, cards: list, profile: dict | None = None) -> list:
    """The form cards a reply needs because it asks for details: contact, board, marks/rank.

    Only what is still unknown is asked; nothing is added when a matching card is already there."""
    profile = profile or {}
    out = list(cards or [])
    types = {c.get("type") for c in out if isinstance(c, dict)}
    name_ok = len(str(profile.get("name") or "").strip()) >= 2
    phone_ok = len(re.sub(r"\D", "", str(profile.get("phone") or ""))) >= 10
    if CONTACT_CARD not in types and asks_contact(text) and not (name_ok and phone_ok):
        out.append(contact_form_card(profile, reason="action"))
    if types & _ACADEMIC_CARDS:
        return out
    from app.services.card_service import build_counsellor_board_card

    from . import fee_intake
    has_score = profile.get("percent") is not None or profile.get("raw_marks") is not None
    if _ASKS_BOARD.search(text or "") and not profile.get("board_key") and not profile.get("board"):
        card = build_counsellor_board_card()
        card.update(title="Which board did you study under?", subtitle=None, step_label="Your board")
        out.append(card)
        return out   # one form at a time: the marks follow the board
    if _ASKS_SCORE.search(text or "") and not has_score:
        b_key = profile.get("board_key")
        max_m = fee_intake.get_max_marks(b_key, profile.get("academic_stage") or "completed") if b_key else None
        card = {"type": "counsellor_marks_input", "title": "Enter your marks", "max_marks": max_m,
                "step_label": "Your marks",
                "hint": "Enter your Intermediate marks or percentage. An entrance rank can be added after."}
        if b_key:
            card["board_key"] = b_key
        out.append(card)
    return out
