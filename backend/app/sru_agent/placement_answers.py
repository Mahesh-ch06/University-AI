"""Fast public answers from the dated SRU placement tables, with short contextual choices."""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import fact_service, placement_brochure as brochure, placements, quick_facts
from .focused_answers import Reply, _source

STREAMS = "All placement streams"
PROFILE = "Student profile by marks"
COMPANIES = "Branch recruiters"
TRAINING = "Placement training"
ENGINEERING_AVERAGE = "Engineering average package"
_SPECIALISATION = re.compile(r"\b(ai\s*(?:and|[&/])?\s*ml|cyber\s*security|data science|vlsi)\b", re.I)
_PLACEMENT = re.compile(r"\b(?:placements?|placement details|recruiters?|companies|employers|academic profile|"
                        r"students?|score bands|packages?|ctc|salary|placed|throughout|hiring|recruits?|hired?|hires|got jobs?|selected)\b")
_EXCLUDE = re.compile(r"\b(?:fees?|scholarships?|admission\w*|eligible|eligibility|criteria|mandatory|"
                      r"apply|guarantee\w*|assured|backlogs?|cgpa|syllabus|hostel|refund|payment|versus|vs|compare|"
                      r"campus drive|on campus|off campus|international|abroad|schedule\w*|roles?|deadline\w*|"
                      r"computer lab|faculty|cutoff|cut off|seats?|requirements?|contact)\b")
_TITLES = {"btech_cse": "CSE", "btech_ece": "ECE", "btech_eee": "EEE", "btech_mech": "Mechanical",
           "btech_civil": "Civil", "mtech": "M.Tech", "mca": "MCA", "mba": "MBA", "bba": "BBA",
           "bsc_agri": "B.Sc. Agriculture"}


PROGRAMMES = frozenset(_TITLES)      # the courses with verified placement information


@dataclass(frozen=True)
class Answer:
    reply: Reply
    program: str | None = None
    topic: str = "placements"
    overview: bool = False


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
    if key == "btech_ece":
        # The October presentation predates the higher offer in the placement policy.
        prefix = "**Electronics & Communication Engineering**:"
        for line in quick_facts._lines(placements._POLICY, prefix):
            if line.startswith(prefix) and (match := re.search(r"highest (₹[\d.]+ LPA) \(([^)]+)\)", line)):
                return f"SRU’s ECE placement summary lists a high of **{match[1]}** at {match[2]}."
        return ""
    high, _ = placements.school_packages(key)
    if high:
        return f"SRU’s October 2026 presentation reports a high of **{high}** for {placements._SCHOOLS[key]}."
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
    limit = 7 if key == "btech_cse" else 3
    names = examples.split(", ")[:limit] if examples else []
    if len(names) < 3:
        return lead
    count = re.search(r"\*\*([\d,]+\+ recruiters)\*\*", lead)
    scope = "MBA and BBA together" if group == "mba_bba" else _TITLES[key]
    listed = f"**{count[1]}**" if count else "recruiters"
    return f"SRU lists {listed} for **{scope}**, including {', '.join(names[:-1])} and {names[-1]}."


def _outcome(key: str, focus: str | None, metric: str, quoted: str = "") -> Answer:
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
    sources = _pages(table["page"])
    combined = metric == "average package" and key.startswith("btech_") and fact_service.engineering_average()
    if combined:
        # The combined figure is never the answer for one branch. Say it exists; the chip shows it under its own name.
        body = (f"SR University hasn’t confirmed an **average package** for **{subject}** on its own. "
                "It reports one combined average for all engineering branches.")
    rate = fact_service.reported_campus_rate() if quoted and metric == "placement rate" else None
    if rate and quoted in rate.metadata["overview"]:
        body = (f"SR University hasn’t confirmed a **placement rate** for **{subject}**. The **{quoted}** on SRU’s placements page is a headline for the whole "
                "university. The page doesn’t say which branches, batch or students were counted.")
        sources += (_source(rate.fact_id, rate.source),)
    summary = _recruiter_summary(key)
    if summary and not focus and metric.endswith("students placed"):
        body += "\n\n" + summary
    chips = ((ENGINEERING_AVERAGE,) if combined else ()) + ((COMPANIES,) if summary else ()) + (PROFILE, TRAINING)
    return Answer(Reply(body, sources, chips=chips[:3]), key)


