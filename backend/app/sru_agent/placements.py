"""Placement presentation shared by the campus guide, focused answers and chat buttons."""
from __future__ import annotations

import re

from . import fact_service, fees, quick_facts
from .focused_answers import Reply, _source

PACKAGES = fact_service.PLACEMENT_PACKAGES
COUNTS = {"offers": "Total Job Offers", "internships": "Paid Internships", "recruiters": "Recruiters"}
# Only public overview requests get the full card. A named branch, cohort, threshold,
# employer or individual metric needs its own evidence and remains a text answer.
_BROAD_WORDS = set("""
    a about all an and are at can campus college could details do for full general give good here highlights
    how i in information is know like me of on overall overview placements placement please record records
    report results s show sr sru statistics stats tell the there to university want what whats with would
    you your opportunities performance scenario packages more data provide share available does
    have get has situation track summary brief briefly warangal pls hi hello buddy explain include
    info over guide through walk us ur clg rsults careers something describe
""".split())
_YEARLY = re.compile(r"\b(?:by year|each year|every year|yearly|year[ -]?(?:wise|by[ -]year)|last (?:3|three) years)\b")
_TOPIC = re.compile(r"\b(?:placements?|packages?|recruit\w*|ctc|lpa|job offers?|jobs|internships?|campus hiring)\b", re.I)
_DETAIL = re.compile(r"\b(?:average|avg|highest|median|salary|offers?|companies|count)\b", re.I)


def overview(message: str) -> str | None:
    words = set(re.findall(r"\w+", message.casefold().replace("placments", "placements").replace("placment", "placement")))
    if re.fullmatch(r"(?:no,? )?i (?:asked (?:about|for)|meant) placements?[ .?!]*", message.strip(), re.I):
        return "overview"
    if words & {"package", "packages", "placements", "placement"} and _YEARLY.search(message.casefold()):
        if words <= _BROAD_WORDS | set("package highest top by year years yearly wise yearwise each every last three 3".split()):
            return "years"
    # The brochure period identifies a university overview, not a branch
    # profile or a claim that every historical high was earned this year.
    if words & {"highlights", "overview", "performance"} and re.search(
            r"\b2026\s*[-–—/]\s*(?:20)?27\b", message):
        words -= {"2026", "2027", "27"}
    if words & {"placements", "placement"} or {"packages", "record"} <= words:
        if words <= _BROAD_WORDS or ("and" in words and "highest" in words and
                                    words <= _BROAD_WORDS | {"highest", "package"}):
            return "overview"
    return None


def is_placement(message: str, active_topic: str | None = None) -> bool:
    if _TOPIC.search(message):
        return True
    if active_topic != "placements":
        return False
    # Short continuations only. A new topic with a year or "how many" is independent.
    if re.fullmatch(r"(?:and |what about |in )?20\d\d[?.! ]*", message, re.I):
        return True
    return bool(_DETAIL.search(message) and not re.search(
        r"\b(?:fees?|hostels?|admissions?|ranking|bus|loans?|marks|scholarships?|expenses|faculty)\b", message, re.I))


def published_stats() -> dict[str, str]:
    from app.services.card_service import PLACEMENT_EXCELLENCE_CARD
    return {s["label"]: s["value"] for s in PLACEMENT_EXCELLENCE_CARD["stats"]}


def average_statement() -> str:
    amount = fact_service.engineering_average()
    return f"SR University’s current average package across engineering disciplines is **{amount}**." if amount else ""


def average_scope(label: str) -> str:
    """For the model: whose average the engineering range is, when a branch without its own average was named."""
    amount, key = fact_service.engineering_average(), fees.find_program(label or "")
    if not amount or not key or school_packages(key)[1]:
        return ""
    return (f"{amount} is the average across all engineering branches. SR University hasn’t confirmed one for {label}: "
            "if you give the range, say whose average it is.")


