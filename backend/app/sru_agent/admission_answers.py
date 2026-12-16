"""Combine dependent admission questions using a single applicant and fee snapshot.

Only fully supported requests take this path. An open-ended question goes to the existing
model with its search and tools. Nothing here books a visit or submits an application.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from . import eligibility, fee_coordinator, fee_journey, fees, tools
from .lingo.normalize import understood

_MONEY = re.compile(r"\b(?:fees?|tuition|scholarships?|cost|payable|payment schedule|pay|waiver)\b", re.I)
_ELIG = re.compile(r"\b(?:eligib\w*|qualif\w*|can (?:i|he|she|they|we) (?:get|join|apply|study)|admissible)\b", re.I)
_ROOM = re.compile(r"\b(?:hostels?|accommodation|room|sharing)\b", re.I)
_SHARING = re.compile(r"\b(?:[234]\s*[- ]?(?:shar|bed|person|member|seat)|(?:double|twin|triple)\s*(?:shar|room|bed|occupancy))", re.I)
_VISIT = re.compile(r"\b(?:visit(?:ing)?|campus tour)\b", re.I)
_RECALL = re.compile(r"\b(?:again|previous|last|earlier|original|recalculate|back to|continue|resume|malli|phir|dobara|punha)\b", re.I)
_FULL = re.compile(r"\b(?:full|complete|entire|detailed|all charges|breakdown|including|include)\b", re.I)
_UNRELATED = re.compile(
    r"\b(?:where|why|placements?|visa|international|iep|compar\w*|or|vs|transport|bus|loan|"
    r"refund\w*|discount|concession\w*|apply now|application|register|call|callback|book|reserve|"
    r"safety|safe|gym|available rooms|food|mess|wifi|wi-fi|curfew|deadline|documents?|labs?|courses|"
    r"ranking|assistance|facilities|speciali[sz]ation|how does|what happens|if not|what else)\b", re.I)


def _room_lines(text: str) -> str:
    prices = fees.hostel_per_year()
    prefix = "non_ac_" if re.search(r"non[ -]?ac\b", text, re.I) else "ac_" if re.search(r"\bac\b|a/c", text, re.I) else ""
    keys = [k for k in prices if k.startswith(prefix)]
    if _SHARING.search(text):
        keys = [k for k in keys if k.endswith("_" + fees.room_sharing(text))]
    if not keys:
        return "That room type isn't listed on the fee card."
    amounts = ", ".join(f"{fees.HOSTEL_LABELS[k]} {fees.inr(prices[k])}" for k in keys)
    extras = sorted({sum(int(a) for _, _, a in fees.hostel_one_time_charges(k)) for k in keys})
    return f"**Hostel per year** — {amounts}. One-time charges add {'–'.join(map(fees.inr, extras))}."


def _visit_line(text: str) -> str:
    when = tools.resolve_campus_visit_date(text, today=datetime.now(ZoneInfo("Asia/Kolkata")).date())
    if when["date"] and not when["is_valid"]:
        return str(when["reason"])
    day = when["date"].strftime("%A, %d %B %Y") if when["date"] else "your preferred date"
    return f"For a campus visit on **{day}**, confirm availability before travelling by calling {tools.campus_visit_contacts()['phone']}."


def _eligibility_line(program: str, profile: dict) -> str:
    pg = fees.is_pg_program(program)
    percent = fees.pg_degree_percent(profile) if pg else profile.get("percent")
    result = eligibility.assess(program, percent, profile.get("stream"))
    if result["status"] == eligibility.NEED_MARKS:
        return eligibility.rule_text(program)
    if result.get("eligible") is False or result.get("conflict") or pg:
        return eligibility.explain(result)
    minimum = eligibility.show_percent(result["ceiling"])
    label = fees.short_name(program)
    if result.get("needs_stream"):
        return (f"{result['percent_text']} meets the **{minimum}** marks requirement for {label}. "
                f"Eligibility also depends on {result['stream_requirement']['label']}.")
    return (f"{result['percent_text']} meets the **{minimum}** marks requirement for {label}. "
            "Admission still depends on document checks and seat availability.")


def _quote_state(state, program):
    current = state.get("fee_eval") or {}
    if current.get("program") == program:
        return copy.deepcopy(current)
    previous = state.get("last_fee_args") or {}
    if previous.get("program") != program:
        previous = {}
    return fee_journey.new_state(program, scholarship="yes", hostel=previous.get("hostel"),
                                 transport=previous.get("transport"))


def resolve(message, profile, state, view):
    """A personal fee replay, a temporary calculation, or several linked questions."""
    text = understood(message)
    if state.get("pending_action") or state.get("confirm_lead") or _UNRELATED.search(text):
        return None
    family = bool(view and view.person != "self")
    hypothetical = bool(view and view.scenario)
    program = (view.named if view else None) or state.get("active_program") or profile.get("program_interest")
    if not program or program not in fees.load_data()["programs"]:
        return None
    money, elig = bool(_MONEY.search(text)), bool(_ELIG.search(text))
    room, visit = bool(_ROOM.search(text)), bool(_VISIT.search(text))
    recall = bool(_RECALL.search(text))
    marks = fee_journey.has_marks(profile, program)
    if recall and not (elig or room or visit or hypothetical) and fee_coordinator.is_active_fee_step(state):
        step = fee_coordinator.open_step(profile, state)
        if step:
            if step.get("fee_state"):
                step["state"] = step.pop("fee_state")
            return step
    if view and view.aside:
        return None
    # A clear change updates the existing estimate for this person, even without repeating "fee".
    remove = bool(fee_journey._REMOVE_HOSTEL.search(text))
    requested_room = fee_journey._read_hostel(text) if _SHARING.search(text) else None
    preference = bool((remove or requested_room) and re.search(
        r"\b(?:choose|want|wants|prefer|prefers|switch|change|make|add|remove|drop|instead|will be|now|include)\b", text, re.I))
    update = bool(preference and marks and state.get("fee_eval") and not elig and not visit)
    if not update and not money and not (hypothetical and not elig and marks and re.search(r"%|rank|marks?", text, re.I)):
        if not (recall and state.get("fee_eval") and not (elig or visit or room)):
            return None
    combined = money and (elig or (room and visit)) and (marks or family)
    if not (update or hypothetical or combined or (recall and marks) or (family and marks and money)):
        return None
    if not marks or (room and not (update or combined or _FULL.search(text) or hypothetical or "tuition" in text.lower())):
        return None
    if re.search(r"\b(?:scholarship details|how (?:was|is)|standard fee|without scholarship|before scholarship)\b", text, re.I):
        return None
    if not fees.is_pg_program(program) and not profile.get("board") and profile.get("percent") is not None:
        # Board thresholds differ. Never silently pick the larger or smaller scholarship.
        if not profile.get("eapcet_rank") and not profile.get("jee_percentile"):
            return None
    quote = _quote_state(state, program)
    if hypothetical and marks:
        quote["scholarship"] = "yes"
    if requested_room:
        quote["hostel"] = requested_room
        quote["transport"] = False
    elif remove:
        quote["hostel"] = "none"
    wants_all = bool(_FULL.search(text) or fee_journey._BREAKDOWN_Q.search(text))
    needs_room = room and wants_all and not remove and not requested_room and (
        quote.get("hostel") in (None, "none") or _SHARING.search(text)
        or (re.search(r"\bac\b", text, re.I) and not str(quote.get("hostel")).startswith(
            "non_ac_" if re.search(r"non[ -]?ac", text, re.I) else "ac_")))
    stage = 3 if wants_all and not needs_room else 2 if fee_journey._TOTAL_Q.search(text) else 1
    if update and not money:
        stage = quote.get("fee_stage") or 1
    result = fee_journey.final(quote, profile, stage=stage)
    parts = []
    if elig and result["kind"] == "final":
        parts.append(_eligibility_line(program, profile))
    if result["kind"] == "final":
        d = result["cards"][0]["data"]
        title = fees.short_name(program)
        if hypothetical:
            title = "What-if estimate for " + title
            result["chips"] = []
        parts.append(f"**{title}** — " + result["text"])
        if stage == 1 and d["scholarship"]["status"] == "applied":
            parts.append(f"That's **{d['scholarship']['amount']}** off first-year tuition.")
    else:
        parts.append(result["text"])
    if hypothetical and profile.get("jee_rank") and result["kind"] == "final":
        parts.extend(flag for flag in d.get("flags", []) if "JEE Main rank" in flag)
    if update and not hypothetical and result["kind"] == "final":
        parts.append("I've removed the hostel charges." if remove else
                     f"I've included {fees.HOSTEL_LABELS[requested_room]} in the fee plan.")
    if room and not remove and (stage != 3 or result["kind"] != "final"):
        parts.append(_room_lines(text))
    if visit:
        parts.append(_visit_line(text))
    if needs_room and result["kind"] == "final":
        parts.append("Which room should I include in the total?")
        prefix = "non-ac" if re.search(r"non[ -]?ac", text, re.I) else "ac" if re.search(r"\bac\b", text, re.I) else ""
        result["chips"] = [c for c in fee_journey._hostel_chips() if c.lower().startswith(prefix)]
        quote.update(awaiting="hostel", chart_wanted=True, asked_text=parts[-1])
    elif elig and result["kind"] == "final" and not profile.get("stream") and eligibility.stream_requirement(program).get("any_of"):
        parts.append("Which subjects did they take in Class 12?" if family else "Which subjects did you take in Class 12?")
    if hypothetical:
        result["chips"] = []  # the next button must never silently modify the real plan
    result["text"] = "\n\n".join(parts)
    return result