def _sru_comparison(key: str) -> str:
    """Keep university results out of branch-specific salary lookups and the academic tables."""
    data = placements.highlights("overview")
    if not data:
        return ""
    latest = data["years"][0]  # The same descending, dated series used by the campus card.
    record = next((row for row in data["years"] if row["package"] == data.get("highest")), None)
    lines = []
    if record:
        label = "Highest and latest package" if latest == record else "Highest package"
        lines.append(f"- {label} · **{record['package']}** at {record['company']} ({record['year']})")
    if latest != record:
        lines.append(f"- Latest high · **{latest['package']}** at {latest['company']} ({latest['year']})")
    if data["includes_internships"]:
        lines.append("\nBoth highs include internships." if len(lines) == 2 else "\nThis package includes an internship.")
    if key == "btech_cse" and data.get("average"):
        lines.append(f"\n**Engineering average** · **{data['average']}** across all engineering branches.")
    title = "**Across SRU**" + (f" · **{data['offers']} job offers**" if data.get("offers") else "")
    return title + "\n\n" + "\n".join(lines)


def _recruiter_question(key: str) -> str:
    scope = "MBA and BBA" if key in ("mba", "bba") else _TITLES[key]
    return f"Would you like to see all the {scope} recruiters in the brochure?"


def recruiter_invitation(key: str, previous: str) -> bool:
    return key in _TITLES and previous.endswith(_recruiter_question(key))


def branch_overview(key: str, focus: str | None = None, *, full: bool = False, repeat: bool = False) -> Answer | None:
    """Build one summary for typed questions, branch choices and the programme menu."""
    if key not in _TITLES:
        return None
    label = _TITLES[key]
    tables = brochure._tables()
    group = "mba_bba" if key in ("mba", "bba") else key
    recruiters = tables["recruiters"].get(group)
    featured = tables["featured_offers"]
    examples = featured.get(key, [])
    pages = [tables["academic_profiles"][key]["page"]]
    sources = []
    stream = f"{label} · {focus}" if focus and focus != label else label
    parts = [f"**{stream} placements**"]
    if focus:
        parts.append(f"These offers and recruiters cover **{label}** as a whole.")
    if examples:
        pages.append(featured["page"])
        selected = examples if full or repeat else examples[:1]
        parts.append(f"**{featured['batch']} batch** · " + " ".join(selected))
    high, average = placements.school_packages(key)
    internships = placements._internships(key)
    if high or average or internships:
        sources.append(_source(placements._PRESENTATION, "SRU October 2026 admissions presentation"))
    # The ECE student offer above is higher than the older presentation's high.
    # Keep the dated average. Do not describe the older value as a current maximum.
    figures = []
    if high and key != "btech_ece":
        figures.append(f"the highest package was **{high}**")
    if average:
        figures.append(f"the average was **{average}**")
    if figures:
        scope = "the School of Business" if group == "mba_bba" else placements._SCHOOLS[key]
        parts.append(f"According to SRU’s October 2026 presentation, {' and '.join(figures)} for {scope}.")
    if internships:
        parts.append(internships)
    if recruiters:
        parts.append(recruiters["text"] if full else _recruiter_summary(key))
    else:
        parts.append(f"SRU’s brochure gives no separate {label} package figures or recruiter list.")
    if key == "btech_cse" or not (high or average or examples):
        if comparison := _sru_comparison(key):
            parts.append(comparison)
            sources.append(_source(placements.PACKAGES, "SRU yearly highs, engineering average and job offers"))
    if key == "btech_cse" and internships and (full or repeat):
        for line in quick_facts._lines(placements._PRESENTATION, "**Highest internship**"):
            if line.startswith("**Highest internship**: "):
                parts.append("**SRU’s highest internship stipend** · ₹" + line.split(": ", 1)[1])
    if full or focus:
        count = _rows(key)[focus][0] if focus else _total(key)
        parts.extend([f"**Academic profile · 2026–27** · **{count:,} students**", _profile(key, focus)])
    if repeat or full or not recruiters:
        parts.append(placements.PREP_QUESTION)
        choices = (TRAINING, STREAMS)
    else:
        parts.append(_recruiter_question(key))
        choices = (COMPANIES, "Internships" if internships else TRAINING, STREAMS)
    reply = Reply("\n\n".join(parts), _pages(*pages) + tuple(sources), chips=choices)
    return Answer(reply, key, overview=not full and not focus)