def highlights(view: str) -> dict | None:
    fact = next((f for f in fact_service.retrieve("placements", aspects=["placements"])
                 if f.fact_id == PACKAGES), None)
    if not fact:
        return None
    data = fact.metadata
    years = [{"year": s["year"], "company": s["company"], "package": _lpa(s["package_lpa"])}
             for s in data.get("superstars", []) if s.get("year") and s.get("company") and s.get("package_lpa")]
    if not years:
        return None
    result = {"years": sorted(years, key=lambda row: row["year"], reverse=True),
              "includes_internships": data.get("top_offers_listed_including_internship", False)}
    if view == "overview":
        stats = published_stats()
        result.update({key: stats[label] for key, label in COUNTS.items() if stats.get(label)})
        if data.get("highest_lpa"):
            result["highest"] = _lpa(data["highest_lpa"])
        if average := fact_service.engineering_average(data):
            result["average"] = average
    return result


def _lpa(value: float) -> str:
    amount = f"{value:g}" if float(value).is_integer() else f"{value:.2f}"
    return f"₹{amount} LPA"


def university_overview(message: str) -> bool:
    # Reserve the institution-wide framing for explicit report requests.
    # Ordinary "how are placements at SRU?" keeps the applicant's branch.
    return (overview(message) == "overview"
            and bool(re.search(r"\b(?:highlights|overview|performance|overall)\b", message, re.I))
            and bool(re.search(r"\b(?:sru|sr university|overall|2026)\b", message, re.I)))


def programme(message: str, state: dict, profile: dict) -> str | None:
    named = fees.find_program(message)
    # A public statistic can follow an unrelated branch profile. Suppress
    # that branch for this invitation only, without clearing the applicant.
    if not named and (university_overview(message) or (
            re.search(r"\b(?:sru|sr university|across the university|university[- ]wide|overall|"
                      r"total (?:job )?offers|highest (?:recorded |salary )?package)\b", message, re.I)
            and single_stat(message, state.get("active_topic"), structured=True))):
        return None
    focus = state.get("placement_program") if state.get("active_topic") == "placements" else None
    key = named or focus or state.get("active_program") or (state.get("dialogue") or {}).get("program")
    if not key:
        key = fees.find_program(profile.get("program_interest") or "")
        if state.get("active_level") and fees.program_level(key) != state["active_level"]:
            return None
    return fees.short_name(key) if key in fees.load_data()["programs"] else None


PREP_QUESTION = "Would you like to see how SRU helps you prepare for interviews?"
AVERAGE_QUESTION = "Would you like to compare this with the average engineering package?"
HIGH_QUESTION = "Would you like to see SRU’s highest recorded package?"


def followup(message: str, program: str | None) -> str:
    if program:
        if re.search(r"\b(?:internships?|training|preparation)\b", message, re.I):
            return f"Would you like to explore career paths for {program}?"
        return f"Would you like to explore internships or placement preparation for {program}?"
    if re.search(r"\b(?:highest|top|maximum) (?:package|ctc|offer)", message, re.I):
        return AVERAGE_QUESTION
    if re.search(r"\b(?:average|avg|typical)\b", message, re.I):
        return HIGH_QUESTION
    return PREP_QUESTION


# Only an answer to our own question can select a placement branch. "ECE" in
# a course picker, an application or a fee estimate belongs to that workflow.
BRANCH_QUESTION = "Choose a programme below, or type its name to see placement details."
_PREVIOUS_BRANCH_QUESTION = "What’s your preferred branch?"
_OLD_BRANCH_QUESTION = "Would you like to explore placement opportunities for your preferred branch?"
_PRESENTATION = "10_admissions_presentation_oct2026.md"
_POLICY = "05_career_and_placement_policy.md"
_SCHOOLS = {
    "btech_ece": "ECE", "btech_eee": "EEE", "btech_mech": "Mechanical Engineering",
    "btech_civil": "Civil Engineering", "bba": "School of Business", "mba": "School of Business",
}
_INTERNSHIP_GROUPS = {
    "btech_cse": "CS & AI", "btech_ece": "ECE", "btech_eee": "EEE", "btech_mech": "Mechanical",
    "btech_civil": "Civil", "bba": "BBA", "mba": "MBA", "bsc_agri": "Agriculture",
}


def branch_options(level: str | None = None) -> list[str]:
    if level == "pg":
        return [fees.short_name(k) for k, p in fees.load_data()["programs"].items() if p.get("level") == "pg"][:4]
    # The word "placements" in a programme name would mark this as a
    # temporary side question and discard the choice before the next tap.
    return [fees.short_name(k).removeprefix("B.Tech ") + " branch"
            for k in ("btech_cse", "btech_ece", "btech_mech", "btech_civil")
            if k in fees.load_data()["programs"]]


