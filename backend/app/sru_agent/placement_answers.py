"""Fast public answers from the dated SRU placement tables, with short contextual choices."""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import placement_brochure as brochure, placements, quick_facts
from .focused_answers import Reply, _source

STREAMS = "All placement streams"
PROFILE = "Student profile by marks"
COMPANIES = "Branch recruiters"
TRAINING = "Placement training"
_SPECIALISATION = re.compile(r"\b(ai\s*(?:and|[&/])?\s*ml|cyber\s*security|data science|vlsi)\b", re.I)
_PLACEMENT = re.compile(r"\b(?:placements?|placement details|recruiters?|companies|employers|academic profile|"
                        r"students?|score bands|packages?|placed|throughout|hiring|recruit|hired?|hires|got jobs?|selected)\b")
_EXCLUDE = re.compile(r"\b(?:fees?|scholarships?|admission\w*|eligible|eligibility|criteria|mandatory|"
                      r"apply|guarantee\w*|assured|backlogs?|cgpa|syllabus|hostel|refund|payment|versus|vs|compare|"
                      r"campus drive|on campus|off campus|international|abroad|schedule\w*|roles?|deadline\w*|"
                      r"computer lab|faculty|cutoff|cut off|seats?|requirements?|contact)\b")
_TITLES = {"btech_cse": "CSE", "btech_ece": "ECE", "btech_eee": "EEE", "btech_mech": "Mechanical",
           "btech_civil": "Civil", "mtech": "M.Tech", "mca": "MCA", "mba": "MBA", "bba": "BBA",
           "bsc_agri": "B.Sc. Agriculture"}


@dataclass(frozen=True)
class Answer:
    reply: Reply
    program: str | None = None
    topic: str = "placements"


def _pages(*pages: int) -> tuple[dict, ...]:
    numbers = ", ".join(map(str, sorted(set(pages))))
    return (_source(brochure._tables()["source"], f"SRU placements 2026–27 · p. {numbers}"),)


def _rows(key: str) -> dict:
    return brochure._tables()["academic_profiles"][key]["rows"]


def _total(key: str) -> int:
    rows = _rows(key)
    return rows["Total"][0] if "Total" in rows else sum(row[0] for row in rows.values())


def _all_streams() -> Answer:
    tables = brochure._tables()["academic_profiles"]
    counts = [(_TITLES[key], _total(key)) for key in tables]
    total = sum(value for _, value in counts)
    lines = [f"SRU’s **2026–27** academic tables add up to **{total:,} student entries** across "
             f"{len(counts)} programme groups. These figures describe class sizes. They don’t measure hires.",
             "", "| Programme group | Students |", "|---|---:|"]
    lines += [f"| {name} | {count:,} |" for name, count in counts]
    lines += ["", "CSE and ECE include their specialisations. The ECE total combines the three listed rows.",
              "", "Which stream would you like to explore?"]
    return Answer(Reply("\n".join(lines), _pages(5, 6, 7, 8), chips=("CSE placements", "ECE placements",
                                                                  "Mechanical placements", "Agriculture placements")))


def _profile(key: str, focus: str | None = None) -> str:
    table = brochure._tables()["academic_profiles"][key]
    rows = table["rows"]
    if focus in rows:
        rows = {focus: rows[focus]}
    lines = ["| Stream | Students | " + " | ".join(table["columns"][1:]) + " |", "|---|---:|---:|---:|---:|"]
    for name, row in rows.items():
        lines.append(f"| {name} | " + " | ".join(f"{v:,}" for v in row) + " |")
    return "\n".join(lines) + "\n\nScore groups overlap. These are academic counts, so they can’t establish a placement rate."


def _high(key: str) -> str:
    school = placements._SCHOOLS.get(key)
    if not school:
        return ""
    for line in quick_facts._lines(placements._PRESENTATION, f"**{school}**:"):
        if line.startswith(f"**{school}**:") and (match := re.search(r"highest ₹?([\d.]+) LPA", line)):
            return f"SRU’s October 2026 presentation reports a high of **₹{match[1]} LPA** for {school}."
    return ""