def _branch(key: str, intent: str, focus: str | None = None) -> Answer:
    label = _TITLES[key]
    table = brochure._tables()["academic_profiles"][key]
    group = "mba_bba" if key in ("mba", "bba") else key
    recruiters = brochure._tables()["recruiters"].get(group)
    sources = _pages(table["page"])
    if intent == "recruiters":
        if not recruiters:
            return Answer(Reply(f"SR University hasn’t confirmed a separate recruiter list for **{label}**.", sources), key)
        text = recruiters["text"].split(" It gives no ")[0].split(" The brochure gives no ")[0]
        text += "\n\nWould you like the student profile or placement training details?"
        choices = (PROFILE, TRAINING, STREAMS)
    else:
        text = f"**{label} · 2026–27**\n\n" + _profile(key, focus)
        text += "\n\nWhich stream would you like to check next?"
        choices = ((COMPANIES,) if recruiters else ()) + (STREAMS, TRAINING)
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


_BRANCH_NAME = (r"(?:b ?tech )?(?:cse|cs|ece|eee|computer science(?: and engineering)?(?: cse)?|"
                r"electronics (?:and )?communication|electrical (?:and )?electronics|mech(?:anical)?|"
                r"(?:b ?sc (?:hons )?)?agri(?:culture)?|civil|bba|mba|mca|m ?tech(?: cse)?)(?: engineering)?")
_SHORT_SWITCH = re.compile(rf"(?:(?:what about|how about|and|for|in) )?{_BRANCH_NAME}(?: branch)?")


def _switches_branch(message: str, text: str) -> bool:
    """"What about CSE?", "I am asking about CSE only": the last placement question, now for this branch."""
    from . import followups
    if _SHORT_SWITCH.fullmatch(text):
        return True
    # Only a plain branch: "B.Tech CSE AIML" names a specialisation, which has its own figures.
    left = [w for w in re.sub(r"\bi m\b", "i am", text).split() if w not in followups._FOLLOW_UP_FILLER | followups._NARROWING]
    return bool(_SHORT_SWITCH.fullmatch(" ".join(left)) and followups._only_names_a_programme(message))


_BRANCH_OVERVIEW = re.compile(
    rf"(?:(?:tell me|can you tell me|give me|show me|what|how|i want to know) )?(?:(?:about|are|is) )?(?:the )?"
    rf"(?:latest |only )?(?:{_BRANCH_NAME} (?:branch )?placements?|placements? (?:in|for|of) {_BRANCH_NAME})"
    rf"(?: at sru| only| please| overview)?"
)
_COMBINED = set("""
    what whats are is the s how show give tell me with about please and at of for in my this branch
    stream details results latest highest high top average avg package packages placement placements
    ctc salary recruiters companies internships include including also
""".split())


def _combined_overview(text: str) -> bool:
    """Only combine known placement topics. A named employer, threshold or second subject needs retrieval."""
    rest, branches = re.subn(rf"\b{_BRANCH_NAME}\b", "", text)
    words = set(rest.split())
    if branches > 1 or not words <= _COMBINED:
        return False
    if {"latest", "highest"} <= words and text.split().count("highest") > 1:
        return True
    topics = ({"highest", "high", "top"}, {"average", "avg"}, {"recruiters", "companies"}, {"internships"})
    return sum(bool(words & topic) for topic in topics) >= 2 or (
        bool(words & {"placement", "placements"}) and bool(words & {"packages", "recruiters", "companies", "internships"}))


_CORE = re.compile(r"(?:how many (?:in )?|what about )?(?:cse core|core cse)(?: only)?")


_WHICH_PART = ("You’ve seen the main **{} placement** figures. Which part should I go into: the branch recruiters, "
               "internships or placement training?")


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
            _switches_branch(message, text) or _CORE.fullmatch(text)):
        return _outcome(key, "CSE" if _CORE.fullmatch(text) else None, "number of distinct students placed")
    if (report.overview and state.get("placement_program") == key
            and report.reply.text.split("\n", 1)[0] in previous and placements.PREP_QUESTION not in previous):
        return branch_overview(key, repeat=True)
    if report.overview and state.get("placement_program") == key:
        # The same question a third time: the figures were not what they needed. Ask once, then show something new.
        if placements.PREP_QUESTION in previous:
            return Answer(Reply(_WHICH_PART.format(_TITLES[key]), report.reply.sources,
                                chips=(COMPANIES, "Internships", TRAINING)), key)
        if previous == _WHICH_PART.format(_TITLES[key]):
            return _branch(key, "recruiters")
    return report