def school_packages(key: str) -> tuple[str, str]:
    """Read the two dated figures from the same school row, independently of the current SRU high."""
    school = _SCHOOLS.get(key)
    if school:
        prefix = f"**{school}**:"
        for row in quick_facts._lines(_PRESENTATION, prefix):
            if row.startswith(prefix):
                high = re.search(r"\bhighest ₹?([\d.]+ LPA)\b", row)
                avg = re.search(r"\baverage ₹?([\d.]+ LPA)\b", row)
                return (f"₹{high[1]}" if high else "", f"₹{avg[1]}" if avg else "")
    return "", ""


def _school_average(key: str) -> str:
    _, average = school_packages(key)
    return (f"SRU’s October 2026 presentation lists an average package of **{average}** for {_SCHOOLS[key]}."
            if average else "")


def _internships(key: str) -> str:
    group = _INTERNSHIP_GROUPS.get(key)
    if group:
        for row in quick_facts._lines(_PRESENTATION, "Internships by school (Batch 2026)"):
            match = re.search(r"(?:^|[:;] )" + re.escape(group) + r" (\d+)(?=[;.])", row)
            if match:
                return f"SRU reports **{int(match[1]):,} internships** for the 2026 {group} batch."
    return ""


def _branch_summary(key: str) -> str:
    label = fees.short_name(key)
    average = _school_average(key)
    if average:
        if key in ("mba", "bba"):
            return average + f" That figure covers the school as a whole. I can’t verify a separate {label} average."
        return average
    if key == "btech_cse":
        rows = quick_facts._lines(_PRESENTATION, "Other CSE offers highlighted")
        if rows and (match := re.search(r"Other CSE offers highlighted for Batch ([\d/]+): ([\d.]+) LPA \(([^)]+)\)", rows[0])):
            return (f"SRU lists individual **{label}** offers of **₹{match[2]} LPA** at {match[3]} "
                    f"for the {match[1]} batches. These are individual results.")
    return _internships(key) or f"SR University hasn’t confirmed a separate placement figure for **{label}**."


def _missing_metrics(text: str, active: bool, program: str | None) -> str:
    """The public totals can't be converted into individual outcomes. Keep a
    narrow allowlist so a second request, a year or an employer can use retrieval."""
    count = bool(re.search(r"\b(?:placed|hired|got jobs?|students selected)\b", text))
    median = "median" in text.split()
    if not (count or median) or not (active or count or _TOPIC.search(text) or "salary" in text):
        return ""
    if count and not re.search(r"\b(?:how many|number|count|headcount|total)\b", text):
        return ""
    if not set(text.split()) <= set("""
        how many student students were are has have been got actually placed hired selected job jobs number of the
        distinct individual unique total count headcount what is was median salary package ctc and did get placement placements about
        at sr university sru overall across wide please for branch in i mean meant just only want not offers it keep short tell me
        b tech cse ece eee mechanical civil engineering bba mba bca mca
    """.split()):
        return ""
    fact = fact_service.get_fact(PACKAGES)
    if not fact or not fact_service._is_active(fact):
        return ""
    if (count and fact.metadata.get("students_placed_published") is not False or
            median and fact.metadata.get("median_published") is not False):
        return ""
    scope = f" for {program}" if program else ""
    metrics = " or ".join(filter(None, ("the median salary" if median else "",
                                        "the number of distinct students placed" if count else "")))
    if count and not median and not program and not fees.find_program(text):
        offers = published_stats().get(COUNTS["offers"])
        if offers:
            return (f"SRU reports **{offers} job offers**. A student can receive more than one offer, "
                    "so I can’t confirm the number of **distinct students placed** from that total.")
    return f"SR University hasn’t confirmed **{metrics}**{scope}."


