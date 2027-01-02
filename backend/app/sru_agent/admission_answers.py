"""Combine dependent admission questions using a single applicant and fee snapshot.

Only fully supported requests take this path. An open-ended question goes to the existing
model with its search and tools. Nothing here books a visit or submits an application.
"""
from __future__ import annotations

import copy
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from . import conversation, education_loans, eligibility, fee_coordinator, fee_intake, fee_journey, fee_plan, fees, guidance, tools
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
    r"refund\w*|apply now|application|register|call|callback|book|reserve|"
    r"safety|safe|gym|available rooms|food|mess|wifi|wi-fi|curfew|deadline|documents?|labs?|courses|"
    r"ranking|assistance|facilities|speciali[sz]ation|how does|what happens|if not|what else)\b", re.I)


def _room_lines(text: str) -> str:
    prices = fees.hostel_per_year()
    prefix = "non_ac_" if re.search(r"non[ -]?ac\b", text, re.I) else "ac_" if re.search(r"\bac\b|a/c", text, re.I) else ""
    keys = [k for k in prices if k.startswith(prefix)]
    if _SHARING.search(text):
        keys = [k for k in keys if k.endswith("_" + fees.room_sharing(text))]
    if not keys:
        return "We can’t confirm the rate for that room type yet."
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
    if not pg and profile.get("is_projected"):
        return eligibility.rule_text(program, invite_check=False) + "\n\nEligibility depends on your final Class 12 result."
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


def _programme_overview(program, text):
    """When generation fails, describe the requested branch from the fee card, without changing it."""
    policy = fees.load_data()
    if not policy.get("verified") or _UNRELATED.search(text) or _MONEY.search(text):
        return ""
    name = policy["programs"][program]["name"]
    if program == "mtech":
        branch = re.search(r"\bm\.?\s*tech\s+(?:in\s+)?(cse|ece|eee|me|ce)\b", text, re.I)
        if branch:
            group = re.search(r"\b" + branch[1].upper() + r" \(([^)]+)\)", name)
            if group:
                return (f"**M.Tech {branch[1].upper()}** lists {group[1]} for {policy['academic_year']}. "
                        "Would you like the entry requirements or the tuition for this programme?")
    if program == "btech_eee" and re.search(r"electric vehicles?|\bev\b", text, re.I):
        from . import quick_facts
        if "Electric Vehicles" in name:
            result = "SRU lists **Electric Vehicles** under **B.Tech EEE**."
            track = quick_facts._lines("06_curricula_and_course_structures.md", "**Electric Mobility**")
            if track and "Basics of EV Systems" in track[0] and "Battery Management Systems" in track[0]:
                result += (" The R23 curriculum includes Basics of EV Systems and Battery Management Systems. "
                           "Check the course list for your intake before choosing the track.")
            return result
    return ""


