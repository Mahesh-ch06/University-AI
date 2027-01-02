"""Answer a board-mark scholarship question from the published UG policy, before a fee quote."""
from __future__ import annotations

import re

from . import admission_answers, companion, eligibility, fee_intake, fee_journey, fees
from .lingo.normalize import understood

_MERIT = re.compile(r"\b(?:scholarships?|scholorships?|merit (?:band|slab|aid))\b", re.I)
_NET_TUITION = re.compile(r"\btuition\b.*\bafter\s+(?:(?:that|it)\b|(?:my |the |a )?(?:\d+(?:\.\d+)?\s*%\s*)?(?:merit |tuition )?scholarship\b)", re.I)
_FULL_COST = re.compile(r"how much (?:for|will i pay for) (?:all )?(?:4|four) years without (?:a |the )?hostel[?!. ]*", re.I)
_SCORE_RECALL = re.compile(
    r"(?:go back to my (?:actual|original) (?:score|marks)[., ]*what (?:was it|were they)|"
    r"what (?:was|were) my (?:actual |original )?(?:score|marks)(?: in intermediate)?|"
    r"what marks did i tell you i scored in intermediate\??(?: please give the marks and percentage you used)?)"
    r"[?!. ]*", re.I)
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


def _confirmed_result(profile):
    if profile.get("percent") is None or profile.get("is_projected"):
        return None
    raw, total = profile.get("raw_marks"), profile.get("max_marks")
    shown = eligibility.show_percent(profile["percent"])
    if raw and total and eligibility.percent_from_marks(raw, total) == profile["percent"]:
        return f"{raw:g}/{total:g} ({shown})"
    return shown


FEE_CHIP = "Show my first-year fee"
_FEE_REPLY = re.compile(
    r"(?:(?:yes|sure|ok(?:ay)?|go ahead)(?:[, ]+please)?|(?:show|calculate)(?: me)? (?:my |the )?(?:first[- ]year )?fees?|"
    r"(?:how much (?:do|will|would) i (?:pay|owe)|what(?:'s| is) (?:my|the) (?:annual )?fee)"
    r"(?: after (?:that|(?:my |the )?scholarship))?)[.!? ]*", re.I)
_DECLINE = re.compile(r"(?:no(?:,? thanks)?|not now|skip|later)[.!? ]*", re.I)
_PERSONAL = re.compile(r"\b(?:my|i|me|his|her|he|she|can i get|will i get)\b", re.I)


def _usable_result(profile, state):
    """Only reuse a completed, current undergraduate result, never a degree or projected score."""
    return (state.get("active_level") != "pg" and profile.get("academic_stage") == "completed"
            and profile.get("board_key") in {"cbse", "icse", "ts_state_board", "ap_state_board"}
            and _confirmed_result(profile) is not None and not any(profile.get(k) for k in
                ("jee_percentile", "jee_rank", "eapcet_rank", "ib_score", "degree_percent")))


def _offer(reply, program, profile, state, person):
    if (not program or not _usable_result(profile, state) or state.get("fee_eval")
            or state.get("offer") or state.get("selected_concession") or state.get("last_fee_args")
            or fees.is_pg_program(program)):
        return reply
    verdict = eligibility.assess(program, profile["percent"], profile.get("stream"))
    if verdict.get("eligible") is False or verdict.get("conflict"):
        return reply
    reply["text"] += "\n\nWould you like to see the first-year fee, including mandatory charges?"
    reply["chips"] = [FEE_CHIP, "Not now"]
    reply["next"] = {"kind": "first_year", "program": program, "person": person}
    return reply


def _fee_followup(step, text, profile, state, person):
    """A yes only accepts this specific, immediately preceding offer for this applicant."""
    program = step.get("program")
    if (step.get("kind") != "first_year" or person != step.get("person") or not program
            or program != state.get("active_program") or state.get("fee_eval") or state.get("offer")):
        return
    if _DECLINE.fullmatch(text):
        return {"text": "Of course. We can come back to the fee whenever you’re ready."}
    if not _FEE_REPLY.fullmatch(text) or not _usable_result(profile, state):
        return
    quote = fee_journey.new_state(program, scholarship="yes")
    result = fee_journey.final(quote, profile, stage=2)
    if result["kind"] != "final":
        return
    data = result["cards"][0]["data"]
    result["text"] = (f"For **{fees.short_name(program)}**, the estimated first-year total is "
                      f"**{data['payable_confirmed']}**, including mandatory charges. "
                      "The schedule shows how that splits across both semesters. Hostel and transport are separate.")
    result["sources"] = [_source(fees.load_data())]
    return result