def selection(message: str, state: dict, history: list, *, button: bool = False) -> Reply | None:
    """Resolve short selections after the contact and applicant checks."""
    from . import comparisons, followups, placement_answers

    previous = (history[-1].get("text") or "").strip() if history and history[-1].get("role") in ("assistant", "model") else ""
    active = state.get("active_topic") == "placements"
    picking = active and previous.endswith((BRANCH_QUESTION, _PREVIOUS_BRANCH_QUESTION, _OLD_BRANCH_QUESTION))
    text = " ".join(re.findall(r"\w+", message.casefold()))
    selected = state.get("placement_program")
    recruiters = active and selected and placement_answers.recruiter_invitation(selected, previous)
    if active and (recruiters or previous.endswith((PREP_QUESTION, AVERAGE_QUESTION, HIGH_QUESTION))):
        if text in ("no", "no thanks", "not now"):
            return Reply("Of course. You can ask me about another topic whenever you’re ready.")
        if text in ("yes", "yes please", "please do", "sure", "yeah", "ok", "okay", "show me"):
            if recruiters:
                return placement_answers._branch(selected, "recruiters").reply
            if previous.endswith(PREP_QUESTION):
                return placement_answers.training_intro()
            metric = "average package" if previous.endswith(AVERAGE_QUESTION) else "highest package"
            if answer := single_stat(metric, "placements", structured=True):
                return Reply(answer, (_source(PACKAGES, "SRU placement figures"),),
                             chips=("Highest package by year", "Placement training"))
    if picking and text in ("yes", "yes please", "sure", "yeah", "ok", "okay"):
        return Reply("Which programme should I check? You can choose below or type another branch.",
                     chips=tuple(branch_options(state.get("active_level"))))
    if picking and text in ("no", "no thanks", "not now"):
        return Reply("Sure. You can ask about another topic whenever you’re ready.")
    if active and previous.endswith("or type another branch."):
        picking = True
    programme_menu = (state.get("dialogue") or {}).get("step") == "program_aspect"
    if not (active or programme_menu or re.search(r"\b(?:median|placed|hired|got jobs?|selected)\b", text)):
        return None
    key = fees.find_program(message) or (state.get("placement_program") if active else None)
    key = key or (state.get("active_program") if active or programme_menu else None)
    if programme_menu:
        key = (state.get("dialogue") or {}).get("program") or key
    if key not in fees.load_data()["programs"]:
        key = None
    label = fees.short_name(key) if key else None
    if re.search(r"[%₹+/@]", message):
        return None
    overall = re.search(r"\b(?:at sru|at sr university|university wide|across sru|overall)\b", text)
    gap = _missing_metrics(text, active, None if overall and not fees.find_program(message) else label)
    if gap and not comparisons.extract_targets(message):
        return Reply(gap, (_source(PACKAGES, "SRU placement figures and scope"),))
    # A short branch switch is local to the preceding placement answer.
    switch = re.fullmatch(r"(?:what about|how about|and|for) (.+)", text)
    last_placement = re.search(r"\b(?:placement|placements|package|offers|internships)\b", previous, re.I)
    branch = ((picking and followups._only_names_a_programme(message)) or
              (active and last_placement and switch and followups._only_names_a_programme(switch[1]))) and not comparisons.extract_targets(message)
    source = (_source(_PRESENTATION, "SRU October 2026 admissions presentation"),)
    if key and (branch or (picking and message in branch_options(state.get("active_level")))
                or (programme_menu and (button or state["dialogue"].get("catalogue_pick")) and text == "placements")):
        if overview := placement_answers.branch_overview(key):
            return overview.reply
        return Reply(_branch_summary(key) + f"\n\nWould you like to explore internships or placement preparation for {label}?",
                     source, chips=("Internships", "Placement training"))
    if not active:
        return None
    if text in ("are placements guaranteed", "is placement guaranteed", "is a job guaranteed") and quick_facts._lines(
            _POLICY, "no active backlogs"):
        return Reply("SRU offers training and campus drives. **A job isn’t guaranteed.** "
                     "You’ll need to meet the drive requirements and pass the employer’s selection process.",
                     (_source(_POLICY, "Placement eligibility and selection"),))
    if key and text in ("is this on campus or off campus", "on campus or off campus"):
        return Reply(f"SR University hasn’t confirmed the split between on-campus and off-campus hires for {label}.", source)
    words = set(text.split())
    if key and _asks_average(words) and not words & {"overall", "engineering", "sru", "university"}:
        if key in ("mba", "bba"):
            return Reply(_branch_summary(key), source)
        return Reply(_school_average(key) or f"I can’t verify a separate average package for **{label}**. "
                     "An individual offer can’t establish the branch average.", source)
    if text in ("placement training", "placement preparation", "how do i prepare", "how can i prepare") and quick_facts._lines(_POLICY, "mock interviews"):
        return Reply("SRU’s placement training includes **mock interviews, coding assessments and soft skills workshops**.",
                     (_source(_POLICY, "SRU placement preparation"),))
    if active and not key and text in ("internships", "paid internships", "what about internships", "what about paid internships"):
        if answer := single_stat("How many paid internships?", "placements", structured=True):
            return Reply(answer, (_source(_POLICY, "SRU internships"),), chips=("Placement training", "Explore by branch"))
    if key and text in ("internships", "paid internships", "what about internships"):
        if internships := _internships(key):
            return Reply(internships + f"\n\nWould you like to see recruiters or placement training for {label}?",
                         source, chips=("Branch recruiters", "Placement training"))
        return Reply(f"SR University hasn’t confirmed the internship count for **{label}**.", source)
    return None