def _explore(message: str, state: dict, profile: dict) -> str:
    """When generation declines, help a prospective student take one concrete next step.
    Keep this read-only and match the whole question to avoid swallowing a second goal."""
    from . import campus_life, dialogue, placements, quick_facts
    text = message.casefold().strip(" .!?").replace("’", "'")
    if not profile.get("last_lead_id") and re.fullmatch(
            r"(?:no thanks[,.]? )?i (?:do not|don't) want (?:a )?call ?back", text):
        return "Of course. We can keep chatting here without requesting a call."
    if re.fullmatch(r"i (?:saw|came through) an? (?:ad|advertisement) (?:for|about) (?:sru|sr university)", text):
        return "What caught your eye in the ad? I can help you check a programme, a placement figure or an admission requirement."
    if re.fullmatch(r"i (?:don't know|am unsure) (?:which|what) (?:course|programme|branch) to (?:choose|take|study)", text):
        return "Which subjects did you enjoy most in school, and what kind of work would you like to try? I can help narrow down your options."
    if re.fullmatch(r"i (?:want|would like) to (?:join|apply)(?: (?:to )?(?:sru|sr university))?", text):
        return "Are you applying after Class 12 or after a degree? That will help me show you the right programmes and entry requirements."
    if re.fullmatch(r"what (?:courses|programmes|programs) (?:are there|do you offer)", text):
        from app.services.card_service import programme_counts
        levels = programme_counts()["levels"]
        return (f"SRU’s course list has **{levels['ug']['count']} undergraduate** and "
                f"**{levels['pg']['count']} postgraduate** programmes. Which level would you like to explore?")
    if re.fullmatch(r"(?:tell me about |about |what is )?(?:m\.?tech|agriculture|b\.?sc agriculture)", text):
        key = fees.find_program(message)
        return dialogue.program_overview(key, include_prices=False) if key else ""
    if re.fullmatch(r"(?:what is |tell me about )?(?:the )?iep", text):
        rows = " ".join(quick_facts._lines("17_international_engineering_programme_iep_2026.md",
                                           "The International Engineering Programme (IEP) is", "finishes it at a partner"))
        if "starts the degree" in rows and "USA" in rows:
            return ("The **International Engineering Programme (IEP)** is a B.Tech pathway. You start at SRU in Warangal "
                    "and finish at a partner university in the USA, subject to its transfer requirements.")
    if re.fullmatch(r"i studied bipc[.,]? can i (?:do|study|join) (?:b\.?tech )?cse", text):
        rule = eligibility.rule_text("btech_cse", invite_check=False)
        if "Maths" in rule:
            return ("BiPC alone doesn’t meet the listed Maths requirement. If you also studied Maths, "
                    "ask Admissions to check your subject combination.\n\n" + rule)
    if re.fullmatch(r"(?:tell me about )?(?:student )?clubs (?:and|&) events", text):
        clubs = ", ".join(c[1] for c in campus_life.featured_clubs(limit=3))
        events = ", ".join(e["title"] for e in campus_life.events()[:2])
        if clubs and events:
            return f"**Clubs** include {clubs}.\n\n**Events** listed by SRU include {events}. Which interests you most?"
    if re.fullmatch(r"i (?:need|want) (?:a )?(?:course|programme|branch) with internships", text):
        return "What kind of internship interests you? Tell me the field and I can compare the programmes that lead to it."
    topic = state.get("active_topic")
    if topic != "placements" and text in ("what about the average", "average", "what is the average"):
        return "Do you mean the average placement package, hostel cost or another figure?"
    if topic in ("fee", "fee_personal") and re.fullmatch(
            r"(?:no hostel[, ]*)?(?:day[ -]scholar|commuting from home)", text):
        return ("For a day scholar, leave out the hostel charges. Tuition and other academic fees still apply. "
                "Will you need the university bus?")
    if topic == "placements":
        if text in ("are placements guaranteed", "is placement guaranteed", "is a job guaranteed"):
            choice = placements.selection(message, state, [])
            return choice.text if choice else ""
        if re.fullmatch(r"are there (?:any )?internship opportunities", text):
            return placements.single_stat("How many paid internships?", "placements", structured=True) or ""
        if text in ("how do i prepare", "how should i prepare"):
            if quick_facts._lines("05_career_and_placement_policy.md", "mock interviews"):
                return "Start with a timed coding assessment, then practise explaining your solution in a mock interview. SRU includes both in placement training."
        if text in ("what about the average", "average package") and not state.get("active_program"):
            return placements.average_statement()
    return ""