def _recruiter_summary(key: str) -> str:
    """Use the same examples as the full named list, without implying a hiring rank."""
    group = "mba_bba" if key in ("mba", "bba") else key
    entry = brochure._tables()["recruiters"].get(group)
    if not entry:
        return ""
    lead, _, examples = entry["text"].partition(" Examples include ")
    if not examples:
        lead, _, examples = entry["text"].partition(" examples including ")
    names = examples.split(", ")[:3] if examples else []
    if len(names) < 3:
        return lead
    count = re.search(r"\*\*([\d,]+\+ recruiters)\*\*", lead)
    scope = "MBA and BBA together" if group == "mba_bba" else _TITLES[key]
    listed = f"**{count[1]}**" if count else "recruiters"
    return f"SRU lists {listed} for **{scope}**, including {names[0]}, {names[1]} and {names[2]}."


def _outcome(key: str, focus: str | None, metric: str) -> Answer:
    """The academic profile is evidence of class size only. Never compute a hiring rate from it."""
    table = brochure._tables()["academic_profiles"][key]
    rows = table["rows"]
    label = _TITLES[key]
    subject = f"{label} · {focus}" if focus and focus != label else label
    body = f"SRU’s 2026–27 brochure doesn’t specify the **{metric}** for **{subject}**."
    if metric == "number of distinct students placed":
        if key in ("btech_cse", "btech_ece") and not focus:
            body = f"I can’t confirm how many **{label} students were placed**."
        if focus:
            body += f" The **{rows[focus][0]:,}** shown for this group is the class size."
        elif key in ("btech_cse", "btech_ece"):
            body += (f" SRU’s 2026–27 brochure lists class sizes of **{rows[label][0]:,}** in core {label} "
                     f"and **{_total(key):,}** including specialisations.")
    summary = _recruiter_summary(key)
    if summary and not focus and "median" not in metric:
        body += "\n\n" + summary
    chips = ((COMPANIES,) if summary else ()) + (PROFILE, TRAINING)
    return Answer(Reply(body, _pages(table["page"]), chips=chips), key)


def _branch(key: str, intent: str, focus: str | None = None) -> Answer:
    label = _TITLES[key]
    table = brochure._tables()["academic_profiles"][key]
    group = "mba_bba" if key in ("mba", "bba") else key
    recruiters = brochure._tables()["recruiters"].get(group)
    sources = _pages(table["page"])
    choices = (PROFILE, TRAINING, STREAMS)
    company_text = ""
    if recruiters:
        company_text = recruiters["text"].split(" It gives no ")[0].split(" The brochure gives no ")[0]
    if intent == "overview" and not focus and recruiters:
        intro = _recruiter_summary(key)
        question = "Would you like the full recruiter list or details about placement training?"
        return Answer(Reply(intro + "\n\n" + question, sources, chips=(COMPANIES, TRAINING, PROFILE, STREAMS)), key)
    if intent == "recruiters":
        if not recruiters:
            return Answer(Reply(f"We can’t yet confirm a separate recruiter list for **{label}**.", sources), key)
        text = company_text
        text += "\n\nWould you like the student profile or placement training details?"
    elif intent == "profile":
        text = f"**{label} · 2026–27**\n\n" + _profile(key, focus)
        text += "\n\nWhich stream would you like to check next?"
        choices = ((COMPANIES,) if recruiters else ()) + (STREAMS, TRAINING)
    else:
        count = _rows(key)[focus][0] if focus else _total(key)
        stream = f"{label} · {focus}" if focus else label
        lines = [f"**{stream} · 2026–27**\n\nSRU lists **{count:,} students** in this academic group."]
        if focus:
            lines.append(_profile(key, focus))
        if recruiters:
            intro = company_text if intent == "full" else company_text.split(" Examples include")[0]
            if focus:
                intro = f"Recruiters are listed for {label} as a whole. " + intro
            lines.append(intro)
        if intent == "full":
            if not focus:
                lines.append(_profile(key))
            highlights = [value for value in (_high(key), placements._school_average(key), placements._internships(key)) if value]
            if highlights and not focus:
                lines.append("**Earlier results**\n" + "\n".join("- " + value for value in highlights))
                sources += (_source(placements._PRESENTATION, "SRU October 2026 admissions presentation"),)
        elif not focus:
            lines.append("This is a student count, separate from the number of hires.")
        choices = ((COMPANIES,) if recruiters and intent != "full" else ()) + (
            (PROFILE,) if intent != "full" and not focus else ()) + (TRAINING, STREAMS)
        lines.append("Would you like to explore training or compare streams?" if intent == "full" else
                     "Which details would help you decide?")
        text = "\n\n".join(lines)
    return Answer(Reply(text, sources, chips=choices), key)