# A volunteered result is not consent to open the fee form. Clarify one missing
# detail at a time, then use the same policy engine as a guided eligibility check.
_RESULT = re.compile(r"(?:i (?:got|scored|secured|have)|my (?:score|result) (?:is|was)) "
                     r"\d{1,4}(?:\.\d+)?(?:\s*%| marks?)"
                     r"(?: in (?:my )?(?:inter(?:mediate)?|class 12|12th|cbse|icse)(?: mpc| bipc)?)?[.! ]*", re.I)


# The total of an exam is never asked for (SRU, 2 Jan 2027). Where boards differ, the percentage settles it.
_PERCENT_REPLY = re.compile(r"(?:it(?:['’]s| is| was) |i (?:got|scored) |about |around )?(\d{1,3}(?:\.\d+)?)\s*(%|per\s?cent(?:age)?)?[.! ]*", re.I)


def _percent_reply(message, raw):
    """The percentage given as an answer to "What percentage is that?", else None. A bare number counts only when it
    cannot be a total for the marks."""
    given = _PERCENT_REPLY.fullmatch(message.strip())
    value = float(given[1]) if given else None
    return value if given and 0 < value <= 100 and (given[2] or value < (raw or 0)) else None


def _ask_percent(raw, board):
    return f"What percentage is **{raw:g} marks** in {board.upper()}?"


def _score_turn(message, history, profile, state, step):
    if (state.get("active_level") == "pg" or state.get("fee_eval") or state.get("offer")
            or (state.get("dialogue") or {}).get("step") or profile.get("is_projected")):
        return
    text = message.strip().casefold()
    program = state.get("active_program")
    if program and (program not in fees.load_data()["programs"] or fees.is_pg_program(program)):
        return
    waiting = isinstance(step, dict) and step.get("kind") == "score_board"
    given = _percent_reply(text, step["score"].get("raw_marks")) if waiting and step["score"].get("board_key") else None
    if given is not None:
        score = {k: v for k, v in step["score"].items() if k != "raw_marks"} | {"percent": given}
    elif waiting and board_reply(text):
        # A denominator on its own establishes a percentage, never a board.
        score = step["score"]
        total = re.fullmatch(r"(?:out of |total )?(\d{2,4})[. ]*", text)
        if total and score.get("raw_marks") and 0 < score["raw_marks"] <= int(total[1]):
            score = {**score, "max_marks": int(total[1])}
            pct = eligibility.percent_from_marks(score["raw_marks"], score["max_marks"])
            if not score.get("board_key"):
                return {"text": f"That works out to **{eligibility.show_percent(pct)}**. Which board issued your result?",
                        "chips": _CHOICES, "next": {**step, "score": score}}
        elif total:
            return {"text": "The total can’t be lower than your marks. Could you check both numbers?"}
        else:
            board = fee_intake.parse_details("state board" if text in ("inter", "intermediate") else text)
            if not board.get("board_key"):
                return
            score = {**score, **board}
    elif _RESULT.fullmatch(text):
        score = fee_intake.parse_details(text)
    elif isinstance(step, dict) and step.get("kind") == "subjects" and step.get("program") == program:
        stream = eligibility.parse_stream(text)
        if not stream or not re.fullmatch(r"(?:i studied )?(?:mpc|bipc|mec|cec)(?: \([^()]+\))?[. ]*", text):
            return
        return _eligibility_reply(program, {**profile, "stream": stream}, {"stream": stream})
    else:
        return
    raw, pct = score.get("raw_marks"), score.get("percent")
    if raw is None and pct is None:
        return
    board = score.get("board_key")
    name = companion.first_name(profile, history)
    if not board:
        value = f"{raw:g} marks" if raw is not None else eligibility.show_percent(pct)
        return {"text": companion.address(f"You scored **{value}**. Which board issued your result?", name),
                "chips": _CHOICES, "next": {"kind": "score_board", "score": score}}
    if board not in ("ts_state_board", "ap_state_board", "cbse", "icse"):
        return
    updates = {k: score[k] for k in ("board_key", "board_label", "board") if score.get(k)}
    if raw is not None:
        full = fee_intake.get_max_marks(board, "completed") if board in ("ts_state_board", "ap_state_board") else None
        total = score.get("max_marks") or full
        if not total:
            return {"text": _ask_percent(raw, board),
                    "next": {"kind": "score_board", "score": score}}
        if raw > total or (full and total != full):
            return {"text": "Could you check the marks and total on your final result?"}
        pct = eligibility.percent_from_marks(raw, total)
        updates.update(raw_marks=raw, max_marks=total)
    if pct is None or not 0 <= pct <= 100:
        return
    updates.update(percent=pct, academic_stage="completed", is_projected=False)
    if stream := eligibility.parse_stream(text):
        updates["stream"] = stream
    if program:
        return _eligibility_reply(program, {**profile, **updates}, updates, name)
    shown = _confirmed_result(updates)
    text = companion.address(f"With your **{shown}** result, I can check the entry requirements. "
                             "Which programme are you considering?", name)
    return {"text": text, "updates": updates, "next": "programme"}