def fallback(message, profile, state, view, fee, *, repeated=False, previous_answer=""):
    """Recover a useful verified headline if the model only referred the family elsewhere."""
    if state.get("pending_action") or state.get("confirm_lead"):
        return ""
    if step := _explore(message, state, profile):
        return step
    text = understood(message)
    if re.fullmatch(r"(?:(?:how|what) about |tell me about )?(?:the )?(?:bus(?:es)?|transport)[?.! ]*", text, re.I):
        from . import fact_service
        transport = fact_service.get_fact("fact.campus.transport")
        if transport and fact_service._is_active(transport) and transport.statement:
            routes = transport.statement.partition(". ")[0]
            return f"{routes}. Which area would you be travelling from?"
    if re.fullmatch(r"(?:i (?:want|need)|how (?:do|can) i (?:get|apply for)|tell me about) "
                    r"(?:an? )?(?:education |student )?loan[?.! ]*", text, re.I):
        from . import fact_service
        scheme = fact_service.get_fact(education_loans.PM_FACT)
        if scheme and fact_service._is_active(scheme) and "PM-Vidyalaxmi" in scheme.statement:
            return ("You can explore an education loan through **PM-Vidyalaxmi**. The bank decides approval. "
                    "Would you like to check the eligibility rules or the documents you’ll need?")
    if _VISIT.search(text) and not (_MONEY.search(text) or _UNRELATED.search(text)):
        return _visit_line(text)
    if fee and _MONEY.search(text):
        eligibility_info = fee.get("admission_eligibility") or {}
        if eligibility_info.get("status") == "below_minimum":
            return eligibility_info.get("explanation", "")
        amount = fee.get("tuition_first_year_after_scholarship") or fee.get("tuition_first_year")
        if amount and fee.get("program"):
            detail = (f" after the {fee['scholarship_percent']}% merit scholarship, subject to verification"
                      if fee.get("scholarship_percent") else " before any scholarship")
            return f"First-year tuition for {fee['program']} is **{amount}**{detail}."
    named = fees.find_program(text)
    program = (view.named if view else None) or named or state.get("active_program")
    if re.fullmatch(r"(?:what (?:are|is) (?:the )?)?admission (?:requirements?|criteria|eligibility)[ ?.]*", text, re.I):
        if program in fees.load_data()["programs"]:
            return _eligibility_line(program, profile)
        from . import fact_service
        route = fact_service.get_fact("fact.admissions.routes_and_entrance")
        if route and fact_service._is_active(route) and route.statement:
            return route.statement.partition(". ")[0] + ".\n\nWhich programme should I check for you?"
    if re.fullmatch(r"(?:do i (?:have|need) to|should i|must i) pay (?:now|today)[ ?.]*", text, re.I):
        return ("I can’t confirm a payment deadline from this chat. Check the due date in your official notice "
                "before paying.\n\nAre you asking about an application payment or a tuition instalment?")
    waiting = (state.get("fee_intake") or {}).get("waiting_for")
    if waiting and re.fullmatch(r"(?:what(?:’s|'s| is| happens) next|next step|no (?:special concessions?|hostel))[ ?.]*", text, re.I):
        if waiting == "stream" and "subjects affect eligibility" in previous_answer:
            return ("We can leave the extras aside. For the academic check, was your group MPC, BiPC or another combination?")
        return {
            "stream": "Your subjects affect eligibility. Which group did you study in Class 12?",
            "board": "I need your school board to check the applicable merit bands. Which board did you study under?",
            "stage": "Are you still studying or do you have your final Class 12 result?",
            "marks": "What score should I use for the estimate? You can give a percentage or marks out of the total.",
        }.get(waiting, "")
    if program in fees.load_data()["programs"] and fees.is_pg_program(program) and re.fullmatch(
            r"(?:what if |what about )?(?:(?:my|his|her) )?(?:(?:tg|ap)[ -]?)?(?:eapcet|eamcet) rank(?: is)? [\d,]+[?.! ]*",
            message.strip(), re.I):
        return (f"The merit scholarship for **{fees.short_name(program)}** uses the qualifying degree percentage. "
                "An entrance rank alone can’t determine it. What was the graduation percentage?")
    if named and not (view and view.temporary) and not _MONEY.search(text):
        from . import followups
        change = re.fullmatch(r"(?:actually[ ,]+)?(?:i want|i prefer|we meant|switch to|change to|i meant) "
                              r"(.+?)(?: instead)?[?.! ]*", message.strip(), re.I)
        if change and followups._only_names_a_programme(change[1]):
            label = fees.short_name(named)
            if profile.get("percent") is not None and not fees.is_pg_program(named) and not profile.get("is_projected"):
                return f"Let’s look at **{label}**. " + _eligibility_line(named, profile)
            return f"Let’s look at **{label}**. Would you like to start with eligibility or the curriculum?"
    if (named and state.get("active_topic") in ("fee", "fee_personal") and
            re.fullmatch(r"(?:actually[ ,]+)?(?:he wants|she wants|i want|we meant|switch to) [a-z. ]+[?.! ]*",
                         message.strip(), re.I) and not _UNRELATED.search(text) and not _MONEY.search(text)):
        from . import followups
        branch = re.sub(r"^(?:actually[ ,]+)?(?:he wants|she wants|i want|we meant|switch to) ", "", message.strip(), flags=re.I)
        if followups._only_names_a_programme(branch):
            return (eligibility.rule_text(named, invite_check=False)
                    + "\n\nWould you like to check eligibility or estimate the fee for this programme?")
    # A side question asks for the named course's public rule. Never apply the active
    # applicant's school score to a graduate programme or switch their fee snapshot.
    if (named and re.search(r"\beligibility\b", text, re.I)
            and not (_MONEY.search(text) or _UNRELATED.search(text) or re.search(
                r"[\d%]|\b(?:my|his|her|our|can|meets?|qualify|am i|what if|scholarship|pm[- ]?vidya)\b", text, re.I))):
        return eligibility.rule_text(named, invite_check=False)
    if (not program and not (view and view.temporary) and not _UNRELATED.search(text)
            and not re.search(r"\b(?:jee|eapcet|eamcet|rank|percentile|discount|scholarship|concession)\b", text, re.I)):
        details = fee_intake.parse_details(text)
        raw = details.get("raw_marks")
        if raw and not details.get("max_marks") and not details.get("percent"):
            return fee_intake.percentage_question(raw)
        if details.get("percent") is not None and re.search(r"\b(?:inter(?:mediate)?|class 12|12th|cbse|mpc|bipc)\b", text, re.I):
            return (f"Which programme are you considering with **{eligibility.show_percent(details['percent'])}**? "
                    "The minimum marks and required subjects vary by programme.")
        if re.fullmatch(r"(?:what(?:'s| is) (?:the )?)?(?:total |full |complete )?(?:course |programme? )?"
                        r"(?:cost|fees?|tuition)[ ?.]*", text, re.I):
            return "Which programme and branch should I use for the fee estimate?"
    if not program or program not in fees.load_data()["programs"] or (view and view.temporary):
        return ""
    if re.fullmatch(r"(?:what (?:is|are) (?:the )?)?(?:eligibility(?: criteria)?|am i eligible)[ ?.]*", text, re.I):
        return _eligibility_line(program, profile)
    if _UNRELATED.search(text) or _MONEY.search(text):
        return ""
    if (not fees.is_pg_program(program) and profile.get("percent") is not None
            and re.search(r"%|\b\d{2,4}\s*(?:marks?|out of)\b", text, re.I)
            and not re.search(r"\b(?:jee|eapcet|eamcet|percentile|rank)\b", text, re.I)):
        assessed = eligibility.assess(program, profile["percent"], profile.get("stream"))
        if assessed.get("eligible") is False or assessed.get("conflict"):
            return eligibility.explain(assessed)
        who = f"your {view.person}" if view and view.person in ("son", "daughter") else "you"
        if repeated and assessed.get("needs_stream") and who == "you":
            if "remaining check" in previous_answer:
                return (f"Your **{assessed['percent_text']}** clears the marks requirement. "
                        f"Did you take {assessed['stream_requirement']['label']}?")
            return (f"I have **{assessed['percent_text']}** for {fees.short_name(program)}. "
                    f"The remaining check is {assessed['stream_requirement']['label']}. Which subjects did you study?")
        reply = _eligibility_line(program, profile)
        if assessed.get("needs_stream"):
            return reply + (" Which subjects did they study?" if who != "you" else " Which subjects did you study?")
        if not profile.get("board"):
            return reply + " Which board should I use for the scholarship estimate?"
        return reply + f" Would you like me to estimate tuition for {who}?"
    if fees.find_program(text) and not re.search(r"\b(?:how|when|why|which|can|is|do|does)\b", text, re.I):
        return _programme_overview(program, text)
    return ""