def _incubator(text: str, active: bool) -> Answer | None:
    if not (active or re.search(r"\b(?:tbi|srix|startups?|sr innovation exchange)\b", text)):
        return None
    if re.search(r"\b(?:founders?|founded|which startups|names?|how to|can i|apply|criteria|contact|ceo|supported|incubate|incubated|last year|received funding)\b", text):
        return None
    if re.fullmatch(r"(?:what is |tell me about |explore )?(?:tbi|srix|sr innovation exchange|startup incubator srix|srix facilities)", text):
        detail = ("SRiX is SR University’s on-campus technology business incubator. It offers mentoring and seed funding "
                  "support, a design thinking studio, prototyping facilities and an IoT and ESDM lab.")
    elif re.search(r"\bwomen entrepreneurs?\b", text):
        detail = "SRiX reports **37 women entrepreneurs**."
    elif "mentoring support" in text:
        detail = "SRiX helps students turn ideas into startups through mentoring and seed funding support."
    elif re.search(r"\b(?:funds? raised|funding|raised|disbursed|funds?|seed funding support)\b", text):
        detail = ("SRiX startups raised **₹105 crore+** and disbursed **₹16 crore+**. "
                  "These are separate measures.")
    elif re.search(r"\b(?:jobs?|internships?|impact|innovators?)\b", text):
        detail = ("SRiX reports **740+ jobs** and **1,000+ student internships** created. It also reports "
                  "1,000+ students and 800+ student innovators reached. Those groups can overlap.")
    elif re.search(r"\b(?:how many|number|count|total|registered)\b", text) and "startup" in text:
        detail = "SRiX lists **171 registered startups**."
    else:
        return None
    options = ("SRiX funding", "SRiX jobs and internships", "Women entrepreneurs at SRiX", "SRiX facilities")
    return Answer(Reply("**SRiX · 2026–27**\n\n" + detail, _pages(1),
                        chips=tuple(c for c in options if c.casefold() != text)[:3]), topic="srix")


def training_intro() -> Reply:
    return Reply("SR University’s **Centre for Student Services and Placements (CSSP)** helps you prepare "
                 "for technical rounds, aptitude tests and interviews. You can practise coding problems, "
                 "logical reasoning and communication skills.\n\nWhich area would you like to practise?",
                 _pages(4), chips=("Technical skills", "Corporate skills", "Soft skills"))


