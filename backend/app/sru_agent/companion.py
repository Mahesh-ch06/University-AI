"""Delivery rules shared by generated and source-written answers, before translation and history."""
from __future__ import annotations

import re

from . import names

# Keep student input out of templates. The only identifier used to address a visitor
# is a validated first name. A parent's saved contact is never the applicant's name.
def first_name(profile: dict, history: list) -> str | None:
    if profile.get("address_by_name") is False:
        return None
    valid = names.usable(profile.get("name"))
    if not valid:
        return None
    first = valid.split()[0]
    if len(first) < 2 or "." in first:
        return None
    for line in recent(history):
        if re.search(rf"(?<!\w){re.escape(first)}(?!\w)", line, re.I):
            return None
    return first[0].upper() + first[1:]


def recent(history: list) -> list[str]:
    return [item.get("text") or "" for item in history or [] if item.get("role") in ("model", "assistant")][-2:]


def address(line: str, name: str | None) -> str:
    """Only for a personal milestone, never an automatic greeting on every answer."""
    if not name or not line or re.search(rf"(?<!\w){re.escape(name)}(?!\w)", line, re.I):
        return line
    if re.match(r"^(?:With|Your|Based|For|You|The|This|At|That|Using|From|Let)\b", line):
        line = line[:1].lower() + line[1:]
    return f"{name}, {line}"


# These are optional invitations only. A short answer that IS a question, the
# requested information, and questions needed to complete a form are untouched.
_INVITE = re.compile(r"(?:would you like|do you want|shall (?:i|we)|want (?:me )?to|"
                     r"which (?:would|one)|what would you like|are you interested in)\b", re.I)
_FILLER = re.compile(r"^(?:(?:that[’']?s a |what a )?(?:great|excellent|fantastic|wonderful|good) question[!.]+|"
                     r"(?:certainly|absolutely|of course|sure)[!.]+)\s+", re.I)
_GENERIC = re.compile(r"(?:would you like (?:to (?:know|learn) more|more (?:details|information))|"
                      r"(?:is there )?anything else(?: i can help (?:you )?with| you[’']d like to know)?|"
                      r"(?:do you have )?any (?:more |other )?questions|what (?:else )?would you like to know next)\?", re.I)
_TAIL = re.compile(r"(?<=[.!?।。])\s+|\n\s*\n")


def shape(text: str, history: list, *, program: str | None = None, board_known: bool = False,
          name: str | None = None, english: bool = True, shown: str = "") -> str:
    """Remove dead ends and split off an actionable next step without changing streamed claims."""
    if not text:
        return text
    previous = recent(history)
    result = text
    if english:
        result = _FILLER.sub("", result, count=1) or text
        # Even if a model ignores the frequency instruction, drop only the vocative.
        if name and any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", h, re.I) for h in previous):
            body = re.sub(rf"^(?:(?:okay|sure|absolutely)[, ]+)?(?:\*\*)?{re.escape(name)}(?:\*\*)?,\s+",
                          "", result, count=1, flags=re.I)
            if body and body != result:
                result = body[:1].upper() + body[1:]
    if result.endswith(("?", "？", "؟")):
        question = _TAIL.split(result)[-1]
        body = result[:-len(question)].rstrip()
        if body and len(question) < 220 and not re.search(r"[₹%\d]|https?://", question):
            invite = _INVITE.match(question)
            repeated = any(h.rstrip().casefold().endswith(question.casefold()) for h in previous)
            redundant = english and (
                (program and re.fullmatch(r"(?:which|what) (?:branch|course|programme|program) "
                                          r"(?:are you (?:interested in|considering)|do you prefer)\?", question, re.I))
                or (board_known and re.fullmatch(r"which board (?:did you study under|are you from)\?", question, re.I)))
            if (english and _GENERIC.fullmatch(question)) or redundant or (repeated and (invite or not english)):
                result = body
            elif invite and "\n" not in question and not body.endswith("|"):
                result = f"{body}\n\n{question}"
    return result if result.startswith(shown) else text