_MAY_JOIN = re.compile(
    r"\b(?:eligib\w*|qualif\w*|enough|sufficient|possible|chances?|join\w*|admission|admit\w*|seat|minimum)\b|"
    r"\bcan\s+(?:i|we|he|she|they|my\s+\w+)\b|\b(?:vast(?:undh?a|ada)|dorukut\w*|cher\w*)\b|"
    r"\b(?:le|mil|ho|kar)\s+sak\w*|\bmil(?:ega|egi)\b|చేర|వస్తుంద|దొరుకు|అర్హ|सकत|मिलेग|योग्य|पात्र", re.I)


# "So am I good enough for CSE?" after "I have 450 marks in CBSE": about the marks they gave before
_AM_I = re.compile(r"\b(?:am\s+i|do\s+i|can\s+i|will\s+i|could\s+i|nenu|naa?ku|main|mujhe|mai|kya\s+mujhe)\b|నేను|నాకు|मैं|मुझे", re.I)
_GOOD_ENOUGH = re.compile(r"\b(?:eligib\w*|qualif\w*|good\s+enough|enough|sufficient|join|admission|seat)\b|అర్హ|చేర|योग्य|पात्र|सकत", re.I)
_ONLY_AM_I = re.compile(r"\W*(?:(?:so|then|now|ok(?:ay)?|and|but)\W+)*(?:am\s+i|do\s+i|nenu|main)\s+(?:now\s+)?(?:eligible|qualif\w+|good\s+enough|enough)"
                        r"(?:\s+(?:or\s+not|na|kada|aa|avutan\w*|hoon|hun|hu|for\s+(?:it|this|that|admission|(?:this|that)\s+(?:course|branch|programme))))*\W*", re.I)
