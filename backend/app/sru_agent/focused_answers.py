"""Narrow, read-only questions that otherwise look like a course or fee selection.

Do not change applicant state, consume a confirmation or calculate a price here.
A compound request requires coverage of every part before taking this shortcut.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import quote

from . import campus_facts, campus_life, config, conversation, education_loans, eligibility, fact_service, fee_intake, fee_journey, fees, guidance, library, programme_catalogue, quick_facts, wording

_CAMPUS = "01_campus_life_and_facilities.md"
_HOSTEL = "04_hostels_rules_and_discipline_code.md"
CAREER_POLICY = "05_career_and_placement_policy.md"
_CURRICULUM = "06_curricula_and_course_structures.md"
_VERIFIED = "09_verified_sru_facts.md"
_PLACES = "place_phrases"
_VISITS = "12_strengths_faculty_and_visits_nov2026.md"
_ACTIVITIES = "15_events_clubs_and_student_life_nov2026.md"
_ACADEMIC = "02_academic_regulations_and_examinations.md"
_FEES = "08_admissions_fees_scholarships_and_eligibility.md"
_INTERNATIONAL = "17_international_engineering_programme_iep_2026.md"
_SCHEME = re.compile(r"(?:check (?:my )?)?pm[ -]?vidya[ -]?la(?:x|ksh)mi eligibility[?.! ]*", re.I)
_FEES_WORD = re.compile(r"\b(?:fees?|cost|tuition|price|payable|charges?)\b", re.I)
_PHD = re.compile(r"\b(?:[a-z]{2,8})?ph\.?\s*d\.?(?=\b|program|parttime|fulltime|fee)|\bdoctorate\b", re.I)
_COURSE = re.compile(r"\b(?:[bm]\.?\s*tech|bba|mba|mca|bca|[bm]\.?\s*sc|ug|pg)\b", re.I)
_ACTION = re.compile(r"\b(?:call ?back|call me|register|apply|book|cancel|remove|add|change|switch|"
                     r"concessions?|scholarships?|refunds?|discounts?|marksheet|rank|compare)\b|[%₹@]", re.I)


@dataclass(frozen=True)
class Reply:
    text: str
    sources: tuple[dict, ...] = ()
    localised: bool = False
    chips: tuple[str, ...] = ()


def _source(document: str, title: str) -> dict:
    return {"document_id": document, "title": title}


def _office_holders() -> dict[str, Reply]:
    """Index unambiguous titles in the bundled public FAQ once per deployment."""
    path = quick_facts._HANDBOOK.parent / "SRU Agentic AI.docx"
    if not path.is_file():
        return {}
    try:
        from scripts.parse_university_docx import parse_university_docx
        entries = parse_university_docx(path)
    except Exception:
        logging.getLogger(__name__).warning("Leadership FAQ unavailable, using standard search")
        return {}
    offices: dict[str, list[Reply]] = {}
    for row in entries:
        if row.section != "Leadership":
            continue
        title = re.fullmatch(r"who is the ((?:senior director|director|dean) of [a-z &]+)\?",
                             row.question.casefold())
        if not title or not 1 <= len(row.answer) <= 320:
            continue
        source = _source("faq:leadership:" + title[1].replace(" ", "-"), "University FAQ — Leadership")
        if row.page_url:
            source["page_url"] = row.page_url
        offices.setdefault(title[1], []).append(Reply(row.answer, (source,)))
    return {role: answers[0] for role, answers in offices.items() if len(answers) == 1}


_OFFICE_HOLDERS = _office_holders()
_BROAD_CONCERN = re.compile(
    r"(?:(?:why is|is) (?:sru|sr university) (?:so |really )?bad(?: for me)?|"
    r"(?:what (?:are|would be) (?:the )?)?(?:downsides|drawbacks|disadvantages|cons) "
    r"(?:of|at|to) (?:joining |studying at )?(?:sru|sr university))[ ?.]*", re.I)


def _office(text: str) -> Reply | None:
    """Limit direct answers to a complete role, never a name, contact or partial match."""
    role = re.sub(r" (?:at|of|in) (?:sru|sr university)$", "", text.rstrip(" ?."))
    role = re.sub(r"^(?:who is (?:the )?)?(?:(?:sru|sr university)(?:'s)? )?", "", role)
    if re.fullmatch(r"(?:(?:who (?:leads|heads|runs)|(?:senior )?director of|head of|in charge of) "
                    r"(?:the )?admissions?(?: office| department)?|admissions? (?:head|director))", role):
        role = "senior director of admissions and marketing"
    return _OFFICE_HOLDERS.get(role)


def _scheme() -> Reply:
    fact = education_loans._fact(education_loans.PM_FACT)
    if fact and fact.verification_status == "verified" and fact_service._is_active(fact):
        meta = fact.metadata or {}
        listed = any(item.get("status") == "verified" for item in meta.get("qhei_listings", []))
        if listed and (meta.get("scheme_terms") or {}).get("merit_admission_only"):
            return Reply("SR University is listed for **PM-Vidyalaxmi**. The key question is how you got your seat. "
                         "The scheme requires merit-based admission. Check the admission route on your allotment "
                         "letter with the portal and bank. The bank decides whether to approve the loan.",
                         (_source(education_loans.PM_FACT, "PM-Vidyalaxmi eligibility"),))
    return Reply("I can't verify the current PM-Vidyalaxmi criteria. Check the institution list and the "
                 "admission route on your allotment letter with the scheme portal and your bank.")


def _evening_departure() -> Reply:
    """The approved transport record flags two different evening departure times."""
    fact = fact_service.get_fact("fact.campus.transport")
    if fact and fact.verification_status == "verified" and fact_service._is_active(fact):
        meta = fact.metadata or {}
        conflict = meta.get("conflict") or ""
        times = re.findall(r"\b\d{1,2}:\d{2} PM\b", conflict)
        if "evening departure" in conflict and len(set(times)) == 2 and len(times) == 2:
            contact = f" at **{meta['contact_email']}**" if meta.get("contact_email") else ""
            return Reply(f"SRU lists two different evening bus departure times, **{times[0]}** and **{times[1]}**. "
                         f"Please confirm your route’s return time with the transport office{contact} before travelling.",
                         (_source(fact.fact_id, "Campus bus departure times"),))
    return Reply("I can’t confirm the current evening bus departure time. "
                 "Please check your return time with the transport office.")


def _routes(asked: str = "", *, overview: bool = False) -> Reply:
    line = " ".join(quick_facts._lines(_CAMPUS, "**Routes**")[:1])
    routes = re.search(r"Operates (.+?) covering .*?tri-cities \(([^)]+)\) and neighboring towns: ([^.]+)\.", line)
    if not routes:
        return Reply("I can't confirm the current bus routes. Ask the transport office for the nearest pickup "
                     "point and return time for your locality.")
    days, cities, towns = routes.groups()
    listed = [t.strip() for t in re.split(r",|\band\b", f"{cities}, {towns}") if t.strip()]
    spelled = re.sub(r"\bhanumakonda\b", "hanamkonda", asked, flags=re.I)
    here = [t for t in listed if re.search(rf"\b{re.escape(t)}\b", spelled, re.I)]
    if here and len(here) > len(re.findall(r"\b(?:or|and)\b|,", spelled)):
        # "Is there a bus from Karimnagar?": yes, for that town, instead of the whole list. With a town beside it that
        # is not listed ("Karimnagar or Siddipet"), the whole list says so.
        same = days == wording.line("weekdays", english=True, book=_PLACES)[0]   # only these days have a translation
        text, native = wording.line("bus_from", book=_PLACES, towns=", ".join(here), english=not same,
                                    days=wording.line("weekdays", book=_PLACES)[0] if same else days)
        return Reply(text, (_source(_CAMPUS, "Campus transport routes"),), native)
    next_step = ("Ask the transport office for the closest boarding point and return time." if overview else
                 "For any other town, service is unconfirmed. Ask the transport office for the closest "
                 "boarding point and return time before planning your commute.")
    return Reply(f"SRU buses run **{days}**. The listed routes cover {cities}, {towns}. " + next_step,
                 (_source(_CAMPUS, "Campus transport routes"),))


def _course_list(text: str) -> Reply | None:
    """Resolve every item against the current catalogue, without choosing one for the applicant."""
    if not programme_catalogue.is_availability_question(text):
        return None
    items = [part.strip() for part in re.split(r"\s*,\s*(?:(?:or|and)\s+)?|\s+(?:or|and)\s+", text) if part.strip()]
    if not 2 <= len(items) <= conversation.MAX_ASKS:
        return None
    policy = fees.load_data()
    if not policy.get("verified"):
        return None
    listed, missing = [], []
    for item in items:
        miss = programme_catalogue.not_on_card(item)
        if miss:
            missing.append(miss.label)
            continue
        hit = programme_catalogue.offered(item)
        if not hit or len(hit.keys) != 1 or hit.unlisted_alias or hit.spec_miss or hit.specialisation:
            return None
        listed.append(programme_catalogue.chip_name(hit.keys[0]))
    lines = []
    if listed:
        lines.append(f"SRU’s {policy['academic_year']} fee card lists {programme_catalogue.join_names(listed)}.")
    if missing:
        lines.append(f"I couldn't find {programme_catalogue.join_names(missing)} on the "
                     f"{policy['academic_year']} fee card. Check current availability with Admissions before applying.")
    return Reply(" ".join(lines), (_source(policy["policy_id"], policy["source"]),))


def _degree_followup(text: str, previous: str) -> Reply | None:
    """A bare branch name can name both a UG and a PG course."""
    if not re.fullmatch(r"[a-z ]{2,32}[?.!]?", text) or not re.search(r"\bm\.?\s*tech\b", previous, re.I):
        return None
    key = fees.find_program(text)
    if not key or not key.startswith("btech_"):
        return None
    branch = text.strip(" !?.")
    aliases = fees.load_data()["programs"][key].get("aliases", [])
    if branch not in aliases or re.search(r"\bb\s*tech\b", branch):
        return None
    return Reply("Are you continuing with **M.Tech**, or switching to **B.Tech**? "
                 "The tuition and eligibility rules depend on the degree.")


def _placement_rule() -> str:
    lines = " ".join(quick_facts._lines(CAREER_POLICY, "general campus placements", "Top Recruiters Placement Drives"))
    floors = re.findall(r"minimum CGPA of (\d+(?:\.\d+)?) ", lines)
    if len(floors) != 2 or lines.count("no active backlogs") != 2:
        return ""
    return (f"SRU lists **{floors[0]} CGPA** for general placement drives and **{floors[1]}** for "
            "top recruiters. Both require no active backlogs.")


_PLACEMENT_ELIG_CHIPS = (
    "Placement eligibility criteria",
    "Minimum CGPA requirements",
    "Placements with cleared backlogs",
)
_CURRENT_EARLY_YEAR = re.compile(r"\b(?:1st|first|2nd|second|3rd|third)\s+year\b", re.I)
_PARTIAL_BACKLOG = re.compile(
    r"\b(?:but\s+(?:still\s+)?have|still\s+have\s+[^.?!]{0,30}(?:backlog|arrear|active|subject)|"
    r"except\s+(?:one|1|two|2|\d+)|remaining|pending\s+(?:backlog|arrear|subject))\b",
    re.I,
)
_NEGATED_OR_FUTURE_CLEAR = re.compile(
    r"\b(?:haven['’]?t|have\s+not|not\s+yet|didn['’]?t|did\s+not|yet\s+to|need\s+to|have\s+to|"
    r"before(?:\s+i)?|will|going\s+to|plan\s+to|not|never)\s+(?:yet\s+)?(?:clear\w*|pass\w*)\b",
    re.I,
)
_HYPOTHETICAL_CLEAR = re.compile(
    r"\b(?:if|once|after|when)\s+i\s+(?:clear\w*|pass\w*)\b",
    re.I,
)
_FULLY_CLEARED_BACKLOG = re.compile(
    r"\b(?:cleared\s+(?:all\s+)?(?:my\s+)?(?:backlogs?|arrears?)|"
    r"with\s+cleared\s+(?:backlogs?|arrears?)|"
    r"no\s+(?:active\s+)?(?:backlogs?|arrears?)|"
    r"without\s+(?:any\s+)?active\s+(?:backlogs?|arrears?)|"
    r"(?:0|zero)\s+active\s+(?:backlogs?|arrears?)|"
    r"all\s+(?:my\s+)?(?:backlogs?|arrears?)\s+(?:are\s+)?cleared)\b",
    re.I,
)
_NAMED_COMPANY = re.compile(
    r"\b(microsoft|amazon|servicenow|paypal|cisco|salesforce|flipkart|jpmorgan|accenture|cognizant|"
    r"infosys|tcs|wipro|capgemini|deloitte|virtusa|tech\s+mahindra|hcltech|ibm|pwc|hsbc|dbs)\b",
    re.I,
)


def classify_backlog_status(text: str) -> str:
    """Classify student backlog state accurately without mistaking negations, partial clears, or future plans for cleared."""
    t = text or ""
    if re.search(r"\b(?:no|zero|0)\s+(?:active\s+)?(?:backlogs?|arrears?)\s+(?:left|remaining)\b", t, re.I):
        return "cleared"
    if _PARTIAL_BACKLOG.search(t):
        return "partial"
    if _NEGATED_OR_FUTURE_CLEAR.search(t):
        return "active_or_future"
    if _HYPOTHETICAL_CLEAR.search(t):
        return "hypothetical"
    if _FULLY_CLEARED_BACKLOG.search(t):
        return "cleared"
    return "active"


def _placement_detail(text: str, roman: str) -> Reply | None:
    """Distinguish campus placement/internship eligibility (CGPA, backlogs, arrears) from admission eligibility."""
    has_placement_ctx = bool(re.search(
        r"\b(?:placements?|placments?|placed|campus\s+hiring|interviews?|drives?|recruiters?|recruitment)\b",
        text, re.I,
    ))
    has_internship_ctx = bool(re.search(r"\binternships?\b", text, re.I))
    has_backlog_ctx = bool(re.search(
        r"\b(?:backlogs?|arrears?|supply|supplementary|passed\s+all\s+subjects?\s+except)\b",
        text, re.I,
    ))
    has_elig_ctx = bool(re.search(r"\b(?:eligib\w*|criteria|requirements?|allow\w*|attend|sit\s+for|participat\w*|get\s+placed)\b", text, re.I))
    has_admission_or_fee = bool(re.search(r"\b(?:inter|intermediate|12th|10\+2|admission|scholarship|fees?|loan|hostel)\b", text, re.I))

    if has_backlog_ctx and re.search(r"\b(?:salary|package|median|offers?|statistics|scholarships?)\b", text):
        return None
    if has_internship_ctx and has_backlog_ctx and not has_admission_or_fee:
        body = ("**Internships** can have different eligibility rules from campus drives. "
                "Ask **CSSP** at stu.cssp@sru.edu.in which backlog rules apply to the internship you want.")
        return Reply(
            body,
            (_source(CAREER_POLICY, "Placement & internship eligibility"),),
            chips=("Placement eligibility criteria", "Minimum CGPA requirements", "Placement training"),
        )

    if has_backlog_ctx and (has_placement_ctx or _NAMED_COMPANY.search(text)) and not has_admission_or_fee:
        rule = _placement_rule()
        status = classify_backlog_status(text)
        if not rule:
            return None
        company_match = _NAMED_COMPANY.search(text)
        if company_match:
            company = company_match.group(1)
            name = {"servicenow": "ServiceNow", "paypal": "PayPal", "jpmorgan": "JPMorgan"}.get(
                company, company.upper() if len(company) <= 4 else company.title())
            parts = [f"**{name}** may set additional criteria. {rule}",
                     f"Check the {name} drive notice with **CSSP** at stu.cssp@sru.edu.in for its rules on past backlogs."]
        elif status == "cleared":
            parts = ["With **no active backlogs**, you meet SR University’s backlog requirement. " + rule,
                     "Check the recruiter’s conditions on previously cleared subjects."]
        elif status == "hypothetical":
            parts = ["Once you clear all active backlogs, you meet the backlog requirement for campus drives. " + rule]
        else:
            parts = [rule, "Clear all remaining subjects before taking part in campus drives."]
            if _CURRENT_EARLY_YEAR.search(text):
                parts[-1] = "Use the time before final-year drives to clear outstanding subjects and complete training."
        return Reply(
            "\n\n".join(parts),
            (_source(CAREER_POLICY, "Placement eligibility"),),
            chips=_PLACEMENT_ELIG_CHIPS,
        )

    if (re.search(r"\bcrt\b", text) and "attendance" in text and not (has_admission_or_fee or has_backlog_ctx)
            and (threshold := re.search(r"Minimum \*\*(\d+%) attendance", " ".join(
                quick_facts._lines(CAREER_POLICY, "university-mandated job-ready training"))))):
        return Reply(f"SRU requires **{threshold[1]} CRT attendance** for campus drives. "
                     "Check your training record and registration with CSSP.",
                     (_source(CAREER_POLICY, "Recruitment training attendance"),), chips=_PLACEMENT_ELIG_CHIPS)
    if has_placement_ctx and not (has_admission_or_fee or has_backlog_ctx):
        if (re.search(r"\d\s*(?:%|percent\b)", text)
                and re.search(r"\b(?:participate|eligible|attend|sit for|enough|get placed|apply for)\b", text)
                and not re.search(r"\b(?:attendance|crt|offers?|salary|placement rate|students placed|package)\b|"
                                  r"\d\s*(?:%|percent)\s+(?:of|students?)\b", text)      # "95% of CSE" is a claim about a group
                and (rule := _placement_rule())):
            return Reply("A percentage alone doesn’t establish placement eligibility. Check your official CGPA "
                         "or ask CSSP which conversion applies. " + rule +
                         " Check the recruiter’s criteria, training attendance and CJAC registration as well.",
                         (_source(CAREER_POLICY, "Placement eligibility"),), chips=_PLACEMENT_ELIG_CHIPS)
        if re.search(r"\b(?:low cgpa|cgpa is low|improve my (?:cgpa|placement chances))\b", text) and (rule := _placement_rule()):
            return Reply("Prioritise clearing outstanding subjects and improving grades in high-credit courses. "
                         "Practise aptitude questions, build a project you can explain and ask CSSP about "
                         "mock interviews and upcoming drives. " + rule,
                         (_source(CAREER_POLICY, "Placement eligibility"),), chips=_PLACEMENT_ELIG_CHIPS)
    if has_placement_ctx and has_elig_ctx and not has_admission_or_fee and not re.search(
        r"\b(?:package|salary|highest|average|offer|compare|recruiters?\s+list|companies\s+list)\b", text, re.I
    ) and re.search(r"\b(?:eligibility\s+criteria|placement\s+eligibility|eligible\s+for\s+(?:campus\s+)?placements?)\b", text, re.I):
        rule = _placement_rule()
        if rule:
            return Reply(
                rule + " Students also need **90% CRT attendance**, cleared fees and conduct standing, "
                "and registration on the **CJAC** portal (individual recruiters may set additional criteria).",
                (_source(CAREER_POLICY, "Placement eligibility"),),
                chips=_PLACEMENT_ELIG_CHIPS,
            )

    if re.search(r"\b(?:placements?|recruiters?|recruitment|drives?)\b", text) and "cgpa" in text:
        if re.search(r"\d|\b(?:scholarship|fees?|loan|hostel|marks|attendance|admission|package|salary|"
                     r"compare|inter[nm]|batch|placement training|calculate|convert|and|or)\b", text):
            return None
        if not re.fullmatch(r"placements? cgpa[?.! ]*", text) and not re.search(
                r"\b(?:minimum|min|required|need|cut[- ]?off|criteria|threshold|what|how much|for)\b", text):
            return None
        rule = _placement_rule()
        if rule:
            return Reply(rule + " Your eligibility also depends on training attendance, registration "
                         "and the recruiter’s requirements.", (_source(CAREER_POLICY, "Placement eligibility"),),
                         chips=_PLACEMENT_ELIG_CHIPS)
    # Limit the record comparison to institution-wide questions. The maximum from a
    # campus poster cannot settle a specific branch, company, batch, or median.
    normalized = re.sub(r"[^a-z0-9]+", " ", text).strip()
    if not re.search(r"\b(?:highest|higest|maximum|biggest|top) (?:placement )?(?:package|pakage|ctc|offer)\b", normalized):
        return None
    public_words = set("what whats is was the a at in of sru sr university how much highest higest maximum biggest "
                       "top placement package pakage ctc offer ever recorded reported by has been offered tell me about "
                       "lo entha enta undi ka ki kya hai kitna sabse bada madhye kiti aahe wat please".split())
    if not set(normalized.split()) <= public_words:
        return None
    from app.services.card_service import PLACEMENT_EXCELLENCE_CARD
    records = PLACEMENT_EXCELLENCE_CARD.get("superstars", [])
    lines = " ".join(quick_facts._lines(CAREER_POLICY, " LPA** —"))
    confirmed = []
    for row in records:
        amount, year, company = (row.get(k, "") for k in ("package", "year", "company"))
        if not (re.fullmatch(r"\d+(?:\.\d+)? LPA", amount) and re.fullmatch(r"20\d{2}", year) and company
                and f"**{year} ({row.get('batch')})**: **{amount}**" in lines and f"**{company}**" in lines):
            return None
        confirmed.append((float(amount.split()[0]), year, f"{amount} ({company}, {year})"))
    if len(confirmed) < 2:
        return None
    peak = max(confirmed)
    latest = max(confirmed, key=lambda item: item[1])
    result = {
        "te": f"SRU ichina ganankala prakaaram, atyadhika package **{peak[2]}**.",
        "hi": f"SRU ke aankdon ke mutabik, sabse bada package **{peak[2]}** tha.",
        "mr": f"SRU chya aakdevarinusar sarvat mothe package **{peak[2]}** hote.",
    }
    reply = result.get(roman, f"SRU’s highest reported package was **₹{peak[2]}**, including an internship.")
    if peak != latest:
        reply += {"te": f" Chivari report lo atyadhika package {latest[2]}.",
                  "hi": f" Sabse nayi report ka highest package {latest[2]} tha.",
                  "mr": f" Navin ahwalat sarvat mothe package {latest[2]} hote."}.get(
                      roman, f" The latest reported high was **₹{latest[2]}**.")
    return Reply(reply, (_source(CAREER_POLICY, "University-reported placement results"),), roman in result)


def _campus_detail(text: str, previous: str) -> Reply | None:
    """Use the scope of each handbook section. A later change to the handbook must fail closed."""
    if re.search(r"\b(?:fees?|cost|tuition|prices?|charges?|refund|payment|call|call[- ]?back|contact|phone|register|cancel|book|"
                 r"apply now|scholarship|compare|bus|transport|application|marks|rank|rent|eligibility|documents?)\b|[%₹@]", text):
        return None
    if re.search(r"\bout[- ]?pass(?:es)?\b", text):
        if re.search(r"\b(?:menu|meals?|gym|wi-?fi|mess|curfew|rules|visitors?|guests?)\b", text):
            return None
        if re.search(r"\b(?:issue|error|password|reset|forgot|broken|submit for me)\b", text):
            return None
        line = " ".join(quick_facts._lines(_HOSTEL, "**Out-Pass Procedure**"))
        rules = " ".join(quick_facts._lines(_VERIFIED, "**Out-Pass Policy**"))
        if all(word in line for word in ("Sruniv", "SMS", "parents/guardians", "permission")):
            reply = ("Request an out-pass on the **Sruniv portal**. Your parent or guardian gets an SMS "
                     "to verify the request and give permission.")
            sources = [_source(_HOSTEL, "Hostel out-pass procedure")]
            if all(word in rules for word in ("warden approval", "parental consent", "overnight")):
                reply += " For an overnight stay, you also need the warden’s approval."
                sources.append(_source(_VERIFIED, "Overnight leave policy"))
            if re.search(r"festival|holiday|deadline|timing|cut[- ]?off|how long|when", text):
                reply += " I can’t confirm the deadline for your dates. Check it with the warden before booking travel."
            return Reply(reply, tuple(sources))
    if re.search(r"\b(?:menu|menus|non[- ]?veg(?:etarian)?|vegetarian|what meals)\b", text) and re.search(
            r"\b(?:mess|hostels?|food|meals?|lunch)\b", text + " " + previous, re.I):
        menu = " ".join(quick_facts._lines(_HOSTEL, "**Healthy & Hygienic Food**"))
        if "vegetarian and non-vegetarian menus" in menu:
            lunch = " ".join(quick_facts._lines(_HOSTEL, "**Lunch**"))
            sample = re.search(r"meal, ([^|]+)\|", lunch)
            if re.search(r"\bseparate\b", text):
                reply = ("Vegetarian meals are available. I can’t confirm a separate vegetarian mess or kitchen. "
                         "Ask the mess supervisor about the cooking and serving arrangements for your block.")
            elif re.search(r"non[- ]?veg|daily|every day|how often", text):
                reply = ("The hostel offers non-vegetarian meals, but I can’t confirm which days they’re served. "
                         "Ask the mess supervisor for this week’s veg and non-veg schedule.")
            elif re.search(r"week|today|tomorrow|current|tonight", text):
                reply = ("I don’t have the current mess menu. The hostel offers both veg and non-veg food. "
                         "The mess supervisor can share the dated meal plan for your block.")
            else:
                reply = "The hostel serves both vegetarian and non-vegetarian meals."
                if sample:
                    reply += f" A typical lunch includes {sample[1].strip()}."
                reply += " The exact menu can vary by day."
            canteen = campus_facts.canteen()
            if canteen and not re.search(r"\bseparate\b", text):   # SRU update, 22 Dec 2026
                return Reply(f"{reply} {canteen}", (_source(_HOSTEL, "Hostel meals"), campus_facts.FOOD_SOURCE))
            return Reply(reply, (_source(_HOSTEL, "Hostel meals"),))
    if re.search(r"\bguest[- ]?house\b", text) and re.search(r"parents?|visitors?|overnight|stay", text):
        return Reply("I can’t confirm overnight guest-house stays for visitors. Before your family travels, "
                     "ask campus reception about rooms for your dates, check-in rules and charges.")
    grouping = r"\b(?:star batches|star batch|performance[- ]based (?:batches|groups)|(?:divid\w*|group\w*|categori[sz]\w*|classif\w*|split|sorted)"
    grouping += r".{0,42}(?:batch|performanc|merit)|batches.{0,36}(?:marks|performance|merit))"
    follow = re.fullmatch(r"(?:for |during |i mean )?(?:campus )?placements?[ .?!]*", text)
    if re.search(grouping, text) or (follow and re.search(grouping, previous, re.I)):
        if "placement" not in text:
            if re.search(grouping, previous, re.I):
                return Reply("I can’t confirm performance-based grouping. Is your concern whether a student "
                             "could miss out on placement training or company interviews?")
            return Reply("I can’t verify an SRU rule that groups students by performance into ‘star batches’. "
                         "Do you mean regular classes, placement training or who can attend recruitment drives?")
        rule = _placement_rule()
        if rule:
            return Reply("I can’t verify separate training batches. " + rule +
                         " Ask the placement cell whether a training group affects which drives you can attend.",
                         (_source(CAREER_POLICY, "Placement eligibility"),))
    return None


def _policy_detail(text: str, previous: str) -> Reply | None:
    if re.search(r"\b(?:book|register|call|cancel|apply now|change|remove|edit|submit|refund|add|pay now)\b|[₹@]", text):
        return None
    concern = _BROAD_CONCERN.fullmatch(text)
    if concern and _BROAD_CONCERN.fullmatch(previous.strip()):
        return Reply("Try comparing the same branch at both colleges. Include hostel or travel in the total "
                     "cost, then ask for the number of students placed out of the graduating class and the "
                     "median salary for that batch. Which branch are you considering?")
    if re.search(r"\bstart[- ]?ups?\b", text):
        count = re.fullmatch(
            r"(?:how many start[- ]?ups (?:has |did |does )?(?:the )?(?:srix|sr innovation exchange) "
            r"(?:support(?:ed)?|incubated?)|(?:number of |how many )?start[- ]?ups "
            r"(?:supported|incubated) (?:at|by) (?:srix|sr innovation exchange)|srix start[- ]?up count)[?.! ]*", text)
        founded = re.fullmatch(
            r"(?:(?:what are|which|list|name|show me) (?:the )?)?start[- ]?ups (?:that )?(?:are |were )?"
            r"(?:founded|started|created) by (?:the )?(?:sru|sr university)[?.! ]*", text)
        if count or founded:
            impact = " ".join(quick_facts._lines(_VERIFIED, "Startups Incubated"))
            total = re.search(r"\b(\d+\+?) startups incubated\b", impact, re.I)
            if total:
                scope = ("I can’t verify which startups SR University founded. "
                         "Incubation means supporting a venture. " if founded else "")
                return Reply(scope + f"SR University reports **{total[1]} startups incubated** at "
                             "SR Innovation Exchange (SRiX).",
                             (_source(_VERIFIED, "SRiX incubation figures"),))
    hindi_rank = re.fullmatch(
        r"(?:(?:sru|sr university) (?:ka |ki )?)?nirf(?: 2025)?(?: rank(?:ing)?)? "
        r"(?:kya hai|kitn[ai] hai|batao|bataiye)[ ?.]*", text)
    nirf = re.fullmatch(
        r"(?:(?:what(?:'s| is|’s)|tell me|show me) (?:the )?)?(?:(?:sru|sr university)(?:['’]s)? )?"
        r"nirf(?: 2025)?(?: engineering)?(?: rank(?:ing)?s?)?(?: (?:of|for|at) (?:sru|sr university))?[ ?.]*", text)
    if nirf or hindi_rank or concern or re.fullmatch(r"(?:is |was )?(?:sru|sr university) (?:ranked |rank )?(?:the )?"
                               r"(?:number (?:one|1)|#1|first|1st)(?: overall)?(?: in india)?(?: overall)?[ ?.]*", text):
        line = " ".join(quick_facts._lines(_VERIFIED, "**NIRF 2025**"))
        rankings = re.search(r"\*\*NIRF (\d{4})\*\*.*?\*\*(\d+\w+) rank in NIRF for the Engineering category"
                             r".*?\*\*([\d–-]+) band in the University category", line)
        if rankings:
            year, engineering, university = rankings.groups()
            if hindi_rank:
                return Reply(f"NIRF {year} mein SRU ke results\n\n- **Engineering rank {engineering}**\n"
                             f"- University category mein **{university} band**",
                             (_source(_VERIFIED, "NIRF rankings by category"),), localised=True)
            if nirf:
                return Reply(f"SRU’s NIRF {year} results vary by category.\n\n"
                             f"- **{engineering} in Engineering**\n- **{university} band** in the University category",
                             (_source(_VERIFIED, "NIRF rankings by category"),))
            if concern:
                rule = " ".join(quick_facts._lines(_ACADEMIC, "**Minimum Permitted Attendance**"))
                minimum = re.search(r"minimum of (\d+%) attendance\*\* in each course", rule)
                if not minimum:
                    return None
                return Reply(f"If you need a flexible timetable, SRU’s usual **{minimum[1]} attendance** "
                             f"requirement in each course could be a drawback. SRU ranked **{engineering} "
                             f"in Engineering** in NIRF {year}, but a rank tells you little about jobs in "
                             "your branch. Ask for the median salary and the share of graduates placed. "
                             "What concerns you most about joining?",
                             (_source(_ACADEMIC, "Attendance requirements"), _source(_VERIFIED, "NIRF rankings by category")))
            return Reply(f"SRU ranks **{engineering} for engineering** in NIRF {year} and is in the **{university} band** "
                         "among universities. It isn’t placed first overall in India, so please read any “number one” "
                         "claim together with its category and year.",
                         (_source(_VERIFIED, "NIRF rankings by category"),))
    if re.fullmatch(r"(?:(?:what(?:'s| is)|how much(?: is)?|tell me|is there) (?:the |an |a )?)?"
                    r"(?:sru )?application (?:form )?(?:fees?|charge|cost)(?: at sru)?[ ?.]*", text):
        line = " ".join(quick_facts._lines(_FEES, "no application form fee"))
        year = fees.load_data().get("academic_year")
        if year and year in line and "no application form fee" in line:
            return Reply(f"We can’t confirm the application form fee for {year} yet, "
                         "so it’s not part of my fee estimate. Enrolment charges are separate.",
                         (_source(_FEES, "Application fee disclosure"),))
    if (re.search(r"\b(?:salary|remuneration|pay|earn\w*|paid)\b", text)
            and re.search(r"\b(?:vice[- ]?chancellor|chancellor|registrar|dean|vc)\b", text)
            and not re.search(r"\b(?:placements?|fees?|tuition|scholarship|job|internship|and|or)\b", text)):
        return Reply("SR University hasn’t confirmed whether the salary for that role "
                     "is public. A counsellor can check which details the university can share.")
    if (re.search(r"\b(?:registration|application) fees?\b", text)
            and re.search(r"discount|waiver|debit card|off\b", text)
            and not re.search(r"hostel|tuition|scholarship|exam", text)):
        return Reply("I can’t confirm a discount on the application fee. Before paying, check the amount "
                     "shown at checkout and whether the offer applies to your payment method. "
                     "A tuition scholarship is separate.")
    if re.fullmatch(r"(?:can i get |does sru (?:have|offer) |is there |what about )?(?:a )?"
                    r"(?:100\s*%|full) (?:tuition )?scholarship(?: at sru)?[?.! ]*", text):
        data = fees.load_data()
        offer = next((item for item in fees.special_scholarships()
                      if item.get("rule", {}).get("tuition_scholarship_percent") == 100
                      and item.get("rule", {}).get("exam") == "jee_main_rank"), None)
        if offer and data.get("verified"):
            return Reply(f"The {data['academic_year']} fee card lists the **{offer['name']}** for {offer['who']}. "
                         "It covers 100% of tuition only. Other charges still apply. Do you have a JEE Main rank?",
                         (_source(data["policy_id"], data["source"]),))
    if re.search(r"\b(?:fee|fees|tuition|scholarship|eligibility|placement|hostel|rank|marks|syllabus)\b|%", text):
        return None
    year = re.search(r"\b(20\d{2})(?:[-–/]\d{2,4})?\b", text)
    intake = re.compile(r"\b(?:admissions?|applications?|intake|apply)\b.*\b(?:open|closed?|available|still|deadline|20\d\d)\b", re.I)
    correction = re.fullmatch(r"(?:i (?:meant|mean) )?(?:for )?(?:(?:the )?year )?20\d{2}[ ?.]*", text)
    if year and (intake.search(text) or (correction and intake.search(previous))):
        policy = fees.load_data()
        if policy.get("verified"):
            note = ("The closing date depends on the programme and intake." if correction else
                    "Select your programme and intake to check whether applications are still being accepted.")
            return Reply(f"We don’t have a confirmed update on whether the **{year[0]} intake** is open. "
                         f"{note}\n\n[Check the application portal]({config.APPLY_URL})",
                         ({**_source(policy["policy_id"], "Application portal"), "page_url": config.APPLY_URL},))
    code = re.fullmatch(r"(?:what is |tell me about |course code )?([0-9]{2}[a-z]{2,4}\d{3}[a-z]{2}\d{3})"
                        r"(?:\s+what is this (?:course )?code)?[ ?.]*", text)
    if code:
        tag = code[1].upper()
        for line in quick_facts._lines(_CURRICULUM, tag):
            title = re.search(r"([^,:*]+?)\s*\(`" + tag + r"`\)", line)
            if title:
                return Reply(f"**{tag}** is the course code for **{title[1].strip()}**.",
                             (_source(_CURRICULUM, "Curriculum course codes"),))
    return None


_FALLBACK_ROMAN = {
    "te": ("US ki vellalekapothe SRU lo regular course ki maarochho ledo nenu confirm cheyyalenu. "
           "Mee credits enni count avuthayi, inka enni semesters chadavali, fees lo entha theda untundo "
           "IEP Admissions ni raathapoorvakanga adagandi."),
    "hi": ("Agar aap US nahi ja paaye, toh SRU mein regular course mein shift kar paayenge ya nahi, "
           "yeh confirm nahi hai. IEP Admissions se likhit mein poochhiye ki kitne credits maane jaayenge, "
           "kitne semesters baaki rahenge aur fees mein kitna farq padega."),
    "mr": ("US la jaata aala nahi tar SRU madhye regular course la badal karta yeil ka, he nakki saangta yet nahi. "
           "Kiti credits graahya dhartil, kiti semesters baaki rahtil aani fees madhye kiti farak padel, "
           "he IEP Admissions kadun lekhi vichara."),
}


def _one(text: str, previous: str, *, roman: str = "") -> Reply | None:
    if office := _office(text):
        return office
    if _SCHEME.fullmatch(text):
        return _scheme()
    if roman in {"te", "hi", "mr"} and re.fullmatch(
            r"(?:sru )?library (?:timings?|hours?)(?: cheppa?ndi| cheppu| enti| batao| bataiye| kya hai| sanga| kay aahet)?[ ?.]*", text):
        hours = library.facts()
        if hours and all(hours.get(k) for k in ("weekdays", "weekends", "reading_hall")):
            weekday, weekend, hall = (hours[k] for k in ("weekdays", "weekends", "reading_hall"))
            local = {
                "te": f"Library weekdays lo **{weekday}** open untundi. Weekends, holidays lo **{weekend}**. "
                      f"Reading hall matram **{hall}** open untundi.",
                "hi": f"Library weekdays par **{weekday}** aur weekends aur chhuttiyon par **{weekend}** "
                      f"khuli rehti hai. Reading hall ka samay **{hall}** hai.",
                "mr": f"Library somvar te shukravar **{weekday}** aani shanivar, ravivar va suttyanchya "
                      f"divashi **{weekend}** ughadi aste. Reading hall chi vel **{hall}** aahe.",
            }
            return Reply(local[roman], (_source(library._FILE.name, library.SOURCE),), True)
    if re.search(r"\b(?:failed|failure|failures|passed|pass rate)\b", text) and not _ACTION.search(text):
        issue = guidance.concern(text)
        if issue and issue.kind == "exam_results":
            return Reply(issue.gap())
    detail = _placement_detail(text, roman) or _policy_detail(text, previous) or _campus_detail(text, previous)
    if detail:
        return detail
    if fee_intake.ambiguous_exam_score(text):
        return Reply("Did you mean your Intermediate percentage or your EAPCET result? "
                     "For EAPCET, please share the rank so I can use the right figure.")
    if _ACTION.search(text):
        return None
    if re.search(r"\b(?:hostels?|placement\w*|syllabus|library|part[- ]?time job|accommodation|campus visit)\b", text):
        return None
    if re.search(r"\b(?:offers?|available|have)\b", text) and ("," in text or re.search(r"\b(?:or|and)\b", text)):
        courses = _course_list(text)
        if courses:
            return courses
    money = _FEES_WORD.search(text)
    if re.fullmatch(r"(?:what time|when) (?:do|does|will) (?:the )?(?:(?:college|university|sru|evening) )?"
                    r"bus(?:es)? (?:leave|depart)(?: from)? (?:the )?(?:campus|college|university|sru)"
                    r"(?: in the evening| after classes)?[?.! ]*", text):
        return _evening_departure()
    if re.search(r"\b(?:bus(?:es)?|transport)\b", text) and not money and re.search(
            r"\b(?:routes?|cover\w*|serve\w*|from|come|reach|to|via|available|run|pick[ -]?up)\b", text):
        if re.search(r"\b(?:railway|airport|station|public|rtc|city bus|how (?:to|do i) reach)\b", text):
            return None
        return _routes(text)
    if not money and re.search(r"\b(?:medium of (?:instruction|teaching|education|exam\w*)|"
                               r"(?:telugu|hindi|english|marathi) medium|language of instruction|"
                               r"(?:taught|teach\w*|instruction|lectures?|classes) (?:strictly |only )?in "
                               r"(?:english|telugu|hindi|marathi|which language))\b", text):
        line = " ".join(quick_facts._lines(_ACADEMIC, "**Medium of Instruction & Examination**")[:1])
        medium = quick_facts._num(r"\*\*:\s*([a-zA-Z ]+)\.", line)
        if medium:
            return Reply(f"SRU lists **{medium}** as the language for both classes and exams.",
                         (_source(_ACADEMIC, "Medium of instruction and examination"),))
        return Reply("I can't verify the teaching language. Check the medium for both lectures and exams with the department.")
    if re.search(r"\b(?:pay(?:ment|ing|s)?|accept\w*)\b", text) and re.search(
            r"\b(?:crypto(?:currency|currencies)?|bitcoin|usd|(?:us )?dollars?|foreign currenc\w*|euros?)\b", text):
        line = " ".join(quick_facts._lines(_FEES, "**Currency:**")[:1])
        listed = "Indian Rupees" in line
        return Reply(("SRU lists fees in **Indian rupees**. " if listed else "") +
                     "I can't confirm that payment method. Check the accepted currency and payment channel "
                     "with the accounts office before transferring money.",
                     (_source(_FEES, "Fee card currency"),) if listed else ())
    if (money or "how much" in text) and re.search(r"\blateral[ -]entry\b", text) and not re.search(r"\b(?:mba|m\.?\s*tech|mca|bca|bba)\b", text):
        lines = quick_facts._lines(_ACADEMIC, "**B.Tech Lateral Entry**")
        if lines and len(cells := lines[0].split("|")) >= 6:
            duration = cells[3].strip()
            return Reply(f"**B.Tech lateral entry** normally takes **{duration}**. A standard four-year total "
                         "would include an extra year. Ask for a semester-wise quote for your branch from the "
                         "year you join, including any one-time charges.",
                         (_source(_ACADEMIC, "B.Tech lateral entry duration"),))
        return Reply("I can't verify the lateral-entry total. Ask for a quote covering only the semesters after entry.")
    # A research programme has no entry on the UG/PG tuition card. Restrict
    # inheritance to an immediate, unqualified follow-up, including unspaced text.
    compact = re.sub("[^a-z]", "", text)
    fee_followup = re.fullmatch(r"(?:what(?:willbe|is)?|showme|and|howmuchis)?(?:the|its|my)?"
                                r"(?:fees?|cost|tuition)(?:structure+|details?|please)?", compact)
    if not _COURSE.search(text) and (
            (_PHD.search(text) and ("fee" in compact or money)) or (fee_followup and _PHD.search(previous))):
        mode = "part-time " if re.search(r"part[- ]?time", text + " " + previous, re.I) else ""
        return Reply(f"I can't verify the **{mode}Ph.D. fee**. Ask the research office for the current "
                     "registration fee, recurring semester charges and thesis evaluation fee for your department.")
    if guidance.international(text) and not money and "award ceremony" not in text:
        issue = guidance.concern(text)
        if issue and issue.kind == "outcomes":
            if text.strip(" ?.!") == previous.strip(" ?.!").casefold():
                return Reply("Ask IEP Admissions for two figures for the same intake — how many applied "
                             "and how many succeeded. A headcount alone won’t give you a success rate.")
            return Reply(issue.gap())
        if issue and issue.kind in {"degree", "fallback", "credits"}:
            lines = quick_facts._lines(_INTERNATIONAL, "how the US degree is awarded", "are not in the brochure")
            if len(lines) >= 2 and "how the US degree is awarded" in " ".join(lines):
                if issue.kind == "credits":
                    return Reply(issue.gap(), (_source(_INTERNATIONAL, "IEP credit transfer"),))
                if issue.kind == "fallback" and roman in _FALLBACK_ROMAN:
                    return Reply(_FALLBACK_ROMAN[roman], (_source(_INTERNATIONAL, "IEP transfer conditions"),), True)
                degree = issue.kind == "degree"
                reply = ("I can't confirm who awards your degree. Ask IEP Admissions for the **awarding institution** "
                         "and exact degree title in the signed pathway agreement before choosing a partner." if degree else
                         "I can't confirm that you could finish at SRU if the overseas transfer falls through. "
                         "Ask IEP Admissions in writing which credits would count, how many semesters remain "
                         "and whether the change adds fees or delays graduation.")
                if text.strip(" ?.!") == previous.strip(" ?.!").casefold():
                    reply = ("Ask IEP Admissions for the sample certificate for your exact partner and intake. "
                             "Which university signs it? That is the part I can't verify." if degree else
                             "Before committing, ask IEP Admissions for a written plan showing which credits "
                             "transfer locally, the semester you would join and your revised tuition.")
                return Reply(reply, (_source(_INTERNATIONAL, "International Engineering Programme conditions"),))
    return None


def _visit_information(text: str) -> Reply | None:
    """Distinguish office and visiting hours from callback availability."""
    if re.fullmatch(r"(?:what are (?:the )?)?admissions? office (?:timings|hours|opening hours)[?.! ]*", text):
        return Reply("I don’t have confirmed opening hours for the Admissions Office. "
                     f"Please check with the office on **{config.ADMISSIONS_PHONE}** before travelling.")
    timing = re.fullmatch(
        r"(?:can|could|may) (?:i|we) visit(?: (?:the )?(?:campus|sru|university))? "
        r"(?:(?:on|this|next) )?((?:mon|tues|wednes|thurs|fri|satur|sun)day|weekend|today|tomorrow)"
        r"[?.,! ]*(?:(?:just information,? )?no booking[.! ]*)?", text)
    documents = re.fullmatch(
        r"(?:what|which) documents (?:should (?:i|we) bring|do (?:i|we) need|are (?:needed|required)) "
        r"for (?:a |the )?campus visit[?.! ]*", text)
    if not (timing or documents):
        return None
    if timing:
        day = timing[1]
        when = day.capitalize() if day.endswith("day") and day != "today" else day
        answer = f"I can’t confirm a campus visit for {when}. Please check the date and time before travelling."
    else:
        answer = ("We can’t confirm what to bring for a campus visit yet. "
                  "Please check the document list before travelling.")
    return Reply(f"{answer} You can call or WhatsApp the campus visit team on **{config.CAMPUS_VISIT_PHONE}**.",
                 (_source(_VISITS, "Campus visits"),))


def _residence_detail(q: str, text: str) -> Reply | None:
    """Leave bare hostel selections and 'what about hostel?' with the guide or open fee step."""
    asking = text.startswith(("tell me", "how ", "what is ", "what are ", "can you tell me"))
    residence = re.fullmatch(r"(?:(?:how|what) (?:is|are) )?(?:the )?hostels?(?: life)?(?: like)?", q)
    if q == "hostel life" or (asking and residence):
        living = fact_service.get_fact("fact.campus.everyday")
        if living and fact_service._is_active(living) and quick_facts._lines(_ACTIVITIES, "Rooms: AC and non-AC"):
            return Reply("SRU has separate hostels for boys and girls. AC and non-AC rooms come with study desks "
                         "and Wi-Fi. Residents get four meals a day.",
                         (_source(living.fact_id, living.source), _source(_ACTIVITIES, "Hostel life")),
                         chips=("Hostel fees", "Mess timings", "Hostel rules"))
    if re.fullmatch(r"(?:how is |what is )?(?:the )?(?:hostel|mess) food(?: like| quality)?", q):
        if (quick_facts._lines(_ACTIVITIES, "4 meals a day: healthy, hygienic and nutritious, vegetarian and non-vegetarian")
                and quick_facts._lines(_HOSTEL, "South & North Indian breakfast items")):
            return Reply("The hostel dining hall serves **four meals a day** with vegetarian and non-vegetarian "
                         "options. Breakfast includes North and South Indian dishes.",
                         (_source(_ACTIVITIES, "Hostel dining"), _source(_HOSTEL, "Breakfast options")))
    if re.fullmatch(r"hostel (?:safety|security)|is (?:the )?hostel safe(?: for (?:girls|women))?", q):
        if quick_facts._lines(_HOSTEL, "with biometric access checkpoints"):
            return Reply("Hostels have **24-hour security**, biometric access checks and CCTV in corridors, "
                         "staircases and entrance lobbies.", (_source(_HOSTEL, "Hostel security"),),
                         chips=("Hostel in-time rules",))
    if re.fullmatch(r"where (?:is|are) (?:the )?(?:boys[’']? |girls[’']? )?hostels?(?: located)?", q):
        if quick_facts._lines(_HOSTEL, "campus hostels for Boys & Girls"):
            return Reply("The boys’ and girls’ hostels are on campus. For directions to your assigned block, "
                         "check with your hostel warden.", (_source(_HOSTEL, "Hostel accommodation"),),
                         chips=("Campus map", "Hostel life"))
    return None


def _campus_basics(text: str, previous: str, *, typed: bool = True) -> Reply | None:
    """Single campus details. Full matches leave prices, visits and multi-topic requests alone."""
    q = " ".join(text.strip(" .?!").split())
    q = re.sub(r"^(?:please |tell me (?:about )?|what about |can you tell me (?:about )?)", "", q)
    q = re.sub(r" (?:at (?:sru|sr university)|on (?:the )?campus|in sru)$", "", q)
    q = re.sub(r"^(?:sru|sr university) ", "", q)
    campus = (_source(_CAMPUS, "Campus facilities and timings"),)
    activities = (_source(_ACTIVITIES, "Student activities and dining"),)
    if re.fullmatch(r"(?:how many (?:student )?clubs (?:are there|does sru have)|(?:student )?club count)", q):
        return Reply(f"SRU lists **{campus_life.CLUBS_TOTAL} student clubs** across technology, culture, "
                     "sports and business.", activities, chips=("Student clubs", "Tech clubs"))
    # Keep directory buttons with the existing interactive cards and filters.
    if typed and re.fullmatch(r"(?:(?:what|which) (?:student )?clubs (?:are there|are available|"
                              r"can (?:i|we) join|does sru have)|(?:student )?clubs)", q):
        picks = campus_life.featured_clubs()
        if picks:
            examples = ", ".join(f"**{c[1]}**" for c in picks)
            return Reply(f"SRU has **{campus_life.CLUBS_TOTAL} student clubs**. Examples include {examples}.",
                         _CLUB_SOURCE, chips=tuple(c[1] for c in picks[:3]) + ("All clubs",))
    if typed and re.fullmatch(r"(?:(?:what|which) )?(?:campus )?(?:events|fests|festivals)"
                              r"(?: happen| are there| are held| do you have| does sru have)?", q):
        highlights = [e["title"] for e in campus_life.events()[:4]]
        if highlights and quick_facts._lines(_ACTIVITIES, "50+ events every year"):
            return Reply("SRU hosts **50+ events a year**, including " + ", ".join(highlights) + ".",
                         (_source(_ACTIVITIES, "Campus events"),), chips=tuple(highlights[:3]))
    if reply := _residence_detail(q, text):
        return reply
    if q not in {"sports", "games"} and re.fullmatch(
            r"(?:(?:which|what|tell me about(?: the)?|i (?:only |just )?want(?: to know(?: about)?)?) )?(?:campus |sru )?"
            r"(?:sports|games)(?: facilities)?(?: are (?:available|there)| can i play)?", q) \
            and (facilities := campus_facts.sports_sentence()):
        return Reply(facilities, (campus_facts.SPORTS_SOURCE,) + campus,
                     chips=("Annual Sports Day", "Sports clubs"))
    if re.fullmatch(r"(?:what (?:are|is) (?:the )?)?(?:hostel )?(?:mess|meal|dining) (?:timings?|hours)", q):
        meals = quick_facts._lines(_ACTIVITIES, "Mess timings:")
        if len(meals) == 1:
            return Reply(meals[0].partition(": ")[2].replace(" · ", "\n"), activities, chips=("Hostel life",))

    if re.fullmatch(r"(?:what (?:are|is) (?:the )?)?(?:(?:ug|pg|college|academic|regular|daily) )?"
                    r"(?:class(?:es)?|college|university) (?:timings?|hours|schedule)(?: for (?:ug|pg) (?:classes|courses))?"
                    r"|(?:what time|when) do (?:the )?classes (?:start|end|finish|begin|start and end)", q):
        lines = quick_facts._lines(_CAMPUS, "For all UG and PG courses:")
        if len(lines) == 1 and (hours := re.search(r"\*\*([^*]+)\*\* \(([^)]+)\)", lines[0])):
            return Reply(f"Regular UG and PG classes run from **{hours[1]}**, {hours[2]}. "
                         "Your timetable gives the slots for your course.", campus)
    if re.fullmatch(r"where (?:can|do) (?:i|we|students) (?:eat|get (?:lunch|food|snacks))", q):
        # One place at a time is places.py; this is the question that names none.
        lines = quick_facts._lines(_CAMPUS, "Central Cafeteria:")
        if len(lines) == 1 and (hours := re.search(r"Central Cafeteria: (.+?); Food Kiosks .+?: (.+?)\.$", lines[0])):
            canteen = campus_facts.canteen_details().get("dishes")
            return Reply(f"The **Central Cafeteria** is open from {hours[1]}. "
                         f"Food kiosks are open from {hours[2]}."
                         + (" There is also the **SRU canteen**, with veg and non-veg food." if canteen else ""),
                         campus + ((campus_facts.FOOD_SOURCE,) if canteen else ()), chips=("Mess timings", "Hostel life"))
    if re.fullmatch(r"(?:what (?:is|are) (?:the )?)?campus (?:safety|security)(?: measures)?"
                    r"|is (?:the campus|sru|sr university|the sru campus) safe(?: for (?:girls|women|students))?"
                    r"(?:[?,.]? (?:and )?is there cctv)?|(?:is there|does sru have) cctv", q):
        if quick_facts._lines(_CAMPUS, "24x7 security personnel and CCTV surveillance across blocks, hostels, and gates"):
            return Reply("SRU has **24-hour security staff and CCTV** across academic blocks, hostels and gates.",
                         campus, chips=("Hostel security", "Anti-ragging policy"))
    if re.fullmatch(r"(?:does sru have |is there |do you have )?(?:an? )?ncc(?: unit)?", q):
        lines = quick_facts._lines(_CAMPUS, "**NCC**: Established")
        if len(lines) == 1 and (size := re.search(r"authorized strength of (\d+) cadets", lines[0])):
            return Reply(f"Yes. SRU’s **NCC unit** is part of the Warangal Group and has an authorised "
                         f"strength of **{size[1]} cadets**.", campus)
    if re.fullmatch(r"(?:(?:till what time|when|where|what time) (?:is|does) (?:the )?)?"
                    r"(?:student |student central )?help ?desk(?: (?:close|open|work|hours|timings?|location))?", q):
        lines = quick_facts._lines(_CAMPUS, "Located at the Main Administrative Office, functions till")
        if len(lines) == 1 and (closing := re.search(r"till (.+?)\.$", lines[0])):
            return Reply(f"The **Student Help Desk** at the Main Administrative Office is open until {closing[1]}.",
                         campus)
    if re.fullmatch(r"(?:is there |do you have |does sru have )?(?:a )?(?:swimming pool|pool for swimming)"
                    r"|can i (?:go )?swimming", q):
        return Reply("I can’t confirm a swimming pool on campus. The sports office can check current availability.",
                     campus, chips=("Sports facilities",))
    if re.fullmatch(r"(?:when|what time) (?:does|is) (?:the )?gym (?:open|close)"
                    r"|(?:what are (?:the )?)?gym (?:opening )?(?:hours|timings?)", q):
        return Reply("I can’t confirm gym hours. Check the current schedule with the sports office.", campus)
    if q in {"where is it", "where exactly", "where is that"}:
        # Only inherit an unambiguous facility from the immediately preceding question.
        named = re.findall(r"\b(?:gym|badminton|library|cafeteria|hostel|lab)\b", previous.casefold())
        if named in (["gym"], ["badminton"]):
            q = "where is the " + named[0]
    sport = re.fullmatch(
        r"(?:(?:is there|do you have|does sru have|where is|where can i (?:play|find)|can (?:i|we|students) play"
        r"|(?:and |but )?(?:what about|only|just)|tell me (?:only |just )?about|i(?: only| just)? (?:want|need|mean|meant)"
        r"(?: only| just)?(?: to know(?: about)?)?) )?"
        r"(?:a |an |the )?(?:campus )?(gym|gymnasium|badminton|cricket|football|basketball|volleyball|kabaddi|"
        r"table tennis|chess|carroms?|tennis|kho[ -]?kho|throw ?ball|running track|track)(?: (?:court|ground|facilities))?(?: available)?", q)
    if sport:
        name = sport[1].replace("gymnasium", "gym")
        name = re.sub(r"kho[ -]?kho", "kho-kho", re.sub(r"throw ?ball", "throwball", name)).replace("carroms", "carrom")
        lines = quick_facts._lines(_CAMPUS, "**Indoor Facilities**", "**Outdoor Facilities**")
        where, listed = campus_facts.location(), (campus_facts.SPORTS_SOURCE,)
        if name == "gym" and (gym := campus_facts.gym_location()):
            return Reply(f"The campus **gym** is **{gym}**." if q.startswith("where") else f"Yes, SRU has a **gym**. It is **{gym}**.", listed)
        if name.endswith("track") and where:
            return Reply(f"The **running track** is in the sports area **{where}**.", listed)
        if q.startswith("where"):                               # SRU, 23 Dec 2026: every sport but the gym is there
            known = name in {n.lower() for n in campus_facts.sports()}
            return Reply(f"You can play **{name}** in the sports area **{where}**.", listed) if known and where else None
        for kind, names in (("indoor", campus_facts.indoor()), ("outdoor", campus_facts.outdoor())):
            if name in {n.lower() for n in names}:              # SRU's list of 22 Dec 2026
                return Reply(f"Yes, SRU has {kind} facilities for **{name}**" + (f", **{where}**." if where else "."), listed)
        for line in lines:
            if re.search(rf"\b{re.escape(name)}s?\b", line, re.I) and name != "tennis":
                kind = "indoor" if "**Indoor Facilities**" in line else "outdoor"
                return Reply(f"Yes, SRU has {kind} facilities for **{name}**.", campus)
        if name == "tennis" and quick_facts._lines(_ACTIVITIES, "badminton, tennis"):
            return Reply("Yes, **tennis** is available at SRU’s sports complex.",
                         (_source(_ACTIVITIES, "Sports and fitness"),))
    return None


def _campus_followup(text: str, previous: str) -> Reply | None:
    if re.fullmatch(r"(?:which|what) (?:campus )?(?:blocks|buildings) (?:have wheelchair access|"
                    r"are wheelchair[- ]accessible)[?!. ]*", text):
        return Reply("We don’t have a verified list of wheelchair-accessible buildings yet. Before travelling, "
                     f"call or WhatsApp the campus visit team on **{config.CAMPUS_VISIT_PHONE}**. "
                     "Give them the building and room so they can check the step-free route and lift access.",
                     (_source(_VISITS, "Campus visit contact"),))
    if re.fullmatch(r"(?:do you|does (?:sru|sr university)) (?:offer|provide|have) "
                    r"(?:student |psychological )?counsell?ing(?: for (?:exam )?stress)?[?!. ]*", text):
        support = " ".join(quick_facts._lines(_CAMPUS, "**Psychological Counselling**"))
        if "Free, confidential" in support:
            return Reply("Yes. SRU offers **free, confidential psychological counselling**. "
                         "You can ask the student support team how to arrange a session for exam stress.",
                         (_source(_CAMPUS, "Student support and psychological counselling"),))
    if re.fullmatch(r"where (?:can|could|do) (?:my |our )?(?:parents|visitors|family) stay"
                    r"(?: when they visit| on campus| overnight)?[?!. ]*", text):
        campus_map = "10_admissions_presentation_oct2026.md"
        if quick_facts._lines(campus_map, "guest house"):
            return Reply("The campus map lists a guest house, but I can’t confirm overnight stays for parents. "
                         "Before travelling, ask campus reception about availability, eligibility and charges "
                         "for your dates.", (_source(campus_map, "Campus facilities map"),))
    if re.fullmatch(r"(?:హాస్టల్(?:‌?లో| లో) (?:వైఫై|వై-ఫై|wi-?fi) ఉందా|"
                    r"(?:क्या )?हॉस्टल में (?:वाईफाई|वाई-फाई|wi-?fi) है|"
                    r"hostel (?:lo wi-?fi (?:unda|undha)|mein wi-?fi hai))[?!. ।]*", text):
        wifi = " ".join(quick_facts._lines(_HOSTEL, "**High-Speed Wi-Fi Connectivity**"))
        if "24x7" in wifi and "rooms" in wifi:
            return Reply("Yes, the hostel rooms and common lounges have **24x7 Wi-Fi**.",
                         (_source(_HOSTEL, "Hostel Wi-Fi"),))
    if (re.fullmatch(r"(?:and )?(?:is it open (?:on )?|what about |on )?(?:sundays?|weekends?)(?: too| as well)?[?!. ]*", text)
            and re.search(r"\blibrary\b", previous, re.I)
            and not re.search(r"\b(?:and|or|hostel|office|reading hall)\b", previous, re.I)):
        hours = library.facts()
        if hours and hours.get("weekends"):
            return Reply(f"The library is open **{hours['weekends']}** on Saturdays, Sundays and holidays.",
                         (_source(library._FILE.name, library.SOURCE),))
    if re.fullmatch(r"when is (?:the )?next (?:fest|festival|event)[?!. ]*", text):
        event = campus_life.find_event(previous)
        if event and event.get("when"):
            return Reply(f"The listing for **{event['title']}** says **{campus_life._when(event)}**. "
                         "Other events may take place sooner.", (_source(_ACTIVITIES, "Campus events"),))


_CLUB_SOURCE = (_source(_ACTIVITIES, "Student clubs"),)
_CLUB_JOIN = "How can I join it?"


def _club_reply(text: str, previous: str, last_answer: str) -> Reply | None:
    """Use the club the student actually saw. Do not infer a choice from a list of several."""
    joining = re.fullmatch(r"(?:(?:how )?can (?:i|we)|how do (?:i|we)|how to) (?:join|register for|sign up for)"
                           r"(?: (?:it|them|that|this|(?:(?:a|the|this|that) )?(?:student )?clubs?))?[?!. ]*", text)
    activity = re.fullmatch(r"(?:what (?:do they|does it|do you) do(?: there)?|what activities(?: do they have)?|"
                            r"tell me more(?: about (?:it|them))?|what about its activities)[?!. ]*", text)
    if joining or activity:
        context = last_answer or previous
        names = [club for club in campus_life.CLUBS if f"**{club[1]}**" in context]
        if not names and re.search(r"\bclubs?\b", context, re.I):
            names = campus_life.find_clubs(context)
        from .counsellor_updates import needs_update
        pending_club = needs_update(context)
        if len(names) == 1 and not pending_club:
            club = names[0]
            if joining:
                return Reply(f"For the **{club[1]}**, ask Student Affairs for the coordinator’s contact. "
                             "They can confirm the next meeting and whether you need to register.", _CLUB_SOURCE)
            return Reply(f"**{club[1]}**\n\n{club[3]}", _CLUB_SOURCE, chips=(_CLUB_JOIN,))
        if len(names) > 1 and not re.search(r"\b(?:a |student )clubs?\b", text):
            return Reply("Which club did you have in mind?", _CLUB_SOURCE, chips=tuple(c[1] for c in names[:4]))
        if joining and re.search(r"\bclubs?\b", text):
            return Reply("Ask Student Affairs for the club coordinator’s contact. Check when the next meeting is "
                         "and whether you need to register. I don’t have a confirmed sign-up date.", _CLUB_SOURCE)
        if "Architecture Club" in context and pending_club:
            if joining:
                return Reply("I can’t verify an Architecture Club sign-up. Ask Student Affairs whether a group is "
                             "active this semester and who coordinates it.", _CLUB_SOURCE)
            return Reply("I can’t verify any Architecture Club activities. The **Designing and Branding Club** "
                         "focuses on visual communication and branding.", _CLUB_SOURCE)
        return None
    match = re.fullmatch(r"(?:(?:do (?:we|you|sru) have|does (?:sru|sr university) have|is there|what about|"
                         r"tell me about) )?(?:(?:an?|any|the) )?([a-z &-]{2,32}) club(?: at sru)?[?!. ]*", text)
    if not match:
        return None
    topic = match[1].strip()
    club = campus_life.find_club(topic + " club")
    if club and topic in {club[1].lower().removesuffix(" club"), *club[2].lower().split(", ")}:
        return Reply(f"Yes, SRU has a **{club[1]}**. {club[3]}", _CLUB_SOURCE, chips=(_CLUB_JOIN,))
    if topic in {"architecture", "architectural"}:
        return Reply("SR University hasn’t confirmed whether an **Architecture Club** "
                     "is active this semester. A counsellor can check with Student Affairs.\n\n"
                     "Are you looking for architectural projects or a creative design club?",
                     _CLUB_SOURCE, chips=("Architectural projects", "Designing and Branding Club"))


def _ranking_overview(text: str) -> Reply | None:
    if not re.fullmatch(r"(?:(?:what (?:is|are)|show(?: me)?|tell me(?: about)?|give me|list) (?:the )?)?"
                        r"(?:(?:sru|sr university)(?:['’]s)? )?(?:university )?rankings?"
                        r"(?: (?:of|for|at) (?:sru|sr university))?[ ?.]*", text):
        return None
    source = "11_official_website_facts_nov2026.md"
    lines = quick_facts._lines(source, "**NIRF ", "**Times Higher Education World", "**QS World")
    rows = []
    for line in lines:
        nirf = re.match(r"\*\*NIRF (\d{4}):\*\* (\d+\w+) in the Engineering category.*?([\d–-]+) band in the University category", line)
        world = re.match(r"\*\*(Times Higher Education|QS) World University Rankings(: Asia)? (\d{4}):\*\* ([\d–-]+) band", line)
        if nirf:
            rows.extend([f"- **NIRF {nirf[1]} Engineering** — {nirf[2]}",
                         f"- **NIRF {nirf[1]} University** — {nirf[3]} band"])
        elif world:
            label = "QS Asia" if world[2] else "Times Higher Education World"
            rows.append(f"- **{label} {world[3]}** — {world[4]} band")
    if rows:
        return Reply("SR University reports these results by category.\n\n" + "\n".join(rows),
                     (_source(source, "Rankings and accreditations"),))


_DIRECTIONS = re.compile(
    r"(?:(?:please |then )?(?:(?:share|send|give|show)(?: me)? |can you share )?(?:the )?"
    r"(?:(?:sru|sr university|campus) )?(?:google maps?(?: (?:location|link|directions))?|map link|directions)"
    r"(?: (?:of|for|to) (?:the )?(?:sru|sr university|campus|college))?|"
    r"(?:then )?how (?:can i |do i |can we |to )(?:come|reach|get)(?: to)? (?:the )?"
    r"(?:clg|college|campus|sru|sr university))[?.! ]*")


def _conversation_detail(text: str, previous: str) -> Reply | None:
    """Resolve specific requests before they can re-open an unrelated course or fee form."""
    link = re.fullmatch(r"(?:(?:share|send|show|give)(?: me)? )?(?:the )?link(?: please)?[?.! ]*", text)
    if _DIRECTIONS.fullmatch(text) or (link and _DIRECTIONS.fullmatch(previous.strip())):
        address = config.CAMPUS_ADDRESS.strip()
        if address:
            url = "https://www.google.com/maps/search/?api=1&query=" + quote(address, safe="")
            intro = "Open the campus location and tap **Directions** to choose your starting point." if link else address
            return Reply(f"{intro}\n\n[Open in Google Maps]({url})",
                         (_source(_VISITS, "Campus visit address"),),
                         chips=("Plan a campus visit", "University bus routes"))
    photos = re.fullmatch(r"(?:(?:provide|send|show|share)(?: me)? )?(?:some )?(hostel )?(?:photos|pictures)"
                          r"(?: of (?:the )?(hostels?))?[.?! ]*", text)
    if photos and (photos[1] or photos[2] or re.search(r"\bhostels?\b", previous)):
        return Reply("I can’t verify a current hostel photo gallery. You can explore the rooms and dining "
                     "facilities through the hostel videos or ask to see them on a campus visit.",
                     chips=("Show hostel videos", "Hostel facilities"))
    if re.fullmatch(r"baa(?: branches| courses)?(?: list)?[?.! ]*", text):
        return Reply("Did you mean **BA** (Arts) or **BBA** (Business Administration)?",
                     chips=("BA courses", "BBA branches"))
    if re.fullmatch(r"(?:can|could|may) (?:i|we) (?:taste|try|sample) (?:the )?(?:hostel|mess) food"
                    r"(?: (?:on|during) (?:a |my )?(?:campus )?visit)?[?.! ]*", text):
        return Reply("I can’t confirm whether visitors can sample a hostel meal. "
                     "Before travelling, ask Admissions if the mess allows a tasting on your visit date.",
                     chips=("Hostel menu", "Plan a campus visit"))
    if re.fullmatch(r"sbtet[.?! ]*", text) and re.search(r"b\.?tech|eligib|lateral|diploma", previous, re.I):
        fact = fact_service.get_fact("fact.admissions.lateral_entry")
        if fact and fact_service._is_active(fact) and (fact.metadata or {}).get("ecet_required"):
            return Reply("If you’re studying for an SBTET diploma, the board name alone doesn’t establish eligibility. "
                         "B.Tech lateral entry requires a **qualifying ECET rank**.\n\nWhich diploma branch are you in?",
                         (_source("fact.admissions.lateral_entry", "Lateral entry requirements"),))
    words = set(re.findall(r"[\w₹%]+", text.replace(".", "")))
    if "pdf" in words and words & {"fee", "fees"}:
        # Use catalogue aliases for the programme part. Extra requests need the normal agent.
        extra = words - {"please", "provide", "send", "give", "show", "share", "me", "the", "pdf", "of", "for",
                         "fee", "fees", "details", "structure", "download", "a", "link"}
        aliases = (alias for course in fees.load_data()["programs"].values() for alias in course["aliases"])
        if extra <= set(re.findall(r"\w+", " ".join(aliases).casefold())):
            return Reply("I can’t verify a direct PDF download. Check the programme and academic year on the "
                         f"[official fee portal]({config.FEE_PORTAL_URL}).")
    if (words & {"fees", "fee", "tuition", "charge", "charges"} and "library" in words
            and words & {"exam", "examination"} and words & {"transport", "transportation", "bus"}
            and words & {"included", "separate", "separately"} and words <= {
                "are", "is", "do", "i", "pay", "the", "exam", "examination", "library", "transport", "transportation",
                "bus", "fee", "fees", "charge", "charges", "tuition", "included", "in", "and", "or", "they",
                "paid", "separate", "separately"}):
        policy = fees.load_data()
        charges = policy["charges"]
        if (policy.get("verified") and not any("library" in k for k in charges)
                and charges.get("exam_fee", {}).get("kind") == "per_semester"
                and charges.get("bus", {}).get("kind") == "yearly" and charges["bus"].get("optional")):
            return Reply(f"For **{policy['academic_year']}**, exam fees and optional transport are separate from tuition.\n\n"
                         f"- **Exams:** {fees.inr(fees.charge_amount('exam_fee'))} per semester.\n"
                         f"- **University bus:** {fees.transport_fee_notice()}\n"
                         "- **Library:** No separate library charge is itemised on this card.",
                         (_source(policy["policy_id"], policy["source"]),))
    return None


def lab_choice(label: str) -> Reply | None:
    """Resolve the public lab picker from the handbook after dialogue confirms the selection."""
    file = "13_laboratories_and_research_centers.md"
    terms = {
        "AI & Computer Science": ("Artificial Intelligence & Machine Learning Lab", "Data Science & Big Data Analytics Lab",
                                  "Cybersecurity & Network Security Lab"),
        "Robotics & IoT": ("Robotics & Automation Lab", "Internet of Things (IoT) Project Lab", "IoT & ESDM Lab"),
        "Electronics": ("VLSI Design Lab", "Digital Signal Processing (DSP) Lab", "Microprocessors & Microcontrollers Lab"),
        "Agriculture": ("Experimental Farm", "Soil Science & Agricultural Chemistry Lab", "Agronomy & Crop Physiology Lab"),
    }.get(label)
    if terms and (items := quick_facts._lines(file, *terms)):
        lines = ["- " + line for line in items if len(line) < 120]
        if lines:
            return Reply(f"For **{label}**, SRU lists these facilities.\n\n" + "\n".join(lines),
                         (_source(file, "Laboratories and research centres"),),
                         chips=("SRiX facilities", "Library timings", "Student clubs"))
    return None


_RESEARCH_FACT = "fact.research.publications_patents"
_PATENT_COUNT = re.compile(r"\bpatents?\b", re.I)
_PATENT_WORDS = frozenset("""
how many much what is the number count total of and so then tell me please patent patents application applications were are was
have has had been be got get did do does sru sr university your you they there it its by at in from with to date far till now
until granted grant approved filed file published received actually really exactly only just
""".split())


def _patents(text: str) -> Reply | None:
    """Granted patents and filed applications are different counts. Answer the one asked, name the other."""
    words = re.findall(r"[a-z]+", text)
    asked = (_PATENT_COUNT.search(text) and re.search(r"\b(?:how many|number|count|total)\b", text) and set(words) <= _PATENT_WORDS)
    fact = fact_service.get_fact(_RESEARCH_FACT) if asked else None
    if not fact or not fact_service._is_active(fact):
        return None
    filed, granted = (re.search(p, fact.statement) for p in (r"filed ([\d,]+\+?) patents", r"([\d,]+) granted"))
    if not (filed and granted):
        return None
    source = (_source(fact.fact_id, "SRU research figures"),)
    if {"filed", "file", "application", "applications"} & set(words) and not {"granted", "grant", "approved"} & set(words):
        return Reply(f"SRU reports **{filed[1]} patent applications** filed. Of these, it lists **{granted[1]}** as granted.", source)
    return Reply(f"SRU reports **{granted[1]} patents granted**. That is separate from its **{filed[1]} applications** filed. "
                 "Both are overall totals, listed without a year range.", source)


def read(message: str, history: list, *, source: str, roman: str = "") -> Reply | None:
    text = message.strip().casefold()
    if source in ("typed", "button") and (answer := _patents(text)):
        return answer
    if source in ("typed", "button") and text in {"library e-resources", "library e resources"}:
        resources = (library.facts() or {}).get("eresources")
        if resources:
            return Reply("SRU’s library lists these digital resources for your coursework and research.\n\n"
                         + "\n".join("- **" + name + "**" for name in resources),
                         (_source(library._FILE.name, library.SOURCE),), chips=("Library timings", "Campus tour"))
    if source in {"typed", "button"} and re.fullmatch(
            r"(?:how much |what (?:is the |percentage of )?|minimum )?(?:crt |placement training )?attendance"
            r"(?: is (?:required|needed))? (?:in|for|during) (?:campus recruitment training|placement training|crt)"
            r"|(?:what is the )?(?:minimum )?(?:placement training|crt) attendance(?: requirement| required)?",
            text.strip(" ?.!")):
        return Reply("SRU requires at least **90% attendance** in Campus Recruitment Training (CRT), "
                     "including mock interviews, coding assessments and soft skills workshops. "
                     "Would you like to check the other placement requirements?",
                     (_source("05_career_and_placement_policy.md", "CRT attendance"),),
                     chips=("Placement eligibility criteria", "Minimum CGPA requirements"))
    if source in {"typed", "button"} and re.fullmatch(
            r"(?:what (?:happens|should i do) if i (?:miss|missed)|i missed) (?:a |my )?mock interview"
            r"(?: due to illness| because i was (?:ill|sick))?", text.strip(" ?.!")):
        return Reply("Contact **CSSP** promptly with the interview date and reason for missing it. "
                     "Ask whether another slot is possible and how the absence affects your CRT attendance. "
                     "A replacement slot depends on CSSP’s approval.",
                     (_source("05_career_and_placement_policy.md", "CRT attendance"),),
                     chips=("CRT attendance", "Placement eligibility criteria"))
    if source == "button" and text == fee_journey.LOAN_CHIP.casefold():
        bank = education_loans._fact(education_loans.BANK_FACT)
        if bank and bank.verification_status == "verified" and fact_service._is_active(bank):
            return Reply("For an education loan, take your SRU admission letter and official fee structure "
                         "to a bank. Ask how much of the remaining fee it can cover after scholarships. "
                         "The bank decides the amount and terms.",
                         (_source(education_loans.BANK_FACT, "Education loan options"),),
                         chips=tuple(education_loans.chips(text)))
    if source == "button" and _SCHEME.fullmatch(text):
        return _scheme()
    if source in {"typed", "button"} and len(text) < 250 and not re.search(
            r"\b(?:register|call me|callback|contact me|book|reserve|fees?|admission|scholarships?|"
            r"intermediate|12th|examination|exam dates?|supplementary exam|promotion|detention)\b", text):
        question = text.strip(" ?.!")
        last = next((h.get("text", "") for h in reversed(history) if h.get("role") in ("model", "assistant")), "")
        related = bool(re.search(r"no active backlogs|campus drives|backlog rules|placement eligibility", last, re.I))
        # A follow-up asks for policy, never a stored verdict about the student.
        if related and re.fullmatch(r"(?:can i (?:attend|apply for|do) |what about )?internships?", question):
            return _placement_detail("internships with backlogs", roman)
        if related and re.fullmatch(r"(?:(?:how|what) about |and |for )?" + _NAMED_COMPANY.pattern, question, re.I):
            return _placement_detail(question + " campus placements backlog rules", roman)
        if related and re.fullmatch(r"(?:what is the )?(?:minimum|min) cgpa(?: requirements?)?|eligibility criteria", question):
            return _placement_detail("placement eligibility criteria", roman)
        if (re.search(r"\b(?:backlogs?|arrears?|passed all subjects except)\b", question) and
                re.search(r"\b(?:i |i['’]ve |my |before clearing|no active|placements?|internships?|drives?)", question)
                and not re.search(r"\b(?:inter|10\+2|diploma|hostel|degree certificate|refund|attendance shortage)\b", question)):
            q = question if re.search(r"placements?|internship|drives?", question) else question + " campus placement"
            if answer := _placement_detail(q, roman):
                return answer
    if source == "button" and text in {
        "placement eligibility criteria",
        "minimum cgpa requirements",
        "placements with cleared backlogs",
    }:
        q = "minimum cgpa required for placements" if text == "minimum cgpa requirements" else text
        if detail := _placement_detail(q, roman):
            return detail
    if source in ("typed", "button") and len(text) <= 100:
        last = history[-1] if history else {}
        last_answer = last.get("text", "") if last.get("role") in ("model", "assistant") else ""
        prior = next((h.get("text") or "" for h in reversed(history) if h.get("role") == "user"), "")
        if basic := _campus_basics(text, prior, typed=source == "typed"):
            return basic
        if "architectural projects or a creative design club" in last_answer and text in (
                "design", "visual design", "creative design", "design club"):
            return _club_reply("design club", prior, last_answer)
        if "architectural projects or a creative design club" in last_answer and text in (
                "architectural projects", "architecture", "projects"):
            return Reply("For building design or model-making projects, ask Student Affairs which student teams "
                         "are currently active. I can’t confirm an architectural project from the club directory.",
                         _CLUB_SOURCE)
        if club := _club_reply(text, prior, last_answer):
            return club
    if source != "typed" or len(text) > 480 or re.search(r"\b(?:call me|call[- ]?back|contact me|book|reserve|register me)\b", text):
        return None
    if re.fullmatch(r"(?:do (?:design|b\.?des) students need (?:prior )?drawing skills before joining|"
                    r"(?:is|are) (?:prior )?drawing (?:skills? )?(?:required|mandatory) for (?:design|b\.?des))[?.! ]*", text):
        return Reply("We don’t have a confirmed update from SR University on whether prior drawing skills "
                     "are required for **B.Des** yet.")
    compact = re.sub(r"[\s.?!]", "", text)
    english = re.fullmatch(r"maenglish(?:eligibility|coursedetails)", compact)
    chemical = re.fullmatch(r"(?:are|have)?(?:the)?admissions?(?:started|open)f+or(?:the)?"
                            r"chemicaleng(?:in|g)?e*ring(?:branc[he]e?)?", compact)
    if english or chemical:
        label = "MA English" if english else "B.Tech Chemical Engineering"
        return Reply(f"SR University hasn’t confirmed a 2027–28 intake for **{label}**.",
                     (_source(_CURRICULUM, "SRU programmes for 2027–28"),),
                     chips=("View PG programmes" if english else "View UG programmes",))
    if re.fullmatch(r"(?:b\.?\s?tech\.?\s*[-–]?\s*)?(?:me|mechanical(?: engineering)?)\s*\(?"
                    r"robotics (?:and|&) automation\)?(?: course details)?[.?! ]*", text):
        lines = quick_facts._lines(_CURRICULUM, "B.Tech Mechanical Engineering: specialisations")
        if any("Robotics and Automation" in line for line in lines):
            return Reply("For 2027–28, SRU offers **Robotics and Automation** as a specialisation in "
                         "**B.Tech Mechanical Engineering**.\n\nWould you like to check eligibility or placements?",
                         (_source(_CURRICULUM, "Engineering programmes for 2027–28"),),
                         chips=("B.Tech Mechanical eligibility", "Mechanical placements"))
    visit = _visit_information(text)
    if visit:
        return visit
    # A concern about missing the minimum is not enough evidence to decide eligibility.
    if re.fullmatch(r"(?:(?:hi|hey|buddy)[, !]*)*(?:i am|i[’']m|i think i am) (?:not eligible|ineligible) "
                    r"for (?:the )?[a-z. ]{2,24}[.!? ]*", text):
        key = fees.find_program(text)
        policy = fees.load_data()
        if key and fees.is_pg_program(key) and policy.get("verified"):
            minimum = eligibility.show_percent(eligibility.thresholds(key)["floor"])
            return Reply(f"Which requirement are you concerned about? For {fees.short_name(key)}, "
                         f"the minimum is **{minimum}** in the qualifying degree. "
                         "Your Intermediate marks alone don’t decide postgraduate eligibility.",
                         (_source("fee-policy-" + policy["academic_year"], policy["source"]),))
    if re.fullmatch(r"(?:where (?:is|are)|how (?:can|do) i (?:reach|find)) (?:the )?"
                    r"[a-z. ]{2,48} (?:block|building|department|laboratory|lab)s?"
                    r"(?: located)?(?: (?:on|in) (?:the )?campus)?[.?! ]*", text) and not re.search(
                        r"\b(?:and|or|also|fees|hostel|bus|placement)\b", text):
        return Reply(guidance.helpful_gap(text, "", repeated=bool(history and any(
            h.get("role") == "user" and (h.get("text") or "").casefold() == text for h in history[-4:]))))
    previous = next((h.get("text") or "" for h in reversed(history) if h.get("role") == "user"), "")
    if detail := _conversation_detail(" ".join(text.split()), previous.casefold()):
        return detail
    if rankings := _ranking_overview(text):
        return rankings
    if activities := _campus_followup(text, previous):
        return activities
    degree = _degree_followup(text, previous)
    if degree:
        return degree
    if not re.search(
            r"bus|transport|medium|teach|taught|instruction|lecture|class|pay|accept|lateral|library|fail|pass|"
            r"fee|tuition|cost|vidya|iep|international|\+|%|percent|offer|available|have|out[- ]?pass|"
            r"menu|meals|veg|guest|batch|group|placement|placment|placed|backlog|arrear|internship|interview|"
            r"recruiter|microsoft|amazon|servicenow|infosys|accenture|cognizant|wipro|tcs|package|pakage|ctc|cgpa|salary|earn|paid|remuneration|"
            r"start[- ]?up|director|admissions?|dean|bad|downsides|drawbacks|disadvantages|cons\b|nirf|"
            r"application|scholarship|number|first|1st|#1|20\d\d|\d\d[a-z]{2,4}\d", text):
        return None
    asks = conversation.parts(text)
    if not 1 <= len(asks) <= conversation.MAX_ASKS:
        return None
    # One fallback decision can cover several questions about the same interrupted transfer.
    # Don't let the word "fee" open an unrelated domestic fee calculation.
    if len(asks) > 1 and guidance.international(asks[0]) and all(
            re.fullmatch(r"(?:will i lose (?:all |my )?credits|(?:what about |will there be a )?(?:the )?"
                         r"fee difference(?: untunda)?|will (?:my )?credits (?:count|transfer))[ ?.]*", q.strip())
            for q in asks[1:]):
        issue = guidance.concern(asks[0])
        if issue and issue.kind == "fallback":
            return _one(asks[0], previous, roman=roman)
    replies = []
    focused = False
    for part in asks:
        answer = _one(part.strip(), previous if len(asks) == 1 else "", roman=roman if len(asks) == 1 else "")
        if answer:
            focused = True
        elif len(asks) > 1:
            # Independent availability facts can accompany a special question. Never mix in a quote or action.
            fact = conversation.independent_fact(part, {}, {})
            issue = guidance.concern(part)
            if fact:
                answer = Reply(fact)
            elif issue and "gym is inside" in issue.subject and quick_facts._lines(
                    _HOSTEL, "dedicated gymnasium with fitness trainers"):
                answer = Reply("SRU lists a gym with trainers among the hostel amenities. " + issue.gap(),
                               (_source(_HOSTEL, "Hostel fitness facilities"),))
        if not answer:
            return None
        if answer not in replies:
            replies.append(answer)
    if not focused:
        return None
    sources = {s["document_id"]: s for answer in replies for s in answer.sources}
    merged_chips = tuple(dict.fromkeys(c for r in replies for c in r.chips))[:3]
    return Reply("\n\n".join(r.text for r in replies), tuple(sources.values()), all(r.localised for r in replies), chips=merged_chips)
