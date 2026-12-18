"""Placement presentation shared by the campus guide, focused answers and chat buttons."""
from __future__ import annotations

import re

from . import fact_service, fees, quick_facts

PACKAGES = "fact.placements.packages_and_averages"
COUNTS = {"offers": "Total Job Offers", "internships": "Paid Internships", "recruiters": "Recruiters"}
# Only public overview requests get the full card. A named branch, cohort, threshold,
# employer or individual metric needs its own evidence and remains a text answer.
_BROAD_WORDS = set("""
    a about all an and are at can campus college could details do for full general give good here highlights
    how i in information is know like me of on overall overview placements placement please record records
    report results s show sr sru statistics stats tell the there to university want what whats with would
    you your opportunities performance scenario packages more data provide share available does
    have get has situation track summary brief briefly warangal pls hi hello buddy explain include
    info over
""".split())
_YEARLY = re.compile(r"\b(?:by year|each year|every year|yearly|year[ -]?(?:wise|by[ -]year)|last (?:3|three) years)\b")
_TOPIC = re.compile(r"\b(?:placements?|packages?|recruit\w*|ctc|lpa|job offers?|jobs|internships?|campus hiring)\b", re.I)
_DETAIL = re.compile(r"\b(?:average|avg|highest|median|salary|offers?|companies|count)\b", re.I)


def overview(message: str) -> str | None:
    words = set(re.findall(r"\w+", message.casefold()))
    if words & {"package", "packages", "placements", "placement"} and _YEARLY.search(message.casefold()):
        if words <= _BROAD_WORDS | set("package highest top by year years yearly wise yearwise each every last three 3".split()):
            return "years"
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


AVERAGE_SOURCE = "11_official_website_facts_nov2026.md"


def average_statement() -> str:
    lines = quick_facts._lines(AVERAGE_SOURCE, "website shows an average package")
    return lines[0].partition(". Quote")[0] + "." if lines else ""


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
        low, high = data.get("average_lpa_min"), data.get("average_lpa_max")
        if low and high:
            result["average"] = f"₹{low:g}–{high:g} LPA" if low != high else _lpa(low)
    return result


def _lpa(value: float) -> str:
    amount = f"{value:g}" if float(value).is_integer() else f"{value:.2f}"
    return f"₹{amount} LPA"


def programme(message: str, state: dict, profile: dict) -> str | None:
    key = fees.find_program(message) or state.get("active_program") or (state.get("dialogue") or {}).get("program")
    if not key:
        key = fees.find_program(profile.get("program_interest") or "")
        if state.get("active_level") and fees.program_level(key) != state["active_level"]:
            return None
    return fees.short_name(key) if key in fees.load_data()["programs"] else None


def followup(message: str, program: str | None) -> str:
    if program:
        if re.search(r"\b(?:internships?|training|preparation)\b", message, re.I):
            return f"Would you like to explore career paths for {program}?"
        return f"Would you like to explore internships or placement preparation for {program}?"
    if re.search(r"\b(?:internships?|guarantee\w*|assurance|cgpa)\b", message, re.I):
        return "Would you like to know how SRU prepares students for interviews?"
    if re.search(r"\b(?:highest|top) (?:package|ctc|offer)\b", message, re.I):
        return "Would you like to compare this with the average engineering package?"
    return "Would you like to explore placement opportunities for your preferred branch?"


def introduction(message: str, view: str) -> str:
    if view == "years":
        return "Here’s how SR University’s highest reported package changed each year."
    if re.search(r"\b(?:does|do|have|available|provide)\b", message, re.I):
        return ("SR University organises campus recruitment drives. "
                "Students can prepare with coding practice and mock interviews.")
    if re.search(r"\bgood\b", message, re.I):
        return ("The engineering average gives you a better sense of typical pay than the highest offer. "
                "Your own prospects depend on your branch, skills and interviews.")
    return ("SR University offers coding practice and mock interviews before campus drives. "
            "These results cover the university as a whole.")


_ASK_BRANCH = re.compile(r"\b(?:branch|course|program(?:me)?|stream|department|speciali[sz]ation)\b", re.I)


def finish(text: str, message: str, program: str | None, view: str | None = None) -> str:
    """Keep the closing question in history, in its own paragraph for MessageBubble."""
    body = text.strip()
    question = ""
    if body.endswith("?"):
        parts = re.split(r"(?<=[.!])\s+|\n\s*\n", body)
        if len(parts) > 1:
            question = parts[-1]
            body = body[:-len(question)].strip()
        elif not view:
            return followup(message, program) if program and _ASK_BRANCH.search(body) else body
    if view and (not body or len(body.split()) > 44 or len(re.findall(r"[.!](?:\s|$)", body)) > 2
                 or re.search(r"\d|\||\n|\?|^#|[•🚀📊🎯]", body)):
        # A generated recap would duplicate the figures the student can already see.
        body = introduction(message, view)
    # The model can return already-formatted Markdown. Leave bold spans intact.
    body = re.sub(r"\*\*[^*]+\*\*|₹?\d+(?:\.\d+)?(?:[–-]\d+(?:\.\d+)?)? LPA\b",
                  lambda m: m[0] if m[0].startswith("**") else f"**{m[0]}**", body)
    if view or not question or (program and _ASK_BRANCH.search(question)):
        question = followup(message, program)
    return f"{body}\n\n{question}"


def single_stat(message: str, active_topic: str | None, *, structured: bool) -> str | None:
    """Only match unqualified counts or a published year. Leave scoped requests to retrieval."""
    words = set(re.findall(r"\w+", message.casefold()))
    public_count = words & {"offers", "companies"} and words & {"sru", "university", "campus"}
    if not (is_placement(message, active_topic) or public_count):
        return None
    subjects = words - set("a about and are at been can campus did do does for give has have how i in is listed "
                           "many me of on please reported sr sru tell the there to university was were what whats s show "
                           "you your total number count recorded much".split())
    if "recruiter" in subjects:
        subjects = (subjects - {"recruiter"}) | {"recruiters"}
    metric = None
    if subjects in ({"job", "offers"}, {"placement", "offers"}, {"offers"}, {"job", "offers", "received"}):
        metric = "offers"
    elif subjects in ({"paid", "internships"}, {"internships"}) and words & {"many", "total", "count", "number"}:
        metric = "internships"
    elif subjects <= {"recruiters", "companies", "visited", "visit", "came", "come", "recruit", "placements"} and (
            subjects & {"recruiters", "companies"} and words & {"many", "total", "count", "number"}):
        metric = "recruiters"
    if metric:
        value = published_stats().get(COUNTS[metric])
        if value:
            return f"SR University reports **{value} {COUNTS[metric].lower()}**."
    years = {word for word in subjects if re.fullmatch(r"20\d\d", word)}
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
            return average_statement().replace("The website", "SR University’s website").replace(
                "; the university's", ". Its") or None
        if data.get("highest"):
            row = next((r for r in data["years"] if r["package"] == data["highest"]), None)
            if row:
                return (f"SR University’s highest recorded package was **{row['package']}** "
                        f"at {row['company']} in {row['year']}, including an internship.")
    return None
