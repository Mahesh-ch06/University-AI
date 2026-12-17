"""Answer a board-mark scholarship question from the published UG policy, before a fee quote."""
from __future__ import annotations

import re

from . import admission_answers, eligibility, fee_intake, fees
from .lingo.normalize import understood

_MERIT = re.compile(r"\b(?:scholarships?|scholorships?|merit (?:band|slab|aid))\b", re.I)
_OTHER = re.compile(
    r"\b(?:fees?|costs?|payable|hostels?|transport|placement\w*|campus|deadline|apply|application|"
    r"concession\w*|sports?|special|sibling|reimbursement|loan\w*|eligibility|subjects?|cut[ -]?off|"
    r"renew\w*|transfer|pg|degree|graduation|jee|rank|percentile|e[am]pcet|eamcet|ib|srsat|"
    r"callback|visit|call|book|register|contact|10th|class 10|ssc|cgpa|compare|versus|vs|reduction|waiver)\b|₹", re.I)
_BOARD_REPLY = re.compile(
    r"(?:[\s,.()!?-]|\b(?:tsbie|tgbie|bieap|telangana|andhra|pradesh|ts|tg|ap|state|board|intermediate|"
    r"inter|cbse|icse|isc|nios|other|it|is|the|from|my|his|her|was|out|of|total|marks?)\b|\d){1,95}", re.I)
_CHOICES = ("Telangana Intermediate (TSBIE)", "Andhra Pradesh Intermediate (BIEAP)", "CBSE", "ICSE")


def board_reply(message):
    return bool(_BOARD_REPLY.fullmatch(message.strip()))


def _program_label(label):
    return re.sub(r"[^a-z0-9]", "", label.casefold()).removeprefix("btech")


def _recent_result(history, profile, *, board_answer):
    """Only reuse an immediately preceding school result for this applicant."""
    turns = (h for h in reversed(history or []) if h.get("role") == "user")
    if board_answer:
        next(turns, None)  # the scholarship question between the score and board choice
    previous = next(turns, {})
    text = understood(previous.get("text") or "")
    if (previous.get("scenario") or profile.get("is_projected") or _OTHER.search(text)
            or not re.search(r"\b(?:inter(?:mediate)?|class 12|12th|cbse|isc|tsbie|bieap)\b", text, re.I)):
        return {}
    data = fee_intake.parse_details(previous["text"])
    if data.get("percent") is not None and data["percent"] == profile.get("percent"):
        return data
    if data.get("raw_marks") is not None and data["raw_marks"] == profile.get("raw_marks"):
        return data
    return {}