def _training(text: str, active: bool) -> Answer | None:
    if re.fullmatch(r"(?:what is |tell me about )?cssp(?: man?i?ly focuses on)?|what cssp (?:mainly|manily) focuses on|"
                    r"placement (?:training|preparation)|cssp training", text):
        return Answer(training_intro(), topic="cssp")
    elif active or "cssp" in text:
        if re.fullmatch(r"(?:what (?:is |are )?(?:the )?)?(?:primary objective of cssp|"
                        r"(?:three|3) (?:major )?aspects of (?:student )?personality development)", text):
            body = ("**CSSP** helps students prepare for recruitment through **soft skills**, "
                    "**corporate aptitude** and **technical skills**. Which area would you like to practise?")
            return Answer(Reply(body, _pages(4), chips=("Technical skills", "Corporate skills", "Soft skills")), topic="cssp")
        if re.fullmatch(r"(?:(?:what|which) )?(?:programming )?languages (?:are )?covered in (?:technical|cssp) training", text):
            return Answer(Reply("CSSP lists **Python**, from basics to advanced practice. Training also covers "
                                "algorithms, object-oriented programming and relational databases.",
                                _pages(4), chips=("Technical skills", "Corporate skills")), topic="cssp")
        if not re.fullmatch(r"(?:what |tell me about )?(?:cssp )?(?:technical|corporate|soft) skills"
                            r"(?: will it provide| does cssp teach)?", text):
            return None
        if "technical" in text:
            body = ("**Technical skills** include problem solving, data structures and algorithms, object-oriented programming, "
                    "Python and RDBMS. CSSP uses practical projects, hackathons and job-specific exercises.")
        elif "corporate" in text:
            body = "**Corporate skills** cover verbal ability, quantitative aptitude, logical reasoning and game-based aptitude."
        else:
            body = "**Soft skills** focus on communicating and working well with others in a professional setting."
    else:
        return None
    options = ("Technical skills", "Corporate skills", "Soft skills")
    return Answer(Reply(body, _pages(4), chips=tuple(c for c in options if c.lower() not in text)), topic="cssp")


_BRANCH_NAME = (r"(?:b tech )?(?:cse|ece|eee|computer science(?: and engineering)?|mech(?:anical)?|"
                r"agriculture|civil|bba|mba|mca)(?: engineering)?")
_SHORT_SWITCH = re.compile(rf"(?:(?:what about|how about|and|for|in) )?{_BRANCH_NAME}")
_BRANCH_OVERVIEW = re.compile(
    rf"(?:(?:tell me|can you tell me|give me|show me|what|how|i want to know) )?(?:(?:about|are|is) )?(?:the )?"
    rf"(?:{_BRANCH_NAME} placements?|placements? (?:in|for|of) {_BRANCH_NAME})(?: at sru)?"
)
_CORE = re.compile(r"(?:how many (?:in )?|what about )?(?:cse core|core cse)(?: only)?")


def with_context(report: Answer, message: str, state: dict, history: list) -> Answer:
    """Refine only an already recognised programme answer using the last assistant turn."""
    key = report.program
    if not key or state.get("active_topic") != "placements" or not history:
        return report
    if history[-1].get("role") not in ("assistant", "model"):
        return report
    previous = history[-1].get("text") or ""
    text = " ".join(re.findall(r"\w+", message.casefold()))
    if ("students were placed" in previous or "distinct students placed" in previous) and (
            _SHORT_SWITCH.fullmatch(text) or _CORE.fullmatch(text)):
        return _outcome(key, "CSE" if _CORE.fullmatch(text) else None, "number of distinct students placed")
    if (_BRANCH_OVERVIEW.fullmatch(text) and state.get("placement_program") == key
            and (intro := _recruiter_summary(key)) and intro in previous
            and (internships := placements._internships(key))):
        return Answer(Reply(internships + "\n\n" + placements.PREP_QUESTION,
                            (_source(placements._PRESENTATION, "Internships by school · 2026"),),
                            chips=(TRAINING, PROFILE, STREAMS)), key)
    return report


