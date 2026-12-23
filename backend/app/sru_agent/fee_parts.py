"""Which part of the fee a question asks about (Dec 2026).

"What will be the academic tuition fee?" asks for the tuition, not the first-year total with its semester
breakdown. When a fee question names exactly one part (tuition, a semester, hostel, bus, application,
enrolment or exam fee) and nothing that asks for the whole fee (total, structure, breakdown, "include"...),
the reply answers only that part. The full fee card is not shown under it, and the card itself is unchanged
for full fee questions.
"""
from __future__ import annotations

import re

_FEE_WORD = re.compile(r"\b(?:fees?|cost|charges?|tuition|tution|tuiton|amount|price|pay|payable)\b", re.I)
# Words that ask for the whole fee ("cse fee with ac hostel"), or for what the fee card itself works out
# (scholarship / concession from the marks).
_WHOLE = re.compile(
    r"\b(?:total|complete|full|overall|entire|whole|structure|breakdown|break-?up|all\s+(?:the\s+)?(?:fees?|charges)"
    r"|4[- ]?years?|four[- ]years?|everything|includ\w*|plus|along\s+with|combine\w*|together"
    r"|with\s+(?:[\w-]+\s+){0,2}(?:hostel|bus|transport)|marks|percent\w*|percentile|rank"
    r"|scholarships?|concessions?|discounts?|waivers?|after\s+(?:my\s+)?(?:marks|scholarship)|net)\b",
    re.I)
_PARTS = (
    ("application", re.compile(r"\bapplication\s+(?:fee|cost|charge)", re.I)),
    ("enrollment", re.compile(r"\b(?:enrol(?:l)?ment|admission|registration)\s+(?:fee|charge)", re.I)),
    ("exam", re.compile(r"\bexam(?:ination)?\s+(?:fee|charge)", re.I)),
    ("hostel", re.compile(r"\b(?:hostel|hostal|mess|room)\b", re.I)),
    ("bus", re.compile(r"\b(?:bus|transport)\b", re.I)),
    ("semester", re.compile(r"\b(?:1st|first|2nd|second|one|per|each|every|a|this|next)\s+sem(?:ester)?\b"
                            r"|\bsem(?:ester)?\s+(?:fee|fees|cost|payable)\b", re.I)),
    ("tuition", re.compile(r"\b(?:tuition|tution|tuiton|academic\s+fees?)\b", re.I)),
)

_SCOPE = {
    "tuition": "the tuition fee (per year, and per semester if useful)",
    "semester": "the fee for a semester (what is payable in a semester)",
    "hostel": "the hostel charge",
    "bus": "the bus / transport charge",
    "application": "the application fee (the current fee card lists none: say so; the Admissions Office confirms)",
    "enrollment": "the one-time enrolment / admission fee",
    "exam": "the exam fee",
}


def part_asked(message: str | None) -> str | None:
    """The one part of the fee this question asks about, or None for a whole-fee (or non-fee) question."""
    text = message or ""
    if not _FEE_WORD.search(text) or _WHOLE.search(text):
        return None
    found = [name for name, pat in _PARTS if pat.search(text)]
    if set(found) == {"semester", "tuition"}:
        return "tuition"          # "tuition fee per semester" is the tuition
    return found[0] if len(found) == 1 else None


def confirmed(message: str | None) -> str | None:
    """A charge that is the same for every student, straight from the fee card, for when the model cannot reply."""
    from . import config, fees
    part = part_asked(message)
    if part == "hostel" and not re.search(r"\b(?:wi-?fi|food|facilit\w*|warden|rules?|timings?|why|refund\w*)\b", message or "", re.I):
        rooms = [f"- **{fees.HOSTEL_LABELS.get(k, k)}:** {fees.inr(v)} a year" for k, v in fees.hostel_per_year().items()]
        if rooms:
            meals = " The fee includes meals." if "meal" in str(fees.load_data()["hostel"].get("includes")) else ""
            return (f"These are the **hostel fees for {config.ADMISSION_YEAR}**, the same for boys and girls:\n\n"
                    + "\n".join(rooms) + f"\n\nHostel is optional.{meals} One-time hostel charges are separate.")
    if part == "bus" and (note := fees.load_data()["charges"].get("bus", {}).get("note")):
        return f"The university bus is separate from tuition. {note}"
    return None


def scope_note(part: str) -> str:
    """The note the model gets with the fee data when only one part was asked."""
    what = _SCOPE.get(part, "that part of the fee")
    return (f"The student asked only for {what}. Answer just that amount from this data, in one or two short "
            f"lines; do not give the first-year total, the semester-by-semester breakdown or any other charge. "
            f"Offer the full fee breakdown in one short question at the end.")
