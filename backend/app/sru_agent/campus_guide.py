"""Source selection for Gemini and the companion UI. No generated answers are stored."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from . import fees, placement_brochure, placements, quick_facts
from .handbook_context import _passage_block
from .lingo.normalize import understood

_HOSTEL = "04_hostels_rules_and_discipline_code.md"
_CAREER = "05_career_and_placement_policy.md"
_CATALOG = Path(__file__).resolve().parents[1] / "data" / "recruiters.json"
_HOUSING = re.compile(r"\b(?:host[ae]ls?|hostle|hstel|dorms?|accommodation|residence halls?|hostelrooms?)\b")
_FACILITIES = re.compile(
    r"\b(?:infra(?:structure)?|facilit\w*|amenit\w*|rooms?|dorms?|furnish\w*|furniture|beds?|wardrobes?|cupboards?|"
    r"mattress\w*|water|laundry|wi[ -]?fi|internet|study (?:area|hall|room)s?|mess|dining|food|security|safety|"
    r"security guards?|cctv|life|living|accommodation|vasathulu|vasatulu|suvidha\w*)\b"
    r"|सुविध|कमरे|कमरा|सामान|पानी|సౌకర్య|వసతు|రూమ్|గదుల")
_HIRING = re.compile(
    r"\b(?:recrui\w*|recuit\w*|compan(?:y|ies|ys|ieslo)|employers?|firms?|hiring|hire[sd]?|who pays the most|highest[ -]paying|select(?:ion|ions|ed)|"
    r"top packages?|best packages?|biggest packages|packages|paymasters?|kampani\w*)\b"
    r"|कंपन|कम्पन|भर्ती|चयन|पैकेज|కంపెన|సెలక్ష|ప్యాకేజ")
_VOLUME = re.compile(r"\b(?:selections?|selected|most|volume|bulk|mass|maximum (?:hires|students)|more students)\b|चयन|भर्ती|సెలక్ష")
_PAY = re.compile(r"\b(?:packages?|ctc|paying|pays?|salary|salaries)\b|पैकेज|ప్యాకేజ")
_PLACEMENT = re.compile(r"\b(?:placement[s]?|placments?|placements?ki|plcmnts?|campus drives?)\b")
_OTHER = re.compile(
    r"\b(?:fees?|price|cost|charges?|tuition|scholarships?|admission|eligib\w*|interest|dates?|rules?|"
    r"bus|transport|transfer|partners?|exchange|international|universities|ranking|internships?|loans?|stipend|"
    r"cutoff|rate|cgpa|criteria|training|role[s]?|syllabus|labs?|average|median|stats|salary|lpa|offers?|20\d\d|"
    r"availability|distance|inside|location|timings?|time|when|where|curfew|apply|visit|guarantee\w*)\b|[₹%]")
_SKIP = re.compile(r"\b(?:videos?|reels?|photos?|pictures?|youtube|callback|cancel|remove|book|register|refund|"
                   r"seat selection|selection (?:criteria|process|test|round)|hostel selection|room selection)\b")


@lru_cache(maxsize=1)
def directory() -> dict:
    return json.loads(_CATALOG.read_text(encoding="utf-8"))


def recruiter_groups() -> list[dict]:
    data = directory()
    return [{"label": label, "items": data[key]} for key, label in
            (("packages", "Top Packages"), ("selections", "As per Selections"))]


# Labels identify handbook rows. The descriptions themselves are read from the same
# source that the answer uses, so changes to rules and timings appear on both surfaces.
_ROOMS = (
    ("Rooms", ("Spacious Rooms", "Well-Furnished Living Spaces", "High-Speed Wi-Fi", "Dedicated Study Areas")),
    ("Daily life", ("Utilities", "Mega Dining Hall", "Healthy & Hygienic Food", "Recreational Spaces")),
    ("Safety", ("Security & Surveillance", "Medical Support & Emergency Care")),
)


@lru_cache(maxsize=1)
def hostel_groups() -> list[dict]:
    groups = []
    for label, keys in _ROOMS:
        items = []
        for line in quick_facts._lines(_HOSTEL, *keys):
            match = re.fullmatch(r"\*\*(.+?)\*\*:\s*(.+)", line)
            if match:
                name, detail = match.groups()
                # The newer inventory adds a room type missing from the older handbook.
                # Include only labels here. Prices always go through the fee flow.
                if name == "Spacious Rooms":
                    options = [fees.HOSTEL_LABELS[k] for k in fees.hostel_per_year() if k in fees.HOSTEL_LABELS]
                    if options:
                        name, detail = "Room options", " · ".join(options)
                items.append({"title": name, "detail": detail.replace("**", "")})
        if items:
            groups.append({"label": label, "items": items})
    return groups


@dataclass(frozen=True)
class Guide:
    topic: str
    passage: str
    direction: str
    card: dict
    focused: bool
    chips: tuple[str, ...]


def _housing(text: str, focused: bool) -> Guide | None:
    groups = hostel_groups()
    if not groups:
        return None
    focus = ("Safety" if re.search(r"safety|security|cctv|medical|emergency", text) else
             "Daily life" if re.search(r"laundry|water|mess|food|meals?|dining|పానీ|पानी", text) else "Rooms")
    index = next((i for i, group in enumerate(groups) if group["label"] == focus), 0)
    rows = [f"{r['title']}: {r['detail']}" for group in groups for r in group["items"]]
    room = next((r for r in rows if r.startswith("Room options:")), None)
    if room:
        rows.remove(room)
    if re.search(r"mess|food|dining|meals?|breakfast|dinner", text):
        rows.extend(quick_facts._lines(_HOSTEL, "| **Breakfast", "| **Lunch", "| **Snacks", "| **Dinner"))
    facts = _passage_block("Hostel rooms, amenities and dining", _HOSTEL, "\n".join(rows))
    if room:
        policy = fees.load_data()
        facts += "\n" + _passage_block("Room configurations", policy["source_document"], room)
    blocks = quick_facts._lines("09_verified_sru_facts.md", "Dedicated separate hostel blocks")
    if blocks:
        facts += "\n" + _passage_block("Hostel blocks", "09_verified_sru_facts.md", blocks[0])
    return Guide("hostel", facts,
                 "Describe the specific part of hostel life they asked about. For a broad question, explain what "
                 "students get in their room, then two practical details in short bullets. For a follow-up, "
                 "answer just that point. Never infer a particular block, bathroom type, quality or vacancy. "
                 "The room and amenities guide is below the reply. No fee intake for a facilities question.",
                 {"type": "campus_guide", "topic": "hostel", "title": "Hostel facilities",
                  "groups": groups, "initial": index}, focused,
                 ("Hostel room options", "Mess timings", "Hostel in-time rules"))


def _placement_results(view: str) -> Guide | None:
    from app.services.card_service import PLACEMENT_EXCELLENCE_CARD as poster
    results = placements.highlights(view)
    if not results:
        return None
    evidence = _passage_block("Placement results reported by SR University", placements.PACKAGES,
                              json.dumps(results, ensure_ascii=False))
    support = quick_facts._lines(_CAREER, "coordinate all campus recruitment", "mock interviews")
    evidence += "\n" + _passage_block("Placement preparation", _CAREER, "\n".join(support))
    return Guide("placements", evidence,
                 "The placement card shows " + ("yearly highs only." if view == "years" else
                 "the record, engineering average, offers, internships, recruiters and yearly highs."),
                 {"type": "campus_guide", "topic": "placements", "title": "Campus recruiters",
                  "poster": {"image_url": poster["image_url"], "image_alt": poster["image_alt"],
                             "superstars": results["years"]},
                  "view": view, "highlights": results, "initial": 0,
                  "groups": recruiter_groups() if view == "overview" else []}, True,
                 ("Placement training", "Internships", "Placement videos"))


def _recruiters(text: str, focused: bool) -> Guide:
    data = directory()
    volume, pay = bool(_VOLUME.search(text)), bool(_PAY.search(text))
    # "Most" in a pay question describes pay, not the number of students hired.
    if pay and not re.search(r"select|hir(?:e|ing)|bulk|mass|volume|चयन|भर्ती|సెలక్ష", text):
        volume = False
    groups = recruiter_groups()
    index = 1 if volume and not pay else 0
    requested = [groups[index]] if volume != pay else groups
    facts = [data["scope"], *(g["label"] + " in order: " + ", ".join(g["items"]) for g in requested)]
    if not (volume or pay or _HIRING.search(text)):
        facts.extend(quick_facts._lines(_CAREER, "Total Job Offers", "Total Internships"))
    return Guide("placements", _passage_block(data["source"], _CATALOG.name, "\n".join(facts)),
                 "Use the supplied order for each requested recruiter list. Give the leading examples in one "
                 "sentence per requested category and explain the distinction if useful. The full lists are below. "
                 "Never substitute offer counts for selections, infer CTC from order, promise jobs or conflate "
                 "academic partners with employers. Only attribute results to a branch if separate evidence says so.",
                 {"type": "campus_guide", "topic": "placements", "title": "Campus recruiters",
                  "groups": groups, "initial": index}, focused,
                 ("Highest package by year", "Placement training", "Internships"))


def read(message: str, state: dict, *, mixed_fees: bool = False) -> Guide | None:
    """Carry a subject across a short follow-up, never across an unrelated question."""
    text = understood(message).casefold()
    if _SKIP.search(text):
        return None
    view = placements.overview(message)
    if view and not mixed_fees:
        # "Placements" selected from a programme menu belongs to that programme.
        if (state.get("dialogue") or {}).get("step") == "program_aspect":
            return None
        return _placement_results(view)
    prev = state.get("active_topic")
    housing = bool(_HOUSING.search(text))
    placement = bool(_PLACEMENT.search(text))
    follow = len(text.split()) <= 10
    infra = bool(_FACILITIES.search(text))
    hiring = bool(_HIRING.search(text))
    if not (housing or placement or hiring) and follow:
        housing = prev == "hostel" and infra and not re.search(r"\b(?:campus|classroom|library|labs?|sports?|medical college|gym|canteen|college|university|department)\b", text)
        hiring = prev == "placements" and bool(_VOLUME.search(text) or _PAY.search(text))
    if re.search(r"\b(?:do not|no|without|remove) (?:a |the )?hostel\b", text):
        return None
    if mixed_fees:
        # Do not add a facilities overview to a simple request for a room price.
        infra = bool(re.search(r"infra|facilit|amenit|furni|mess (?:menu|food)|water|security|wi[ -]?fi|laundry", text))
    # An employer visiting for recruitment is not a prospective student planning a trip.
    subject = re.sub(r"\b(?:visit|visiting|visits)\b", "", text) if hiring and not _PERSONAL_VISIT.search(text) else text
    focused = not (_OTHER.search(subject) or (housing and (placement or hiring)) or
                   re.search(r"\b(?:compare|versus|vs|and also|as well as)\b", text))
    if housing and (infra or re.fullmatch(r"(?:(?:about|tell me about|how (?:is|are)) )?(?:the )?hostels?[?.! ]*", text)):
        return _housing(text, focused and not mixed_fees)
    if housing:
        return None
    if hiring or (placement and not _OTHER.search(subject)):
        if re.search(r"\b(?:top|best|maximum) (?:package|ctc|offer)\b", text) and not re.search(r"compan|recruit", text):
            return None
        if re.search(r"\b(?:avg|highest|total|count|how many|percentage|percent|how much|median|number of)\b", text) and not (
                hiring and re.search(r"highest[ -]paying|highest paid|highest package companies", text)):
            return None
        # A university-wide list cannot stand in for a company count or a historical cohort.
        if re.search(
            r"\b(?:how many|number of|count of) (?:\w+ ){0,2}(?:recruiters?|companies|firms|employers?|offers?)\b"
            r"|\b(?:20\d\d|gpa|cgpa|backlogs?|requirements?|process|cutoff|eligib\w*|criteria|drive rules|attendance|"
            r"training|internships?|guarantee\w*|definitely|assur\w*|batches|offer counts?|median|average|analytics|did not|didn't|not hire|"
            r"never hired|did .+ hire|does .+ hire|last year|this year|previous year)\b", text
        ) or placement_brochure.scoped(understood(message)):
            return None
        if not placement and not re.search(r"recrui|compan|firms?|employers?|who pays the most|highest[ -]paying|कंपन|कम्पन|కంపెన|top packages|packages|hires?|hiring|ప్యాకేజ|पैकेज", text):
            if prev != "placements" and not re.search(r"\b(?:by|per|most|top) selections?\b", text):
                return None
        if re.search(r"\b(?:record|highest package)\b", text) and not re.search(r"companies|recruiters|selections", text):
            return None
        return _recruiters(text, focused and not mixed_fees)
    return None


_PERSONAL_VISIT = re.compile(
    r"\b(?:i|we|parents?|family) (?:also |can |want to |would like to |like to |plan to |come to )?visit\b"
    r"|\b(?:plan|schedule|book|arrange|request) (?:a |my |our |the )?(?:campus )?visit\b"
    r"|\b(?:a|my|our|the|in[ -]person) campus visit\b|\bhow (?:can i |to )?visit\b")
_VISIT = re.compile(
    r"\b(?:campus visit|visit (?:the |your )?(?:sru|sr university|campus|university)|visiting (?:hours|timings?)|"
    r"in[ -]person (?:campus )?(?:visit|tour)|visit (?:on|this|next|tomorrow|today))\b")
_COMPANY = re.compile(r"\b(?:recruit\w*|companies|firms|employers?|placements?|hiring|hires?)\b")


def for_chat(message: str, state: dict, *, typed: bool, mixed_fees: bool) -> Guide | None:
    """Keep recruiter visits, hostel visitor rules and an applicant's own trip distinct."""
    guide = read(message, state, mixed_fees=mixed_fees)
    text = understood(message).casefold()
    if re.search(r"\b(?:virtual|videos?|website|portal|webpage|online tour|cancel|callback|call me|do not|don't|not visiting)\b", text):
        return guide
    if _HOUSING.search(text) and not re.search(r"\bcampus visit\b|\bvisit (?:the )?campus\b", text):
        return guide
    personal = bool(_PERSONAL_VISIT.search(text))
    if not personal and (_COMPANY.search(text) or not _VISIT.search(text)):
        return guide
    if not typed and not guide:
        return None  # keep the existing in-person visit button and callback sequence
    from . import tools
    contact = tools.campus_visit_contacts()
    source = "12_strengths_faculty_and_visits_nov2026.md"
    rows = quick_facts._lines(source, "Campus visits are arranged", "does not list visiting hours")
    info = _passage_block("Planning a campus visit", source, "\n".join(
        [*rows, contact["address"], contact["phone"], contact["visit_page"]]))
    note = ("Admissions arranges visits. Answer the travel question using the visit contacts below. "
            "Do not quote visiting hours, book or confirm a date, or ask for personal details. "
            "The visitor can call or message admissions directly using the buttons.")
    if guide:
        return replace(guide, passage=guide.passage + "\n\n" + info, direction=guide.direction + " " + note,
                       card={**guide.card, "campus_visit": contact}, focused=False)
    return Guide("campus_visit", info, note, {"type": "campus_visit_contact", **contact}, False,
                 ("How to reach the campus", "Virtual tour", "Ask admissions to call me"))


