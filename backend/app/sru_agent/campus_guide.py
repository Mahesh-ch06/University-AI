"""Source selection for Gemini and the companion UI. No generated answers are stored."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from . import campus_facts, fees, placement_brochure, placements, quick_facts
from .handbook_context import _passage_block
from .lingo.normalize import understood

_HOSTEL = "04_hostels_rules_and_discipline_code.md"
RESIDENCE_SOURCE = ({"document_id": _HOSTEL, "title": "Hostel services, meals and rules"},)
_CAREER = "05_career_and_placement_policy.md"
_CATALOG = Path(__file__).resolve().parents[1] / "data" / "recruiters.json"
_HOUSING = re.compile(r"\b(?:host[ae]ls?|hostle|hstel|dorms?|accommodation|residence halls?|hostelrooms?)\b")
_FACILITIES = re.compile(
    r"\b(?:infra(?:structure)?|facilit\w*|amenit\w*|rooms?|dorms?|furnish\w*|furniture|beds?|wardrobes?|cupboards?|"
    r"mattress\w*|water|laundry|wi[ -]?fi|internet|study (?:area|hall|room)s?|mess|dining|food|security|safe|safety|"
    r"security guards?|cctv|medical support|emergency care|desks?|chairs?|life|living|accommodation|vasathulu|vasatulu|suvidha\w*)\b"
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


# Match the handbook row, not just its tab. The widget expands the first item.
# Reorder a request-local copy so concurrent students never change each other's card.
_AMENITIES = (
    (r"\b(?:safe|safety|security|cctv|surveillance|guards?)\b|सुरक्षा|భద్రత", "Security & Surveillance"),
    (r"\b(?:medical|emergency|ambulance|nurse)\b", "Medical Support"),
    (r"\b(?:laundry|water|utilities|atm)\b|पानी|నీ[ళట]", "Utilities"),
    (r"\b(?:wi[ -]?fi|internet)\b|वाई.?फाई|వైఫై", "Wi-Fi"),
    (r"\b(?:study (?:area|hall|room)s?|reading rooms?|quiet zones?)\b", "Study Areas"),
    (r"\b(?:furnish\w*|furniture|beds?|wardrobes?|cupboards?|mattress\w*|desks?|chairs?)\b", "Furnished"),
    (r"\b(?:sports?|recreation\w*|fitness|gym)\b", "Recreational"),
    (r"\b(?:dining hall|capacity|seating)\b", "Mega Dining"),
    (r"\b(?:mess|food|meals?|dining|breakfast|lunch|snacks?|dinner)\b", "Healthy & Hygienic"),
    (r"\b(?:rooms?|sharing|ac|dorms?)\b", "Room options"),
)


def names_detail(message: str) -> bool:
    """Whether they ask about one listed detail (rooms, Wi-Fi, laundry), not about the hostel in general."""
    return any(re.search(pattern, message.casefold()) for pattern, _ in _AMENITIES)


def _room_focus(text: str) -> tuple[list[dict], int]:
    groups = hostel_groups()
    for pattern, title in _AMENITIES:
        if not re.search(pattern, text):
            continue
        for i, group in enumerate(groups):
            if any(title in row["title"] for row in group["items"]):
                items = sorted(group["items"], key=lambda row: title not in row["title"])
                return [*groups[:i], {**group, "items": items}, *groups[i + 1:]], i
    return groups, 0


def _curfew() -> list[str]:
    return quick_facts._lines(_HOSTEL, "**1st Year Students (All Programmes)", "**Senior Students")


def residence_hours(message: str, *, active: bool = False) -> str:
    """Resolve an exact return-time enquiry from the labelled handbook rows, never a permission request."""
    text = " ".join(re.findall(r"\w+", message.casefold()))
    words = set(text.split())
    # The guide's existing "Hostel in-time rules" button requests a timetable.
    # A general enquiry about rules may also need roll call, fines or leave policy.
    if "rules" in words and not (active and text == "hostel in time rules"):
        return ""
    if not (active or words & {"hostel", "hostels", "dorm", "dorms"}):
        return ""
    if not re.search(r"\b(?:in time|intime|curfew|return by|return time|be back)\b", text):
        return ""
    if not words <= set("what s are is the a an do does i we have to must should by when for in on at about and "
                        "tell me please hours timings timing rules hostel hostels dorm dorms time intime curfew "
                        "return be back first 1st year years fresher freshers seniors senior students student "
                        "weekdays weekday weekend weekends".split()):
        return ""
    first = bool(words & {"first", "1st", "fresher", "freshers"})
    senior = bool(words & {"senior", "seniors"})
    weekday, weekend = bool(words & {"weekday", "weekdays"}), bool(words & {"weekend", "weekends"})
    rows = _curfew()

    def time_for(label):
        matches = [m[1] for line in rows if line.startswith(label)
                   and (m := re.search(r"by \*\*(\d{1,2}:\d\d PM)\*\*", line))]
        return matches[0] if len(matches) == 1 else None

    result = []
    if first or not senior:
        deadline = time_for("**1st Year Students (All Programmes)")
        if not deadline:
            return ""
        note = " for biometric roll call" if any(line.startswith("**1st Year") and "mandatory biometric roll call" in line
                                                   for line in rows) else ""
        result.append(f"First-year students must be back in the hostel by **{deadline}**{note}.")
    if senior or not first:
        times = []
        for label, include in (("Weekdays", weekday or not weekend), ("Weekends", weekend or not weekday)):
            if include:
                deadline = time_for("**Senior Students — " + label)
                if not deadline:
                    return ""
                times.append(f"**{deadline}** on {label.lower()}")
        result.append("For seniors, in-time is " + " and ".join(times) + ".")
    return "\n\n".join(result)


def hostel_detail(message: str, active: bool, history: list | None = None) -> str:
    """Narrow handbook lookups. Menus, prices, dates and exceptions need their own evidence."""
    text = " ".join(re.findall(r"\w+", message.casefold()))
    words = set(text.split())
    # A bare cohort is meaningful only immediately after an explicit hostel in-time question.
    if history and re.fullmatch(r"(?:(?:what about|for|and) )?(?:seniors?|freshers?|(?:first|1st) years?(?: students)?)"
                                r"(?: on week(?:ends?|days?))?", text):
        previous = next((m.get("text", "") for m in reversed(history) if m.get("role") == "user"), "")
        if residence_hours(previous):
            return residence_hours("hostel in time " + text)
    if not (active or words & {"mess", "hostel", "hostels"}):
        return ""
    if active and (answer := residence_hours(message, active=True)):
        return answer
    if "water" in words or "laundry" in words:
        utility = " ".join(quick_facts._lines(_HOSTEL, "**Utilities**:"))
        if {"hot", "water"} <= words <= set("what is are the hostel hot water supply timings timing time available "
                                            "when do we get in morning evening and at about".split()):
            if match := re.search(r"Hot water supply twice daily \(([^)]+)\)", utility):
                return f"Hot water is available twice a day, **{match[1].replace(' & ', '** and **')}**."
        if ("in-house laundry service" in utility and "laundry" in words and
                words <= set("what about the laundry service is it free included and in hostel do you have how many "
                             "clothes items can i send per a week weekly limit quota there available "
                             "charge charges cost costs price prices fee fees much are does month for".split())):
            response = "SRU hostels have an **in-house laundry service**."
            if words & {"free", "included", "many", "limit", "week", "weekly", "quota"}:
                response += " SR University hasn’t confirmed the cost or how many items you can send each week."
            elif words & {"charge", "charges", "cost", "costs", "price", "prices", "fee", "fees", "much"}:
                response += " SR University hasn’t confirmed what it costs."
            return response
    meals = {"breakfast", "lunch", "snacks", "dinner"}
    if not (words & meals or "mess" in words and words & {"timings", "schedule", "times"}):
        return ""
    if not words <= meals | set("a the what about and when is are do does in at hostel hostels girls boys "
                                 "served start starts end ends mess meal meals evening time times timings timing "
                                 "schedule for me tell show please".split()):
        return ""
    wanted = words & meals or meals
    times = []
    for line in quick_facts._lines(_HOSTEL, "| **Breakfast", "| **Lunch", "| **Snacks", "| **Dinner"):
        cells = [col.strip(" *") for col in line.strip("|").split("|")]
        if len(cells) >= 2 and cells[0].lower() in wanted and re.fullmatch(
                r"\d{1,2}:\d\d (?:AM|PM|Noon) to \d{1,2}:\d\d (?:AM|PM)", cells[1]):
            times.append(f"{cells[0]} is served from **{cells[1]}**." if cells[0] != "Snacks"
                         else f"Snacks are served from **{cells[1]}**.")
    return "\n\n".join(times) if len(times) == len(wanted) else ""


def guide_summary(guide: Guide, message: str) -> str:
    """A verified alternative to a bare referral for a single public guide.
    Do not silently replace an unsupported detail with a general overview."""
    if not guide.focused or guide.card.get("campus_visit"):
        return ""
    if guide.topic == "placements":
        if view := guide.card.get("view"):
            return placements.introduction(message, view)
        if re.search(r"\b(?:who|which|recruiters?|selections?|packages?|compan\w*|hires?)\b|कंपन|కంపెన", message, re.I):
            group = guide.card["groups"][guide.card["initial"]]
            names = group["items"][:3]
            by = "selections" if guide.card["initial"] else "package"
            return f"SRU’s list by {by} starts with **{', '.join(names)}**." if names else ""
    if guide.topic != "hostel" or re.search(
            r"\b(?:free|paid|weekly|per week|limit|quota|rules?|which|when|where|how many|inside|bathrooms?|"
            r"allowed|speed|mbps|visitors?|guarantee\w*|available now|vacanc\w*|complaint|ragging|warden)\b", message, re.I):
        return ""
    active = guide.card["groups"][guide.card["initial"]]["items"][0]
    title, detail = active["title"], active["detail"]
    if title == "Room options":
        inside = "\n".join(f"- **{row['title']}:** {row['detail']}" for group in guide.card["groups"] for row in group["items"]
                           if re.match("Well-Furnished|High-Speed Wi-Fi", row["title"]))
        if inside and re.search(r"\b(?:details?|like|facilit\w*|amenit\w*|about)\b", message, re.I):
            return f"You can choose from **{detail}**.\n\n{inside}"
        return f"You can choose from **{detail}**. Would you like to compare rooms or check the mess timings?"
    if "Security" in title and re.search("medical|emergency|ambulance", message, re.I):
        medical = next((row for group in guide.card["groups"] for row in group["items"]
                        if "Medical Support" in row["title"]), None)
        if medical:
            return f"**{title}**\n\n{detail}\n\n**Medical support**\n\n{medical['detail']}"
    if title == "Utilities":
        parts = detail.split(", ")
        matched = [p for p in parts if any(w in p.casefold() and w in message.casefold()
                                          for w in ("hot water", "laundry", "purified", "atm"))]
        if matched:   # one or two of them were asked about: a sentence, not a label from the list
            named = [re.sub(r"^and\s+", "", p).rstrip(".") for p in matched]
            named = [("an " if n.startswith("in-house") else "a " if n.startswith("Hot water supply") else "")
                     + (n[0].lower() + n[1:] if n[1:2].islower() else n) for n in named]
            return "SRU hostels have " + " and ".join(f"**{n}**" for n in named) + "."
    return f"**{title}**\n\n{detail}"


def _housing(text: str, focused: bool) -> Guide | None:
    groups, index = _room_focus(text)
    if not groups:
        return None
    rows = [f"{r['title']}: {r['detail']}" for group in groups for r in group["items"]]
    room = next((r for r in rows if r.startswith("Room options:")), None)
    if room:
        rows.remove(room)
    food = re.search(r"mess|food|dining|meals?|breakfast|dinner|midnight|late[- ]?night|night|cravings?|hungry|"
                     r"canteen|biryani|non[- ]?veg|order|deliver", text)
    if food:
        rows.extend(quick_facts._lines(_HOSTEL, "| **Breakfast", "| **Lunch", "| **Snacks", "| **Dinner"))
    if re.search(r"safe|security|curfew|in.time|cctv|medical|emergency", text):
        rows.extend(_curfew())
    facts = _passage_block("Hostel rooms, amenities and dining", _HOSTEL, "\n".join(rows))
    canteen = " ".join(line for line in (campus_facts.canteen(), campus_facts.late_night()) if line)
    if food and canteen:   # SRU update, 22 Dec 2026: the canteen, and food delivered to hostel rooms until midnight
        facts += "\n" + _passage_block("SRU canteen and midnight food", campus_facts.FOOD,
                                        canteen.replace("**", ""))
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
                 "The room and amenities guide is below the reply. No fee intake for a facilities question. "
                 "Keep the answer to the facilities requested. Use ordinary local phrasing, not literal translations. "
                 "Laundry availability alone gives no price, inclusion, quota or allocation terms.",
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
                 ("Placement training", "Internships", "Explore by branch", "Placement videos"))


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
    # "में" also adds the English hint "inside". It is a preposition in
    # this recruiter question, not a second request about a building.
    if _HIRING.search(message) and not _HOUSING.search(text) and "कंपन" in message:
        text = text.removesuffix(" (placement inside)")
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
    if housing and (infra or re.fullmatch(r"(?:(?:what about|about|tell me about|how (?:is|are)) )?(?:the )?hostels?[?.! ]*", text) or re.fullmatch(
            r"(?:i want |show me )?hostel details[?.! ]*", text)):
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


def visit_arrangement(message: str) -> bool:
    """Only the standalone request. Dates, contact details and other questions have their own flows."""
    return bool(re.fullmatch(
        r"(?:(?:can|could|would) you |i (?:want|would like) to |how (?:do|can) (?:i|we) )?"
        r"(?:please )?(?:book|arrange|schedule|plan|request|reserve) (?:a |my |our |the )?"
        r"(?:(?:sru|sr university) )?campus visit(?: for (?:me|us|my family))?(?: please)?[.!? ]*",
        understood(message).strip(), re.I))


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
    """Keep the current engineering range separate from historical and branch results."""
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
    return _passage_block("Current engineering average", placements.PACKAGES, statement) if statement else ""
