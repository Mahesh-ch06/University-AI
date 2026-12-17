"""Source selection for Gemini and the companion UI. No generated answers are stored."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import quick_facts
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
    r"\b(?:recrui\w*|recuit\w*|compan(?:y|ies|ys|ieslo)|employers?|hiring|hire[sd]?|select(?:ion|ions|ed)|"
    r"top packages?|best packages?|biggest packages|packages|paymasters?|kampani\w*)\b"
    r"|कंपन|कम्पन|भर्ती|चयन|पैकेज|కంపెన|సెలక్ష|ప్యాకేజ")
_VOLUME = re.compile(r"\b(?:selections?|selected|most|volume|bulk|mass|maximum (?:hires|students)|more students)\b|चयन|भर्ती|సెలక్ష")
_PAY = re.compile(r"\b(?:packages?|ctc|paying|pay|salary|salaries)\b|पैकेज|ప్యాకేజ")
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
            (("packages", "Top packages"), ("selections", "By selections"))]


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
    if re.search(r"mess|food|dining|meals?|breakfast|dinner", text):
        rows.extend(quick_facts._lines(_HOSTEL, "| **Breakfast", "| **Lunch", "| **Snacks", "| **Dinner"))
    facts = _passage_block("Hostel rooms, amenities and dining", _HOSTEL, "\n".join(rows))
    return Guide("hostel", facts,
                 "Describe the specific part of hostel life they asked about. For a broad question, explain what "
                 "students get in their room, then two practical details in short bullets. For a follow-up, "
                 "answer just that point. Never infer a particular block, bathroom type, quality or vacancy. "
                 "The room and amenities guide is below the reply. No fee intake for a facilities question.",
                 {"type": "campus_guide", "topic": "hostel", "title": "Hostel facilities",
                  "groups": groups, "initial": index}, focused,
                 ("Hostel room options", "Mess timings", "Hostel in-time rules"))


def _recruiters(text: str, focused: bool) -> Guide:
    data = directory()
    volume, pay = bool(_VOLUME.search(text)), bool(_PAY.search(text))
    groups = recruiter_groups()
    index = 1 if volume and not pay else 0
    requested = [groups[index]] if volume != pay else groups
    facts = [data["scope"], *(g["label"] + " in order: " + ", ".join(g["items"]) for g in requested)]
    if not (volume or pay):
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
    focused = not (_OTHER.search(text) or (housing and (placement or hiring)) or
                   re.search(r"\b(?:compare|versus|vs|and also|as well as)\b", text))
    if housing and (infra or re.fullmatch(r"(?:(?:about|tell me about|how (?:is|are)) )?(?:the )?hostels?[?.! ]*", text)):
        return _housing(text, focused and not mixed_fees)
    if housing:
        return None
    if hiring or (placement and not _OTHER.search(text)):
        if re.search(r"\b(?:gpa|cgpa|backlogs?|requirements?|process|cutoff|eligib\w*|criteria|drive rules|attendance|training)\b", text):
            return None
        if not placement and not re.search(r"recrui|compan|कंपन|कम्पन|కంపెన|top packages|packages|hires?|hiring|ప్యాకేజ|पैकेज", text):
            if prev != "placements" and not re.search(r"\b(?:by|per|most|top) selections?\b", text):
                return None
        # A year, branch outcome or historical offer count needs its own sources.
        if re.search(r"\b(?:20\d\d|offer counts?|how many offers|average|median|record|guarantee\w*|highest package)\b", text) and not re.search(r"companies|recruiters|selections", text):
            return None
        return _recruiters(text, focused and not mixed_fees)
    return None