def introduction(message: str, view: str, program: str | None = None) -> str:
    if view == "years":
        return "Here’s how SR University’s highest reported package changed each year."
    if program:
        return (f"For **{program}**, you can prepare for campus drives with aptitude practice "
                "and mock interviews. The highlights below cover SRU as a whole.")
    from .campus_guide import directory
    employers = directory().get("selections", [])[:2]
    hiring = ("At SRU, companies such as **" + "** and **".join(employers) + "** recruit on campus."
              if employers else "SRU organises campus recruitment drives.")
    if re.search(r"\bgood\b", message, re.I):
        return (f"{hiring} You can build experience through **paid internships** and practise for "
                "recruitment drives with **mock interviews**.")
    if re.search(r"\b(?:does|do|available|provide)\b", message, re.I):
        return ("Yes, SRU organises **campus recruitment drives** and offers placement training. "
                "You can also gain work experience through **paid internships**.")
    return f"{hiring} You can also gain work experience through **paid internships** while you study."


_ASK_BRANCH = re.compile(r"\b(?:branch|course|program(?:me)?|stream|department|speciali[sz]ation)\b", re.I)


def finish(text: str, message: str, program: str | None, view: str | None = None, *, history=()) -> str:
    """Keep the closing question in history, in its own paragraph for MessageBubble."""
    body = text.strip()
    question = ""
    if body.endswith("?"):
        parts = re.split(r"(?<=[.!])\s+|\n\s*\n", body)
        if len(parts) > 1:
            question = parts[-1]
            body = body[:-len(question)].strip()
        elif not view:
            return followup(message, program) if _ASK_BRANCH.search(body) else body
    if view and (not body or "can’t confirm" in body.lower() or "can't confirm" in body.lower()
                 or len(body.split()) > 44 or len(re.findall(r"[.!](?:\s|$)", body)) > 2
                 or re.search(r"\d|\||\n|\?|^#|[•🚀📊🎯]", body)):
        # A generated recap would duplicate the figures the student can already see.
        body = introduction(message, view)
    # The model can return already-formatted Markdown. Leave bold spans intact.
    body = re.sub(r"\*\*[^*]+\*\*|₹?\d+(?:\.\d+)?(?:[–-]\d+(?:\.\d+)?)? LPA\b",
                  lambda m: m[0] if m[0].startswith("**") else f"**{m[0]}**", body)
    if view or not question or _ASK_BRANCH.search(question):
        question = followup(message, program)
    recent = [h.get("text") or "" for h in history[-6:] if h.get("role") in ("assistant", "model")]
    if view == "overview" and len(recent) >= 2 and body in recent[-2] and "Before campus drives" in recent[-1]:
        body = ("You can explore **Campus recruiters** below to see who hires at SRU. "
                "Choose **Top Packages** or **As per Selections** to compare the two lists.")
        question = "Which part of campus recruitment would you like to know more about?"
    elif view == "overview" and recent and body in recent[-1]:
        # Keep the requested card, but address another aspect of recruitment.
        body = ("Before campus drives, SRU helps you practise with **coding assessments** and "
                "**mock interviews**. Each employer sets its own selection criteria.")
        question = "What would you like to explore next?"
    elif any(reply.endswith(question) for reply in recent):
        # Repeating the same invitation under each statistic feels like a script.
        return body
    return f"{body}\n\n{question}"