_NO_COURSE = re.compile(r"\b(?:how|when|clubs?|hostel|exams?|library|sports?|team|internships?|placements?)\b", re.I)


def _marks_from_before(text: str, profile: dict | None) -> float | None:
    """Their own marks from earlier in the chat, when this message asks whether they are enough and their percentage is unknown."""
    known = profile or {}
    if not known.get("raw_marks") or known.get("percent") is not None or known.get("max_marks"):
        return None
    asks = _ONLY_AM_I.fullmatch(text) or (_AM_I.search(text) and _GOOD_ENOUGH.search(text) and fees.find_program(text) and not _NO_COURSE.search(text))
    return known["raw_marks"] if asks else None


def marks_without_total(message: str, state: dict, view=None, profile: dict | None = None) -> dict | None:
    """"I have 450 marks in CBSE. Can I join B.Tech ECE?": the minimum, and what percentage that is. The total of an exam is never
    asked for (SRU, 2 Jan 2027) and never guessed: the model once read it as 45% and refused the student."""
    from . import wording
    text = understood(message)
    said = fee_intake.parse_details(text)
    raw = said.get("raw_marks") or (_marks_from_before(text, profile) if not view or view.person == "self" else None)
    if not raw or said.get("max_marks") or said.get("percent") or fee_intake.certain_total(raw, text):
        return None
    if _MONEY.search(text) or _UNRELATED.search(text) or not _MAY_JOIN.search(text):
        return None
    program = (view.named if view else None) or fees.find_program(text) or state.get("active_program")
    if program not in fees.load_data()["programs"] or fees.is_pg_program(program):
        return None
    line, native = wording.line("marks_need_percent", programme=fees.short_name(program), minimum=eligibility._minimum_cell(program),
                                raw=f"{float(raw):g}")
    return {"text": line, "native": native, "program": program,
            "asked": {"program": program, "raw": float(raw), "line": line, "self": not view or view.person == "self"}}


def percent_answered(message: str, state: dict, last_reply: str) -> dict | None:
    """The reply to that question: "90%", "90", "450/500" or the total after all ("out of 500", "500")."""
    asked = state.get("percent_asked") or {}
    if not asked or asked["line"] not in (last_reply or ""):
        return None
    text = understood(message)
    said = fee_intake.parse_details(text)
    percent, total = said.get("percent"), said.get("max_marks")
    number = re.fullmatch(r"[^\d?]{0,25}(\d{1,4}(?:\.\d+)?)(?:\s*(?:%|percent\w*|per\s*cent|శాతం|प्रतिशत))?[^\d?]{0,15}", text.strip(), re.I)
    if percent is None and number:
        value = float(number[1])
        if 0 < value <= 100:
            percent = value
        elif asked["raw"] <= value <= 1200:
            percent, total = round(asked["raw"] / value * 100, 2), value
    return {"percent": float(percent), "total": total, **asked} if percent is not None else None