_HIRED = re.compile(r"\b(?:placed|hired|recruit(?:s|ed|ers?|ing|ment)?|compan(?:y|ies)|packages?|job offers?)\b", re.I)


def completed(message: str, plan, state: dict) -> tuple[str, Answer | None]:
    """"What about the previous year?" goes on with the last placement question (docs/130, SB-12). The reading step has
    written it out ("What was the highest package at SRU in 2025?"); here it gets its branch and, when SRU has confirmed
    one, its verified answer. ("", None) when the message is about something else, or says it all by itself."""
    from . import understanding
    asked = plan.resolved if isinstance(plan, understanding.Understanding) else ""
    if (not asked or state.get("active_topic") != "placements" or len(plan.asks) + len(plan.additional) > 1
            or _HIRED.search(message) or placements.is_placement(message)
            or not (_HIRED.search(asked) or placements.is_placement(asked))):
        return "", None
    answer = read(asked, state)
    if not answer and (stat := placements.single_stat(asked, "placements", structured=True)):
        answer = Answer(Reply(stat, (_source(placements.PACKAGES, "SRU yearly highs, engineering average and job offers"),)))
    return asked, answer


_POLICY = "05_career_and_placement_policy.md"
_CELL = re.compile(r"\b(?:(?:training (?:and )?)?placements? (?:cell|office|department|dept|team|centre|center|block|building|room)|cssp(?: office)?)\b")
_WHERE = re.compile(r"\b(?:where|location|located|address|which (?:block|building|floor)|find|reach|ekkada|yekkada|kahan?|kidhar|kuthe)\b")
_AROUND_IT = frozenset("""the a is are s in on at of to for sru srus sr university college campus our your this exactly can could do does how i we you me
please tell show know want need get go see and situated present undi undhi untundi hai h hain lo mein me andi cheppandi batao bro sir madam""".split())


def _asks_where_the_cell_is(text: str) -> bool:
    """"Where is the placement cell?": where it is, and nothing else. Any other word leaves the message to the rest."""
    if not (_CELL.search(text) and _WHERE.search(text)):
        return False
    return not set(_WHERE.sub(" ", _CELL.sub(" ", text)).split()) - _AROUND_IT


def _cell_location() -> tuple[str, str] | None:
    """("SRiX Block", "1st floor"), from the career and placement policy in the handbook."""
    from . import quick_facts
    line = " ".join(quick_facts._lines(_POLICY, "Placement Cell Location")[:1])
    found = re.search(r"Location\W*\s([\w ]+ Block),\s*(\d+\w\w) Floor", line, re.I)
    return (found[1].strip(), f"{found[2]} floor") if found else None