def study_evidence(message: str, active_program: str | None, previous: str) -> str:
    """Give short skills and research follow-ups the relevant source, even across a topic change."""
    text = message.casefold().strip(" ?.!")
    brochure = placement_brochure.evidence(message, active_program, previous)
    if re.fullmatch(r"(?:(?:what about|tell me about) )?(?:technical|corporate|soft|coding) skills?", text):
        extracts = [brochure] if brochure else []
        training = quick_facts._lines(_CAREER, "skill development trainings", "coding assessments")
        if training:
            extracts.append(_passage_block("Placement training", _CAREER, "\n".join(training)))
        if active_program in {"mca", "mba", "mtech"}:
            curriculum = "06_curricula_and_course_structures.md"
            courses = quick_facts._lines(curriculum, f"**{fees.short_name(active_program)} R23**")
            if courses:
                extracts.append(_passage_block("Programme curriculum", curriculum, "\n".join(courses)))
        return "\n".join(extracts)
    if brochure:
        return brochure
    research = "03_phd_and_research_regulations.md"
    if re.search(r"\b(?:assistantships?|fellowships?)\b", text) or (
            re.search(r"\beligib\w*\b.*\b(?:this|that|it)\b", text)
            and re.search(r"\b(?:assistantships?|fellowships?)\b", previous, re.I)):
        lines = quick_facts._lines(research, "competitive monthly", "per month", "**Tenure**", "hours per week",
                                  "student teaching feedback", "monthly progress report")
        if lines:
            return _passage_block("Competitive full-time Ph.D. assistantships", research, "\n".join(lines))
    if re.search(r"\b(?:ph\.?\s*d|doctoral|doctorate)\b", text) and re.search(
            r"eligib|master|degree|qualif|marks|%", text):
        lines = quick_facts._lines(research, "Pathway**", "**Relaxation**")
        if lines:
            return _passage_block("Ph.D. entry requirements", research, "\n".join(lines))
    return ""


def average_evidence(message: str, active_topic: str | None) -> str:
    """Retain both published figures for an overall question, with their different scopes."""
    text = message.casefold()
    if not re.search(r"\b(?:average|avg|typical)\b", text):
        return ""
    if (not re.search(r"\b(?:package|packages|salary|ctc|pay|placements?)\b", text)
            and active_topic != "placements"):
        return ""
    if not set(re.findall(r"\w+", text)) <= set(
        "how much what whats s is the at in and about a for of sr university sru tell me please overall "
        "average avg typical package packages salary ctc pay placement placements then entha kitna hai".split()
    ):
        return ""
    statement = placements.average_statement()
    return _passage_block("Placement averages by source", placements.AVERAGE_SOURCE, statement) if statement else ""