def resolve(message, profile, state, view):
    """A personal fee replay, a temporary calculation, or several linked questions."""
    text = understood(message)
    if education_loans.reimbursement_only(text) or guidance.transfer_risk(text):
        return None
    if state.get("pending_action") or state.get("confirm_lead") or _UNRELATED.search(text):
        return None
    family = bool(view and view.person != "self")
    hypothetical = bool(view and view.scenario)
    program = (view.named if view else None) or state.get("active_program") or profile.get("program_interest")
    benefit = re.search(r"\b(?:discount|scholarship|concessions?|off|deduct\w*|savings?)\b|₹", text, re.I)
    categories = fee_plan.described_concessions(text) if benefit and hypothetical else []
    if not categories and re.search(r"\b(?:discount|concessions?)\b", text, re.I):
        return None
    # A fee calculation cannot settle another request, even if both mention a course.
    asks = conversation.parts(message)
    if len(asks) > 1 and any(not any(rx.search(understood(part)) for rx in (_ELIG, _ROOM, _VISIT, _MONEY, _RECALL))
                             and not (hypothetical and re.search(r"[%₹]|\brank\b", part, re.I))
                             and not (categories and (fee_plan.described_concessions(part)
                                      or re.search(r"\b(?:discount|concessions?|off)\b", part, re.I))) for part in asks):
        return None
    # A prior exploratory programme mention is insufficient for a discount quote.
    if categories and (not program or not (view.named or state.get("selected_program") or family
                                           or state.get("fee_eval") or state.get("last_fee_args"))):
        return {"text": "Which programme should I use? Tuition and scholarship amounts depend on it."}
    if not program or program not in fees.load_data()["programs"]:
        return None
    recall_price = bool(_RECALL.search(text) and re.search(r"\bhow much (?:for|is|was|would)\b", text, re.I))
    money, elig = bool(_MONEY.search(text) or categories or recall_price), bool(_ELIG.search(text))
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
    combined = money and (elig or (room and visit) or bool(requested_room)) and (marks or family)
    if not (update or hypothetical or combined or (recall and marks) or (family and marks and money)):
        return None
    if not marks or (room and not (update or combined or _FULL.search(text) or hypothetical or "tuition" in text.lower())):
        return None
    if re.search(r"\b(?:scholarship details|how (?:was|is)|standard fee|without scholarship|before scholarship)\b", text, re.I):
        return None
    if not fees.is_pg_program(program) and not profile.get("board") and profile.get("percent") is not None:
        # Board thresholds differ. Never silently pick the larger or smaller scholarship.
        if not profile.get("eapcet_rank") and not profile.get("jee_percentile"):
            if recall_price:
                assessed = eligibility.assess(program, profile["percent"], profile.get("stream"))
                if assessed.get("eligible") is False:
                    return {"text": eligibility.explain(assessed)}
                return {"text": f"I have **{fees.short_name(program)}** and **{assessed['percent_text']}**. "
                        "Which board should I use for the scholarship estimate?"}
            return None
    quote = _quote_state(state, program)
    if categories and hypothetical:
        quote["concessions"] = categories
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
        headline = result["text"]
        if family or hypothetical:
            headline = headline.replace("Here's your personalised tuition fee: ", "").replace("your ", "the ")
        parts.append(f"**{title}** — " + headline)
        if stage == 1 and d["scholarship"]["status"] == "applied":
            parts.append(f"That's **{d['scholarship']['amount']}** off first-year tuition.")
        if categories and hypothetical and d["special_consideration"]["status"] == "pending":
            pending = d["special_consideration"]
            savings = fee_plan._num(pending["amount"]) + fee_plan._num(d["scholarship"].get("amount"))
            parts.append(f"{pending['category']} could add {pending['amount']} off after proof verification. "
                         f"If approved, the estimated first-year tuition saving is **{fees.inr(savings)}**.")
            parts.extend(f for f in d["flags"] if "second concession" in f or "Only one special" in f)
            if savings > (fees.concession_band_limit(program) or savings) and fees.max_concessions_for(program) > 1:
                parts.append("The calculator checks the merit band when adding a second special concession. "
                             "Confirm the combination before counting on this saving.")
    elif hypothetical and not fees.is_pg_program(program) and eligibility.assess(
            program, profile.get("percent"), profile.get("stream")).get("status") == "below_minimum":
        check = eligibility.assess(program, profile.get("percent"), profile.get("stream"))
        parts.append(f"In that scenario, **{check['percent_text']}** falls below the "
                     f"**{eligibility.show_percent(check['ceiling'])}** minimum for {fees.short_name(program)}. "
                     "The calculator can't give a personal quote for that scenario. The original marks are unchanged.")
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