def read(message: str, state: dict) -> Answer | None:
    """Restricted to public information. Leave actions, mixed intents and other years to the normal router."""
    if len(message) > 200 or re.search(r"[@₹]|https?://", message, re.I):
        return None
    text = " ".join(re.findall(r"\w+", message.lower().replace("placment", "placement").replace("therecruit", "the recruit")))
    text = re.sub(r"\bf(2026)\b", r"\1", text)
    text = re.sub(r"\b(?:plasement|placemnt|placemet)(s?)\b", r"placement\1", text)
    text = re.sub(r"\bhigest\b", "highest", text)
    text = re.sub(r"\b(?:recurers|recruitors|recruters)\b", "recruiters", text)
    topic = state.get("active_topic")
    active = topic == "placements"
    if re.fullmatch(r"(?:(?:show|see|explore|tell me|view) )?(?:me )?(?:the )?(?:branch ?wise placements?|"
                    r"placements? (?:by|for (?:each|every|all)) (?:branch|branches|course|programme|stream)s?|"
                    r"placements? branch ?wise)", text):
        return Answer(Reply(placements.BRANCH_QUESTION, chips=tuple(placements.branch_options())))
    if re.fullmatch(r"(?:the )?(?:combined |overall )?engineering average(?: package)?", text) and (
            average := placements.average_statement()):
        # The figure for all branches together, asked for by its own name, whatever branch was discussed before.
        return Answer(Reply(average, (_source(placements.PACKAGES, "SRU yearly highs, engineering average and job offers"),),
                            chips=(COMPANIES, STREAMS)))
    if (re.fullmatch(r"(?:what(?: s| is) |tell me )?(?:the )?(?:sru s |sru |overall |university wide )?"
                     r"(?:campus )?placement (?:rate|percentage)(?: (?:at|of|for) (?:sru|sr university))?", text)
            and (not (state.get("placement_program") or state.get("active_program"))
                 or re.search(r"\b(?:sru|overall|university)\b", text))):
        if rate := fact_service.reported_campus_rate():
            return Answer(Reply(rate.metadata["overview"], (_source(rate.fact_id, rate.source),),
                                chips=(TRAINING, COMPANIES)))
    if _asks_where_the_cell_is(text) and (spot := _cell_location()):
        return Answer(Reply(f"SRU’s placement cell is on the **{spot[1]} of the {spot[0]}**. You can also email the team at "
                            f"**{brochure._tables()['contact']['email']}**.",
                            (_source(_POLICY, "Career and placement policy"),), chips=(TRAINING, STREAMS)))
    if re.fullmatch(r"(?:sru )?(?:placements?(?: cell| office| team)?|cssp) (?:contact(?: details)?|email)|"
                    r"how (?:do|can) i contact (?:the )?(?:placement (?:team|cell|office)|cssp)", text):
        contact = brochure._tables()["contact"]
        return Answer(Reply(f"You can email SRU’s placement team at **{contact['email']}**.",
                            (_source(contact["url"], "SR University placement team"),), chips=(TRAINING, STREAMS)))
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
    if re.fullmatch(r"(?:and |what about |how about |how are |show me |tell me about )?(?:the )?placements?"
                    r"(?: (?:for|in) (?:my|this) (?:branch|course|stream))?", text):
        menu = state.get("dialogue") or {}
        selected = state.get("placement_program") if active else None
        if not selected and menu.get("step") == "program_aspect":
            selected = menu.get("program")
        selected = selected or state.get("active_program")
        if selected in _TITLES:
            return branch_overview(selected)
    switch = active and _switches_branch(message, text)
    if active and _CORE.fullmatch(text):
        return _branch("btech_cse", "profile", "CSE")
    combined = _combined_overview(text)
    if not (_PLACEMENT.search(text) or combined or (active and (
            switch or text == PROFILE.lower() or _SPECIALISATION.search(message)))):
        return None
    if re.fullmatch(r"(?:b ?tech )?(?:cse 2026 (?:batch )?placements?|cse placements? (?:for )?2026(?: batch)?|"
                    r"2026 (?:batch )?cse placements?)(?: details| results)?", text):
        return branch_overview("btech_cse")
    if re.search(r"\b(?:2026|2027)\b", text) and "2026 2027" not in text and "2026 27" not in text:
        return None
    if re.fullmatch(r"(?:what is the |the )?highest (?:placement )?package (?:of |for |in )?2026 (?:20)?27", text):
        high = placements.single_stat("highest package 2026", "placements", structured=True)
        if high:
            return Answer(Reply(high + " This result is for the 2027 graduating batch.",
                                (_source(placements._POLICY, "SRU placement results by batch"),),
                                chips=("Highest package by year", STREAMS)))
    if len(set(re.findall(r"\b(?:cse|ece|eee|mech(?:anical)?|civil|mba|bba|mca|agri(?:culture)?)\b", text))) > 1:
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
    if not key and not combined and re.search(r"\b(?:recruiters?|companies|employers|hire|hires|recruit)\b", text):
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
    if switch:
        return branch_overview(key)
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
        quoted = re.search(r"\b\d{1,3}(?:\.\d+)?\s*%", message)
        if asking_count or quoted or re.search(r"\b(?:rate|percentage|median)\b", text):
            if "median" in text and re.search(r"\b(?:placed|hired|selected)\b", text):
                metric = "median salary or the number of distinct students placed"
            else:
                metric = ("median salary" if "median" in text else "placement rate" if quoted or re.search(r"rate|percentage", text)
                          else "number of distinct students placed")
            # A specific employer, year or pay threshold needs its own evidence.
            if not set(text.split()) <= set("""
                how many students student of the there were are got has have been placed actually selected hired jobs job
                distinct unique total count headcount what is was number no percentage rate median salary placements
                placement package for at sru university sr please in tell me i mean only not offers from and did get
                b tech cse ece eee civil mechanical mech engineering bba mba mca agriculture b sc computer science
                just want exactly exact figure value current currently this year true it s that all every do does be will
                correct right really claim claims people every one
                core ai ml cybersecurity cyber security data vlsi 2026 2027 27 batch branch department
            """.split()) | ({re.match(r"\d+", quoted[0])[0]} if quoted else set()):
                return None
            return _outcome(key, focus, metric, quoted[0].replace(" ", "") if quoted else "")
        return None
    if combined:
        return branch_overview(key, focus)
    if (re.search(r"\b(?:avg|average|mean) ", text) and set(text.split()) <= set("""
            what is the s are was tell me i mean meant want only just please in for of at sru sr university and on it
            avg average package packages ctc salary placement placements figure number current usually get students
            b tech cse cs ece eee civil mechanical mech engineering branch bba mba mca agriculture sc hons computer science
            """.split()) and re.search(r"\b(?:packages?|ctc|salary|placements?)\b", text)):
        if average := placements._school_average(key):
            return Answer(Reply(average, (_source(placements._PRESENTATION, "SRU October 2026 admissions presentation"),),
                                chips=(COMPANIES, TRAINING)), key)
        return _outcome(key, focus, "average package")
    branch_high = re.fullmatch(rf"(?:what is the )?(?:(?:branch|{_BRANCH_NAME}) )?"
                               rf"(?:latest )?highest (?:package|ctc)(?: (?:in|for|of) {_BRANCH_NAME})?", text)
    if branch_high and (active or brochure._programme(message)):
        if key == "btech_cse":
            if "latest" in text:
                return branch_overview(key)
            examples = brochure._tables()["featured_offers"]
            return Answer(Reply(f"SRU highlights this individual **CSE** offer from the {examples['batch']} batch. "
                                + examples[key][0] + " This example alone can’t establish the CSE record.",
                                _pages(examples["page"]), chips=("Highest package by year", COMPANIES)), key)
        if high := _high(key):
            source = (_source(placements._POLICY, "SRU ECE placement summary") if key == "btech_ece" else
                      _source(placements._PRESENTATION, "SRU October 2026 admissions presentation"))
            return Answer(Reply(high + "\n\nWould you like to see SRU’s university-wide highs by year?",
                                (source,), chips=("Highest package by year", COMPANIES)), key)
        return _outcome(key, focus, "highest package")
    if re.search(r"\b(?:highest|average|avg|offers?|salary|salaries|stipend|internships?|package|training|preparation|"
                 r"companies visited|pay|recruitment process|how to|should|will|does|can i)\b", text):
        return None
    if re.search(r"\b(?:stats|statistics|highlights|numbers|figures|record)\b", text):
        return branch_overview(key, focus, full=True)
    if re.search(r"\b(?:recruiters?|companies|employers|hire|hires|recruits?)\b", text):
        return _branch(key, "recruiters", focus)
    if text == PROFILE.lower() or re.search(
            r"\b(?:academic profile|throughout|score bands|total (?:no of |number of )?students|"
            r"how many (?:cse |ece |eee |mechanical |civil |mba |bba |mca )?students(?: are there)?(?: in|$))\b", text):
        return _branch(key, "profile", focus)
    if (re.fullmatch(r"(?:(?:show|give|tell) (?:me )?)?full placements?(?: details| report)?(?: for (?:my )?branch)?", text)
            or ("full placement" in text and brochure._programme(message))):
        return branch_overview(key, focus, full=True)
    if focus or (re.search(r"\bplacements?\b", text) and re.search(r"\b(?:details|results|2026|2027|indetaid)\b", text)
                 and brochure._programme(message)):
        return branch_overview(key, focus)
    if _BRANCH_OVERVIEW.fullmatch(text) or re.fullmatch(r"(?:ME|CE) placements?[.!? ]*", message):
        return branch_overview(key, focus)
    return None