# "Is the average 8.5 LPA?": the student's own figure stands for the package they ask about
_QUOTED_PACKAGE = re.compile(r"(?:₹\s?)?\b\d{1,3}(?:\.\d{1,2})?(?:\s?(?:-|–|to|or)\s?₹?\d{1,3}(?:\.\d{1,2})?)?\s?(?:lpa|lakhs?)\b", re.I)


def _asks_average(words: set[str]) -> bool:
    return bool(words & {"average", "avg", "typical"}) and words <= set(
        "a about and at can current currently do engineering for give how i in is it latest me much of only overall still that true "
        "please reported s show sr sru tell the university what whats you your average avg typical placement "
        "placements package packages ctc pay salary".split())


def single_stat(message: str, active_topic: str | None, *, structured: bool) -> str | None:
    """Only match unqualified placement statistics or a published year. Leave scoped requests to retrieval."""
    words = set(re.findall(r"\w+", message.casefold()))
    public_count = words & {"offers", "companies"} and words & {"sru", "university", "campus"}
    if _asks_average(words) and (active_topic == "placements" or words & {
            "placement", "placements", "package", "packages", "ctc", "pay", "salary"}):
        return average_statement() or None
    if (said := set(re.findall(r"\w+", _QUOTED_PACKAGE.sub(" package ", message).casefold()))) != words and _asks_average(said - {"or"}):
        return average_statement() or None
    if not (is_placement(message, active_topic) or public_count):
        return None
    subjects = words - set("a about and are at been can campus did do does for give has have how i in is listed "
                           "many me of on please reported sr sru tell the there to university was were what whats s show "
                           "you your total number count recorded much".split())
    if words & {"university", "sru"}:
        subjects -= {"students", "student", "by", "an", "from", "across", "wide"}
    subjects.discard("overall")
    years = {word for word in subjects if re.fullmatch(r"20\d\d", word)}
    if "highest" in subjects and "package" in subjects:
        subjects.discard("offered")
        # Keep an explicit year. A named programme, employer or cohort must
        # still go through the scoped path instead of inheriting SRU's high.
        if subjects - years - {"salary"} == {"which", "company", "highest", "package"}:
            subjects = {"highest", "package"} | years
            structured = True
    if "recruiter" in subjects:
        subjects = (subjects - {"recruiter"}) | {"recruiters"}
    metric = None
    if subjects in ({"job", "offers"}, {"placement", "offers"}, {"offers"}, {"job", "offers", "received"}):
        metric = "offers"
    elif subjects in ({"paid", "internships"}, {"internships"}) and words & {"many", "total", "count", "number"}:
        metric = "internships"
    elif subjects <= {"recruiters", "companies", "visited", "visit", "came", "come", "recruit", "recruited", "placements"} and (
            subjects & {"recruiters", "companies"} and words & {"many", "total", "count", "number"}):
        metric = "recruiters"
    if metric:
        value = published_stats().get(COUNTS[metric])
        if value:
            return f"SR University reports **{value} {COUNTS[metric].lower()}** across the university."
    if len(years) == 1 and subjects - years <= {"highest", "top", "maximum", "placement", "package", "ctc", "offer"} and (
            subjects & {"highest", "top", "maximum"} or active_topic == "placements" and subjects == years):
        data = highlights("years")
        row = next((row for row in (data or {}).get("years", []) if row["year"] in years), None)
        if row:
            note = ", including an internship" if data["includes_internships"] else ""
            return (f"SR University’s highest reported package in {row['year']} was "
                    f"**{row['package']}** at {row['company']}{note}.")
    if structured and subjects & {"highest", "top", "maximum", "average", "avg"} and subjects <= {
            "highest", "top", "maximum", "average", "avg", "engineering", "placement", "package", "ctc", "salary"}:
        data = highlights("overview")
        if not data:
            return None
        if subjects & {"average", "avg"}:
            if subjects & {"highest", "top", "maximum"} and data.get("average") and data.get("highest"):
                return (f"SR University reports a high of **{data['highest']}** including internships "
                        f"and an engineering average of **{data['average']}**.")
            return None
        if data.get("highest"):
            row = next((r for r in data["years"] if r["package"] == data["highest"]), None)
            if row:
                return (f"SR University’s highest recorded package was **{row['package']}** "
                        f"at {row['company']} in {row['year']}, including an internship.")
    return None