def _eligibility_reply(program, profile, updates, name=None):
    policy = fees.load_data()
    if not policy.get("verified") or not program or fees.is_pg_program(program):
        return
    result = eligibility.assess(program, profile.get("percent"), profile.get("stream"))
    text = admission_answers._eligibility_line(program, profile)
    if result.get("minimum_confirmed") and not result.get("conflict") and result.get("eligible") is not False:
        score = result["percent_text"]
        threshold = eligibility.show_percent(result["ceiling"])
        comparison = "meets the minimum" if score == threshold else f"clears the **{threshold}** minimum"
        text = f"Your **{score}** {comparison} for **{fees.short_name(program)}**."
        if result.get("needs_stream"):
            text += f" You’ll also need {result['stream_requirement']['label']}."
        elif result.get("stream"):
            text = (f"With **{score}** and **{result['stream']}**, you meet the academic requirements "
                    f"for **{fees.short_name(program)}**. Admission still depends on document checks and seat availability.")
        else:
            text += " Admission still depends on document checks and seat availability."
    reply = {"text": companion.address(text, name), "program": program, "updates": updates,
             "sources": [_source(policy)]}
    if result.get("needs_stream") and not result.get("conflict") and result.get("eligible") is not False:
        reply.update(next={"kind": "subjects", "program": program}, chips=("MPC", "BiPC", "MEC", "CEC"))
        reply["text"] += "\n\nWhich subjects did you study?"
    return reply