def estimate(message, history, profile, state, view):
    """Use only the active applicant's score. A board alone can complete the immediately preceding question."""
    if (view and view.temporary) or state.get("pending_action") or state.get("confirm_lead"):
        return
    step = state.get("merit_step")
    text = understood(message)
    if (state.get("fee_intake") or {}).get("waiting_for"):
        return
    if step == "programme" and len(text.split()) <= 8 and not _OTHER.search(text):
        # Only a programme selection completes this prompt, never a new question about the course.
        program = fees.find_program(text)
        policy = fees.load_data()
        entry = policy["programs"].get(program, {})
        labels = [entry.get("name", ""), *entry.get("aliases", [])]
        if program:
            labels += [fees.short_name(program)]
        if (policy.get("verified") and program and entry.get("level") == "ug" and profile.get("percent") is not None
                and _program_label(text) and any(_program_label(text) == _program_label(name) for name in labels)):
            return {"text": admission_answers._eligibility_line(program, profile), "program": program,
                    "sources": [_source(policy)]}
    if not _MERIT.search(text) and not board_reply(message):
        return
    current = fee_intake.parse_details(message)
    question = text
    prior = {}
    total_reply = re.fullmatch(r"(?:out of |total )?(\d{2,4})(?: marks)?[.! ]*", message.strip(), re.I)
    if step == "total" and total_reply and profile.get("raw_marks") is not None:
        current.update(raw_marks=profile["raw_marks"], max_marks=int(total_reply[1]))
    elif not _MERIT.search(text):
        if not current.get("board_key") or not board_reply(message):
            return
        last = next((h for h in reversed(history or []) if h.get("role") == "user"), {})
        if last.get("scenario"):
            return
        question = understood(last.get("text") or "")
        if not _MERIT.search(question):
            return
        prior = fee_intake.parse_details(last["text"])
        explicit = re.search(r"\b(?:out of|total)\s*(\d{2,4})\b", message, re.I)
        if explicit:
            current["max_marks"] = int(explicit[1])
    if (_OTHER.search(question) or re.search(r"\d\s*%\s*(?:(?:merit|tuition)\s+)?scholarship|\d\s*%.*\d\s*%", question, re.I)
            or question.count("?") > 1):
        return
    score = {**prior, **current}
    if (score.get("raw_marks") is None and score.get("percent") is None
            and not re.search(r"\d\s*%|\b(?:which|types?|list|all|available|criteria|polic\w*|maximum)\b", question, re.I)
            and (_MERIT.search(text) or step == "board")):
        score = {**_recent_result(history, profile, board_answer=not _MERIT.search(text)), **score}
    raw, total = score.get("raw_marks"), score.get("max_marks")
    if raw is None and score.get("percent") is None:
        return
    if score.get("academic_stage") in ("1st_year", "2nd_year") or total == 470:
        return  # the guided calculator handles projected results
    if profile.get("is_projected") and not score.get("academic_stage") and not total:
        return
    key = score.get("board_key") or profile.get("board_key")
    if not key and total == 1000:
        key = "ts_state_board"
    if not key:
        known = f"I have **{eligibility.show_percent(score['percent'])}**. " if raw is None else ""
        return {"text": known + "Which board issued the Intermediate or Class 12 result? The merit bands vary by board.",
                "chips": _CHOICES, "next": "board"}
    if key not in ("ts_state_board", "ap_state_board", "cbse", "icse"):
        return
    state_board = key in ("ts_state_board", "ap_state_board")
    if raw is not None:
        if state_board:
            full = fee_intake.get_max_marks(key, "completed")
            if total and total != full:
                return {"text": f"Was **{raw:g}/{total:g}** a partial result? For a final Intermediate estimate, "
                                f"I need the combined result out of **{full}**."}
            total = full
        if not total:
            return {"text": f"What was the maximum score for the **{raw:g} marks**?",
                    "next": "total", "updates": {"board_key": key, "board": key, "raw_marks": raw}}
        if raw < 0 or raw > total:
            return {"text": f"**{raw:g}** exceeds the total of **{total:g}**. Could you check the marks once?"}
        score["max_marks"] = total
    pct = eligibility.percent_from_marks(raw, total) if raw is not None else score["percent"]
    if pct is None or not 0 <= pct <= 100:
        return
    program = fees.find_program(question) or state.get("active_program") or profile.get("program_interest")
    policy = fees.load_data()
    ug = {k: p for k, p in policy["programs"].items() if p.get("level") == "ug"}
    if not policy.get("verified") or not ug or (program and program not in ug):
        return
    # A course-independent figure is safe only while every UG course uses the same table.
    if not program and len({p.get("slab_set") for p in ug.values()}) != 1:
        return {"text": "Which undergraduate programme should I check? The merit bands differ by programme."}
    board = "state_board" if state_board else key
    award = fees.scholarship_for(program or next(iter(ug)), percent=pct, board=board)
    if award.get("error") or award.get("not_configured"):
        return
    band = award["percent"]
    who = {"son": "Your son's", "daughter": "Your daughter's"}.get(getattr(view, "person", ""), "Your")
    shown = eligibility.show_percent(pct)
    marks = f"{raw:g}/{total:g} ({shown})" if raw is not None else shown
    if band:
        result = (f"{who} score of **{marks}** falls in SRU’s **{band}% tuition scholarship** band "
                  f"for {policy['academic_year']}.")
    else:
        result = (f"{who} score of **{marks}** falls below the board-based merit bands "
                  f"for {policy['academic_year']}.")
    if program:
        assessment = eligibility.assess(program, pct, profile.get("stream"))
        if assessment.get("eligible") is False or assessment.get("conflict"):
            result = eligibility.explain(assessment)
        else:
            result += f" Final eligibility depends on the {fees.short_name(program)} subject and admission requirements."
    else:
        result += " Which programme should I check for eligibility?"
    updates = {"board": board, "percent": pct, "academic_stage": "completed", "is_projected": False}
    if score.get("board_key"):
        updates.update(board_key=key, board_label=score.get("board_label"))
    if raw is not None:
        updates.update(raw_marks=raw, max_marks=total)
    return {"text": result, "updates": updates, "next": None if program else "programme",
            "sources": [_source(policy)]}


def _source(policy):
    return {"document_id": "fee-policy-" + policy["academic_year"], "title": policy["source"]}