def read(message: str, state: dict) -> Answer | None:
    """Restricted to public information. Leave actions, mixed intents and other years to the normal router."""
    if len(message) > 200 or re.search(r"[@₹]|https?://", message, re.I):
        return None
    text = " ".join(re.findall(r"\w+", message.lower().replace("placment", "placement").replace("therecruit", "the recruit")))
    text = re.sub(r"\bf(2026)\b", r"\1", text)
    topic = state.get("active_topic")
    active = topic == "placements"
    if re.search(r"\b(?:what about my|my (?:marks|score|rank)|i (?:got|scored)|admit|please book|"
                 r"visits?|brother|sister|daughter|son|wife|husband|instead|different|which is better|"
                 r"accommodation|transport|scholarship|policy|medical|loan|contact|guaranteed|why|safety)\b", text):
        return None
    if re.fullmatch(r"will my (?:child|son|daughter) (?:definitely |surely )?get (?:a )?(?:job|placement|placed)", text):
        return Answer(Reply("SRU provides placement training and interview preparation. A job isn’t guaranteed. "
                            "Each employer decides based on the student’s eligibility, skills and interview. "
                            "Would you like to see how students prepare?", _pages(4), chips=(TRAINING, STREAMS)))
    prompt = re.fullmatch(r"(?:would you like to explore )?internships (?:or|and) placement preparation for "
                          r"(?:b tech )?(cse|ece|eee|mechanical|civil)", text)
    if prompt:
        program = "btech_" + ("mech" if prompt[1] == "mechanical" else prompt[1])
        if count := placements._internships(program):
            return Answer(Reply(count + " CSSP prepares students through technical practice, aptitude and soft skills. "
                                "Which area would you like to explore?", _pages(4) +
                                (_source(placements._PRESENTATION, "Internships by school · 2026"),),
                                chips=("Technical skills", "Corporate skills", "Soft skills")), program)
    if re.fullmatch(r"(?:specific )?(?:placement (?:training|preparation) schedules? (?:or|and) )?"
                    r"internship role breakdowns? for (?:b tech )?cse 2027", text):
        return Answer(Reply("We don’t have a confirmed update from SR University on the 2027 CSE training "
                            "schedule or internship roles yet.", chips=("CSE placements", TRAINING)), "btech_cse")
    if placements.university_overview(message):
        return None
    if _EXCLUDE.search(text) or re.search(r"\b20(?!26\b|27\b)\d\d\b", text):
        return None
    if re.fullmatch(r"(?:who|which (?:cell|team|department)) (?:is responsible for|handles|coordinates|manages|"
                    r"looks after) (?:the )?(?:campus )?(?:placements?|recruitment)(?: at (?:sru|sr university))?", text):
        policy = quick_facts._lines(placements._POLICY, "coordinate all campus recruitment")
        if policy:
            return Answer(Reply(policy[0] + "\n\n" + placements.PREP_QUESTION,
                                (_source(placements._POLICY, "Placement coordination at SRU"),),
                                chips=(TRAINING, "Internships", STREAMS)))
    text = re.sub(r"\bcspp\b", "cssp", text)  # Common transposition of the placement centre acronym.
    text = re.sub(r"^(?:center|centre) for student services and placements(?: cssp)?$", "cssp", text)
    if answer := _incubator(text, topic == "srix") or _training(text, topic in {"cssp", "placements"}):
        return answer
    if "bridging classrooms with boardrooms" in text or text == "placement brochure logos":
        names = brochure._tables()["logos"]["text"].split("\n\n", 1)[-1]
        logos = ("**Bridging Classrooms with Boardrooms · 2026–27**\n\n"
                 "These organisations appear on SRU’s logo panel. For hiring details, choose a stream.\n\n" + names)
        return Answer(Reply(logos, _pages(3), chips=(STREAMS, TRAINING)))
    if re.fullmatch(r"(?:show |give |list )?(?:placement (?:results |details )?for )?all (?:placement )?streams"
                    r"(?: placement(?:s| details)?)?|(?:stream|branch) wise placements?(?: details)?", text):
        if active or "placement" in text:
            return _all_streams()
    if active and text in ("choose another branch", "explore by branch"):
        return Answer(Reply(placements.BRANCH_QUESTION, chips=tuple(placements.branch_options())))
    switch = active and _SHORT_SWITCH.fullmatch(text)
    if active and _CORE.fullmatch(text):
        return _branch("btech_cse", "profile", "CSE")
    if not _PLACEMENT.search(text) and not (active and (switch or text == PROFILE.lower() or _SPECIALISATION.search(message)
           or re.fullmatch(r"(?:cse|ece|eee|civil|mechanical|mech|mba|bba|mca|agriculture) branch", text))):
        return None
    if re.fullmatch(r"(?:b tech )?cse 2026 placements?(?: details| results)?", text):
        internships = placements._internships("btech_cse")
        if internships:
            return Answer(Reply(internships + " This count covers the whole school. "
                                "Are you looking for internship data or the 2026–27 CSE student profile?",
                                (_source(placements._PRESENTATION, "SRU October 2026 admissions presentation"),),
                                chips=(PROFILE, COMPANIES)), "btech_cse")
    if re.search(r"\b(?:2026|2027)\b", text) and "2026 2027" not in text and "2026 27" not in text:
        return None
    if re.fullmatch(r"(?:what is the |the )?highest (?:placement )?package (?:of |for |in )?2026 (?:20)?27", text):
        high = placements.single_stat("highest package 2026", "placements", structured=True)
        if high:
            return Answer(Reply(high + " This result is for the 2027 graduating batch.",
                                (_source(placements._POLICY, "SRU placement results by batch"),),
                                chips=("Highest package by year", STREAMS)))
    if len(set(re.findall(r"\b(?:cse|ece|eee|mechanical|civil|mba|bba|mca)\b", text))) > 1:
        return None
    key = brochure._programme(message)
    if re.search(r"\beee\b", text):
        key = "btech_eee"
    special = _SPECIALISATION.search(message)
    if special and brochure._AIML.search(message):
        if not re.search(r"\b(?:cse|ece|computer science|electronics)\b", text):
            if not ("placement" in text or active and re.fullmatch(r"ai (?:and )?ml|aiml", text)):
                return None
            return Answer(Reply("SRU lists AI & ML in both CSE and ECE. Which stream should I show?",
                                _pages(5, 6), chips=("CSE AI & ML placements", "ECE AI & ML placements")))
        key = "btech_ece" if re.search(r"\b(?:ece|electronics)\b", text) else "btech_cse"
    if active and special and key and re.fullmatch(r"(?:cyber ?security|data science|ai (?:and )?ml|aiml|vlsi) (?:cse|ece) table", text):
        text += " academic profile"
    if special and not re.search(r"\b(?:placements?|students?|profile|recruiters?)\b", text):
        if not (active and re.fullmatch(r"(?:b tech )?(?:cse |ece )?(?:aiml|ai (?:and )?ml|vlsi|cyber ?security|data science)", text)):
            return None
    if not key and re.search(r"\bagriculture\b", text):
        key = "bsc_agri"
    # Let the university-wide statistic and leaderboard keep their own scope.
    # Only a named stream or a branch-specific choice should select an employer list.
    if active and text in ("which companies", "who recruits", "which recruiters", "show the full recruiter list",
                           "full recruiter list", "what companies", "which companies recruit", "which companies hire"):
        # Bare company questions immediately after a branch answer retain that branch.
        key = state.get("placement_program") or state.get("active_program")
    # Short employer-list follow-ups can use the last placement branch, never a fee preference.
    if not key and re.search(r"\b(?:recruiters?|companies|employers|hire|hires|recruit)\b", text):
        if active and re.fullmatch(r"(?:who are (?:the )?|list (?:the )?|show (?:me )?(?:the )?)?"
                                   r"(?:recruiters|employers|companies)(?: for (?:it|this branch))?", text):
            key = state.get("placement_program")
        if not key and not re.search(r"\b(?:branch|stream|department|programme|course|my|for it)\b", text):
            return None
    if not key and active and not re.search(
            r"\b(?:bca|biotech|phd|chemical|bcom|bdes|food technology|at sru|at sr university|university wide|across sru|overall)\b", text):
        key = state.get("placement_program") or state.get("active_program")
    if key not in _TITLES:
        return None
    focus = None
    if special:
        focus = next((row for row in _rows(key) if re.sub(r"\W", "", row.lower()) ==
                      re.sub(r"\W|and", "", special[0].lower())), None)
        if not focus:
            return None
    if switch or (active and re.fullmatch(r"(?:cse|ece|eee|mechanical|mech|civil|mba|bba|mca|agriculture) branch", text)):
        if key in placements._SCHOOLS:
            return Answer(Reply(placements._branch_summary(key) + "\n\nWould you like internships or the full branch profile?",
                                (_source(placements._PRESENTATION, "SRU October 2026 admissions presentation"),),
                                chips=("Internships", "Full placement", COMPANIES)), key)
        return _branch(key, "overview")
    if key == "btech_cse" and re.search(r"\b(?:core cse|cse core)\b", text):
        focus = "CSE"
    asking_count = re.search(r"\b(?:how many|number|count|headcount|total)\b", text)
    # Questions about rows in the brochure describe an academic group.
    # An explicit hiring outcome must still pass through the separate guard below.
    if (asking_count and re.search(r"\bstudents?\b", text)
            and re.search(r"\b(?:mentioned|listed|shown|profile|table)\b", text)
            and not re.search(r"\b(?:placed|hired|selected|jobs?|salary|median|offers?|rate|percentage|recruiters?|companies)\b", text)
            and set(text.split()) <= set("""
                how many what is the number of total are were students student mentioned listed shown in
                placement statistics report brochure table profile for cse ece eee civil mechanical engineering
                mca mba bba agriculture b tech 2026 2027 27
            """.split())):
        return _branch(key, "profile", focus)
    if (re.search(r"\b(?:placed|hired|placement rate|placement percentage|median|selected|got jobs?)\b", text)
            or (asking_count and re.search(r"\bplacements?\b", text)
                and not re.search(r"\b(?:recruiters?|companies|offers?|students? in the profile)\b", text))):
        if asking_count or re.search(r"\b(?:rate|percentage|median)\b", text):
            if "median" in text and re.search(r"\b(?:placed|hired|selected)\b", text):
                metric = "median salary or the number of distinct students placed"
            else:
                metric = ("median salary" if "median" in text else "placement rate" if re.search(r"rate|percentage", text)
                          else "number of distinct students placed")
            # A specific employer, year or pay threshold needs its own evidence.
            if not set(text.split()) <= set("""
                how many students student of the there were are got has have been placed actually selected hired jobs job
                distinct unique total count headcount what is was number no percentage rate median salary placements
                placement package for at sru university sr please in tell me i mean only not offers from and did get
                b tech cse ece eee civil mechanical mech engineering bba mba mca agriculture b sc computer science
                core ai ml cybersecurity cyber security data vlsi 2026 2027 27 batch branch department
            """.split()):
                return None
            return _outcome(key, focus, metric)
        return None
    branch_high = re.fullmatch(r"(?:what is the )?(?:(?:branch|mechanical|mech|ece|eee|civil|cse|mba|bba) )?"
                               r"highest package(?: (?:in|for) (?:mechanical|mech|ece|eee|civil|cse|mba|bba))?", text)
    if branch_high and (active or brochure._programme(message)) and (high := _high(key)):
        return Answer(Reply(high + "\n\nWould you like to see SRU’s university-wide highs by year?",
                            (_source(placements._PRESENTATION, "SRU October 2026 admissions presentation"),),
                            chips=("Highest package by year", COMPANIES)), key)
    if re.search(r"\b(?:highest|average|avg|offers?|salary|salaries|stipend|internships?|package|training|preparation|"
                 r"companies visited|pay|recruitment process|how to|should|will|does|can i)\b", text):
        return None
    if re.search(r"\b(?:stats|statistics|highlights|numbers|figures|record)\b", text):
        return _branch(key, "full", focus)
    if re.search(r"\b(?:recruiters?|companies|employers|hire|hires|recruit)\b", text):
        return _branch(key, "recruiters", focus)
    if text == PROFILE.lower() or re.search(
            r"\b(?:academic profile|throughout|score bands|total (?:no of |number of )?students|"
            r"how many (?:cse |ece |eee |mechanical |civil |mba |bba |mca )?students(?: are there)?(?: in|$))\b", text):
        return _branch(key, "profile", focus)
    if (re.fullmatch(r"(?:(?:show|give|tell) (?:me )?)?full placements?(?: details| report)?(?: for (?:my )?branch)?", text)
            or ("full placement" in text and brochure._programme(message))):
        return _branch(key, "full", focus)
    if focus or (re.search(r"\bplacements?\b", text) and re.search(r"\b(?:details|results|2026|2027|indetaid)\b", text)
                 and brochure._programme(message)):
        return _branch(key, "overview", focus)
    if _BRANCH_OVERVIEW.fullmatch(text):
        return _branch(key, "overview", focus)
    return None