def estimate(message, history, profile, state, view):
    """Use only the active applicant's score. A board alone can complete the immediately preceding question."""
    if (view and view.temporary) or state.get("pending_action") or state.get("confirm_lead"):
        return
    step = state.get("merit_step")
    text = understood(message)
    if (state.get("fee_intake") or {}).get("waiting_for"):
        return
    person = getattr(view, "person", "self")
    if person == "self" and (reply := _score_turn(message, history, profile, state, step)):
        return reply
    if isinstance(step, dict) and history and history[-1].get("fee_invitation"):
        if reply := _fee_followup(step, text.strip(), profile, state, person):
            return reply
    if step == "board" and person == "self" and not _OTHER.search(text):
        # A student can give the course before the board. Retain only the relevant
        # numeric input for one reply, never the raw question or any contact data.
        from . import followups
        key = fees.find_program(text)
        if key and not fees.is_pg_program(key) and followups._only_names_a_programme(text):
            last = next((h for h in reversed(history) if h.get("role") == "user"), {})
            if not last.get("scenario") and _MERIT.search(last.get("text") or ""):
                parsed = fee_intake.parse_details(last["text"])
                score = {k: parsed[k] for k in ("percent", "raw_marks", "max_marks") if k in parsed}
                if score:
                    return {"text": f"I’ll check **{fees.short_name(key)}**. Which board issued your result?",
                            "program": key, "chips": _CHOICES,
                            "next": {"kind": "merit_board", "score": score, "program": key}}
    if step == "programme" and len(text.split()) <= 8 and not _OTHER.search(text):
        # Only a programme selection completes this prompt, never a new question about the course.
        choice = re.sub(r"^(?:can i (?:join|apply for)|i (?:want|prefer|am considering)(?: to join)?) ", "", text, flags=re.I)
        program = fees.find_program(choice)
        policy = fees.load_data()
        entry = policy["programs"].get(program, {})
        labels = [entry.get("name", ""), *entry.get("aliases", [])]
        if program:
            labels += [fees.short_name(program)]
        if (policy.get("verified") and program and entry.get("level") == "ug" and profile.get("percent") is not None
                and _program_label(choice) and any(_program_label(choice) == _program_label(name) for name in labels)):
            if person == "self" and not state.get("fee_eval"):
                return _eligibility_reply(program, profile, {}, companion.first_name(profile, history))
            result = {"text": admission_answers._eligibility_line(program, profile), "program": program,
                      "sources": [_source(policy)]}
            return _offer(result, program, profile, state, person)
    if _SCORE_RECALL.fullmatch(message.strip()) and (not view or view.person == "self"):
        if shown := _confirmed_result(profile):
            return {"text": f"You gave **{shown}** as your result."}
    # Compare only the two confirmed results explicitly requested in this conversation.
    # Never send a sibling's profile or contact details into the other applicant's model context.
    pair = re.fullmatch(r"what (?:was|is) my (?:score|percentage) and (?:what (?:was|is) )?(hers|his)[?.! ]*",
                        message.strip(), re.I)
    if pair and view and "self" in view.archive and view.person in {"sister", "brother", "son", "daughter"}:
        mine, theirs = _confirmed_result(view.original_profile), _confirmed_result(profile)
        if mine and theirs and (pair[1].lower() == "hers") == (view.person in {"sister", "daughter"}):
            return {"text": f"You reported **{mine}** for yourself and **{theirs}** for your {view.person}."}
    if re.fullmatch(r"are (?:the )?exam(?:ination)? fees included(?: in the total)?[?!. ]*", text, re.I):
        policy = fees.load_data()
        exam = policy.get("charges", {}).get("exam_fee", {})
        if policy.get("verified") and exam.get("kind") == "per_semester" and exam.get("amount"):
            return {"text": f"The {policy['academic_year']} total payable includes an exam fee of "
                            f"**{fees.inr(fees.charge_amount('exam_fee'))} per semester**. "
                            "It’s charged separately from tuition, so a tuition scholarship doesn’t reduce it.",
                    "sources": [_source(policy)]}
    full_cost = bool(_FULL_COST.fullmatch(text))
    tuition = full_cost or bool(_NET_TUITION.search(text) and not re.search(
        r"\b(?:second|2nd|third|3rd|fourth|4th|years|course total|semester|without|if|instead|or)\b", text, re.I))
    given = _percent_reply(message, profile.get("raw_marks")) if step == "total" else None
    if not tuition and not _MERIT.search(text) and not board_reply(message) and given is None:
        return
    current = fee_intake.parse_details(message)
    question = text
    prior = {}
    if tuition:
        if any(profile.get(k) or current.get(k) for k in ("jee_percentile", "jee_rank", "eapcet_rank", "ib_score")):
            return
        if current.get("percent") is None and current.get("raw_marks") is None:
            last = next((h for h in reversed(history or []) if h.get("role") == "user"), {})
            if (not _MERIT.search(text) and (last.get("scenario") or not
                    (_MERIT.search(last.get("text") or "") or (full_cost and _NET_TUITION.search(last.get("text") or ""))))):
                return
            if (profile.get("academic_stage") != "completed" or profile.get("is_projected")
                    or profile.get("percent") is None or current.get("board_key") or current.get("academic_stage")):
                return
            prior = {k: profile[k] for k in ("percent", "raw_marks", "max_marks", "board_key", "board_label")
                     if profile.get(k) is not None}
    total_reply = re.fullmatch(r"(?:out of |total )?(\d{2,4})(?: marks)?[.! ]*", message.strip(), re.I)
    if (isinstance(step, dict) and step.get("kind") == "merit_board" and person == "self"
            and step.get("program") == state.get("active_program") and current.get("board_key") and board_reply(message)):
        prior = step["score"]
    elif given is not None:
        current = {"percent": given}
    elif step == "total" and total_reply and profile.get("raw_marks") is not None:
        current.update(raw_marks=profile["raw_marks"], max_marks=int(total_reply[1]))
    elif not tuition and not _MERIT.search(text):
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
    if ((_OTHER.search(question) and not full_cost) or re.search(r"\d\s*%\s*(?:(?:merit|tuition)\s+)?scholarship|\d\s*%.*\d\s*%",
                                             fee_intake.without_award_rates(question) if tuition else question, re.I)
            or question.count("?") > 1):
        return
    score = {**prior, **current}
    if (score.get("raw_marks") is None and score.get("percent") is None
            and not re.search(r"\d\s*%|\b(?:which|types?|list|all|available|criteria|polic\w*|maximum)\b", question, re.I)
            and (_MERIT.search(text) or step == "board")):
        prior_result = _recent_result(history, profile, board_answer=not _MERIT.search(text))
        if (not prior_result and _PERSONAL.search(text) and _usable_result(profile, state)
                and not score.get("board_key") and not state.get("fee_eval") and history):
            prior_result = {k: profile[k] for k in ("percent", "board_key", "board_label") if profile.get(k)}
            if profile.get("max_marks") and profile.get("raw_marks") and eligibility.percent_from_marks(
                    profile["raw_marks"], profile["max_marks"]) == profile["percent"]:
                prior_result.update(raw_marks=profile["raw_marks"], max_marks=profile["max_marks"])
        score = {**prior_result, **score}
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
        shown = f"{raw:g} marks" if raw is not None else eligibility.show_percent(score["percent"])
        lead = f"The scholarship estimate for **{shown}** depends on the board."
        return {"text": lead + " Which board issued the Intermediate or Class 12 result?",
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
            return {"text": _ask_percent(raw, key),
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
    owner = "your" if person == "self" else f"your {person.replace('_', ' ')}’s"
    shown = eligibility.show_percent(pct)
    marks = f"{raw:g}/{total:g} ({shown})" if raw is not None else shown
    board_name = {"cbse": "CBSE", "icse": "ICSE", "ts_state_board": "Intermediate",
                  "ap_state_board": "Intermediate"}[key]
    score_text = f"{owner} **{marks}** {board_name} result"
    if band:
        result = (f"With {score_text}, the {policy['academic_year']} estimate is a "
                  f"**{band}% tuition scholarship**.")
    else:
        result = (f"{score_text[0].upper() + score_text[1:]} falls below the "
                  f"board-based merit bands for {policy['academic_year']}.")
    result = companion.address(result, companion.first_name(profile, history) if person == "self" else None)
    can_offer = False
    if program:
        assessment = eligibility.assess(program, pct, profile.get("stream"))
        if assessment.get("eligible") is False or assessment.get("conflict"):
            result = eligibility.explain(assessment)
        else:
            if tuition:
                quote = fees.calculate_fee(program, percent=pct, board=board)
                if quote.get("status") != "ok" or quote.get("scholarship_percent") != band:
                    return
                if full_cost:
                    if quote.get("duration_years") != 4 or not quote.get("full_course_total"):
                        return
                    return {"text": f"{result} The estimated four-year total for {fees.short_name(program)} "
                                    f"is **{quote['full_course_total']}**, including mandatory charges and excluding "
                                    "hostel and transport. Confirm scholarship continuation with Admissions.",
                            "sources": [_source(policy)]}
                result += (f" Estimated first-year {fees.short_name(program)} tuition is "
                           f"**{quote['tuition_first_year_after_scholarship']}**. Including mandatory charges, "
                           f"the first-year total is **{quote['first_year_total_payable']}**, excluding hostel and transport.")
            if not tuition:
                can_offer = True
                if not band and assessment.get("minimum_confirmed") and not assessment.get("needs_stream"):
                    result += f" The marks still meet the academic minimum for **{fees.short_name(program)}**."
                else:
                    result += (f" For {fees.short_name(program)}, final eligibility also depends on "
                               f"{assessment['stream_requirement']['label']}." if assessment.get("needs_stream") else
                               f" For {fees.short_name(program)}, SRU still needs to verify the qualifying documents.")
    else:
        result += "\n\nWhich programme should I check for eligibility?"
    updates = {"board": board, "percent": pct, "academic_stage": "completed", "is_projected": False}
    if score.get("board_key"):
        updates.update(board_key=key, board_label=score.get("board_label"))
    if raw is not None:
        updates.update(raw_marks=raw, max_marks=total)
    reply = {"text": result, "updates": updates, "program": program, "next": None if program else "programme",
             "sources": [_source(policy)]}
    return _offer(reply, program, {**profile, **updates}, state, person) if can_offer else reply


def _source(policy):
    return {"document_id": "fee-policy-" + policy["academic_year"], "title": policy["source"]}
