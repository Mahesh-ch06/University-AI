"""Admission eligibility: the ONE place where SRU Buddy decides whether marks meet a programme's minimum.

Every flow (fee intake, scholarship counselling, the admission journey, the AI's check_eligibility and
calculate_fee tools, the old chat endpoint) calls this module, so the answer can never differ between
flows. No threshold is written anywhere else.

Source of truth: ``fee_policy_2027_28.json`` (built from the official 2027-28 fee card). Each programme has
ONE ``min_percent``: 55% in Intermediate for B.Tech CSE and ECE (and their specialisations), 50% for every other
UG programme, and 50% in the qualifying degree for PG (``min_percent_confirmed: false``: subject to confirmation).

  * below the minimum           -> ``below_minimum``  (flagged; no fee is presented as payable, the Admissions
                                   Office verifies);
  * at / above the minimum      -> ``meets_minimum``  (meets the fee-card minimum; this is NOT a guarantee of
                                   admission, which depends on documents and seats).

Admission eligibility is separate from scholarship eligibility (scholarship slabs live in fees.py).
Minimums are inclusive: 50% meets a 50% minimum, 49.99% does not. Percentages are compared unrounded.
"""
from __future__ import annotations

import re

from . import config, fees

BELOW = "below_minimum"
MEETS = "meets_minimum"
CONFIRM = "needs_confirmation"
NEED_MARKS = "need_marks"
UNKNOWN_PROGRAM = "unknown_program"

ADMISSIONS_CONTACT = f"the Admissions Office ({config.ADMISSIONS_PHONE})"

# Streams a student may name, and the words that identify them.
_STREAM_WORDS = {
    "MPC": r"\b(?:mpc|pcm|m\.?p\.?c|maths?,?\s*physics,?\s*(?:and\s+)?chemistry|physics,?\s*chemistry,?\s*(?:and\s+)?maths?(?:ematics)?)\b",
    "BiPC": r"\b(?:bipc|bi\.?p\.?c|pcb|biology|physics,?\s*chemistry,?\s*(?:and\s+)?biology)\b",
    "MEC": r"\b(?:mec|cec|hec|commerce|arts|humanities|civics|economics)\b",
}
_STREAM_LABEL = {"MPC": "Maths, Physics and Chemistry (MPC)", "BiPC": "Biology, Physics and Chemistry (BiPC)",
                 "MEC": "a non-science stream (MEC / CEC / HEC)"}


def percent_from_marks(raw, max_marks) -> float | None:
    """Exact percentage. 230 out of 1000 -> 23.0. Returns None for an impossible pair."""
    try:
        raw_f, max_f = float(raw), float(max_marks)
    except (TypeError, ValueError):
        return None
    if max_f <= 0 or raw_f < 0 or raw_f > max_f:
        return None
    return raw_f / max_f * 100.0


def show_percent(value: float) -> str:
    """23.0 -> '23%', 91.4893 -> '91.49%'. Display only; comparisons use the exact value."""
    v = round(float(value), 2)
    return f"{int(v)}%" if v == int(v) else f"{v:g}%"


def parse_stream(message: str) -> str | None:
    low = (message or "").lower()
    for code, pattern in _STREAM_WORDS.items():
        if re.search(pattern, low):
            return code
    return None


def stream_requirement(program_key: str) -> dict:
    """Subjects the fee card lists for the programme: {'any_of': [...], 'label': str} or {} if none / unstated."""
    prog = fees.load_data()["programs"].get(program_key) or {}
    note = (prog.get("eligibility_note") or "")
    low = note.lower()
    if prog.get("level") == "pg":
        return {}
    if "confirmed by the admissions office" in low:
        return {"unstated": True, "label": note}
    has_mpc = bool(re.search(r"\b(?:mpc|pcm)\b|maths, physics, chemistry", low))
    has_bipc = bool(re.search(r"\b(?:pcb|bipc)\b", low))
    if has_mpc and has_bipc:
        return {"any_of": ["MPC", "BiPC"], "label": "10+2 / Intermediate with PCM (MPC) or PCB (BiPC)"}
    if has_mpc:
        return {"any_of": ["MPC"], "label": "10+2 / Intermediate with Maths, Physics and Chemistry (MPC)"}
    if has_bipc:
        return {"any_of": ["BiPC"], "label": note}
    return {}


def thresholds(program_key: str) -> dict:
    """The programme's minimum marks from the fee policy (one source, so floor == ceiling)."""
    prog = fees.load_data()["programs"][program_key]
    pct = float(prog["min_percent"])
    sources = [{"source": f"the {config.ADMISSION_YEAR} fee card", "percent": pct}]
    return {"floor": pct, "ceiling": pct, "sources": sources, "conflict": False, "entrance_note": None,
            "confirmed": prog.get("min_percent_confirmed", True)}


def lowest_minimum_any_program(level: str = "ug") -> float:
    """The lowest minimum of any programme at this level (used before the programme is known)."""
    progs = fees.load_data()["programs"].values()
    return min(float(p["min_percent"]) for p in progs if p.get("level", "ug") == level)


def assess(program_key: str | None, percent=None, stream: str | None = None) -> dict:
    """Decide admission eligibility on marks (and stream where the programme names one)."""
    if not program_key or program_key not in fees.load_data()["programs"]:
        return {"status": UNKNOWN_PROGRAM}
    prog = fees.load_data()["programs"][program_key]
    name = fees.clean_program_name(program_key)
    level = prog.get("level", "ug")
    if percent is None:
        return {"status": NEED_MARKS, "program_key": program_key, "program": name, "level": level}
    pct = float(percent)
    t = thresholds(program_key)
    req = stream_requirement(program_key)
    if pct < t["floor"]:
        status = BELOW
    elif pct >= t["ceiling"]:
        status = MEETS
    else:
        status = CONFIRM
    stream_ok = None
    if req.get("any_of") and stream:
        stream_ok = stream in req["any_of"]
    return {
        "status": status, "program_key": program_key, "program": name, "level": level, "percent": pct,
        "percent_text": show_percent(pct), "floor": t["floor"], "ceiling": t["ceiling"], "sources": t["sources"],
        "conflict": t["conflict"], "entrance_note": t["entrance_note"] if level == "ug" else None,
        "minimum_confirmed": t["confirmed"],
        "stream_requirement": req, "stream": stream, "stream_ok": stream_ok,
        # Asked only when the marks do not already rule the student out.
        "needs_stream": bool(req.get("any_of")) and stream is None and status != BELOW,
        "eligible": (False if status == BELOW or stream_ok is False else
                     True if status == MEETS and not req.get("unstated") and (stream_ok or not req.get("any_of")) else None),
    }


def alternatives(percent=None, stream=None, *, level="ug", exclude=None, interest="", qualification="",
                 year=None) -> list[dict]:
    """Rank catalogue entries. A marks match is distinct from verified subjects or a final offer."""
    from . import programme_catalogue as catalogue

    data = fees.load_data()
    if (year or config.ADMISSION_YEAR) != data["academic_year"]:
        return []
    if percent is not None and not 0 <= float(percent) <= 100:
        return []
    diploma = bool(re.search(r"\b(?:diploma|polytechnic|ecet|lateral)\b", qualification, re.I))
    if level == "pg" and (diploma or re.search(r"\b(?:intermediate|inter|12th|10\+2)\b", qualification, re.I)):
        return []
    if level == "ug" and re.search(r"\b(?:degree|bachelor|graduation)\b", qualification, re.I):
        return []
    # Use the catalogue's own interests and aliases, including fields outside the fee card.
    related = catalogue.not_on_card(interest) if interest else None
    preferred = {catalogue.real_key(k) for k in related.alternatives} if related else set()
    def terms(text):
        return set(re.findall(r"[a-z]{3,}", text.lower())) - {"and", "the", "with", "for", "tech", "inter", "she", "her", "study", "what", "can", "got", "intermediate", "sru", "join", "son", "daughter"}
    wants = terms(interest)
    if exclude and not stream:
        wants |= terms(fees.clean_program_name(exclude))
    rows = []
    for key, entry in data["programs"].items():
        if key == exclude or entry.get("level", "ug") != level:
            continue
        note = entry.get("eligibility_note", "")
        req = stream_requirement(key)
        rule = thresholds(key)
        if diploma:
            # Diploma marks are never Intermediate marks. Branch mapping for ECET is unpublished.
            if "diploma" not in note.lower() or not re.search(r"agri|seed", qualification, re.I):
                continue
        elif percent is not None and assess(key, percent, stream)["status"] != MEETS:
            continue
        groups = req.get("any_of", [])
        if stream == "MEC" and req.get("unstated") and key.startswith("btech_"):
            continue  # no evidence a non-science stream satisfies engineering prerequisites
        if not diploma and groups and stream and stream not in groups:
            continue
        if level == "pg" and "corresponding discipline" in note and not any(
                d in note.lower() for d in re.findall(r"b\.?sc|b\.?tech|b\.?e\b|m\.?sc|mca", qualification.lower())):
            continue
        name = fees.short_name(key)
        if stream == "BiPC" and "for applied chemistry" in note.lower():
            name = catalogue.display_name(key + ":chemistry")
        fit = "check" if diploma or req.get("unstated") or not rule["confirmed"] else (
            "matched" if groups and stream else "unknown" if groups else "marks")
        words = terms(" ".join([entry["name"], *entry.get("aliases", [])]))
        relevance = 4 * (key in preferred) + len(wants & words)
        rows.append(dict(key=key, name=name, minimum=None if diploma else rule["floor"], fit=fit,
                         requirement=note, relevance=relevance, year=data["academic_year"]))
    order = {"matched": 0, "marks": 1, "unknown": 2, "check": 3}
    return sorted(rows, key=lambda row: (-row["relevance"], order[row["fit"]]))


def options_text(percent=None, stream=None, *, level="ug", exclude=None, interest="", qualification="", year=None):
    rows = alternatives(percent, stream, level=level, exclude=exclude, interest=interest,
                        qualification=qualification, year=year)
    if not rows:
        if year and year != fees.load_data()["academic_year"]:
            return f"I only have the {config.ADMISSION_YEAR} criteria for this comparison."
        if level == "pg":
            return "The qualifying degree and programme-specific prerequisites need confirmation for postgraduate study."
        lowest = lowest_minimum_any_program(level)
        if percent is not None and float(percent) < lowest and not qualification:
            return f"The lowest listed Intermediate minimum is **{show_percent(lowest)}** for {config.ADMISSION_YEAR}."
        return ""
    items = []
    for row in rows[:3]:
        detail = show_percent(row["minimum"]) if row["minimum"] is not None else ""
        if row["fit"] == "check":
            detail += (" · " if detail else "") + row["requirement"]
        elif row["fit"] == "unknown":
            detail += " · " + " or ".join(stream_requirement(row["key"])["any_of"])
        elif row["fit"] == "matched":
            detail += f" · {stream} accepted"
        items.append(f"- **{row['name']}** ({detail})")
    intro = f"Options to explore for {rows[0]['year']}"
    if percent is not None and level == "ug" and rows[0]["minimum"] is not None:
        intro = f"At **{show_percent(percent)}**, you meet the marks requirement for these {rows[0]['year']} options"
    end = ("The degree requirements and provisional PG minimum still need confirmation." if level == "pg" else
           "Which subjects did you study in Intermediate?" if not stream and not qualification else
           "Admission depends on the required subjects, document checks and available seats.")
    if not exclude and level == "ug" and percent is not None and not qualification:
        higher = [(name, thresholds(key)["floor"]) for name, key in _OVERVIEW_ROWS
                  if not fees.is_pg_program(key) and thresholds(key)["floor"] > float(percent)]
        if higher:
            name, minimum = min(higher, key=lambda item: item[1])
            end = f"The minimum for {name} is **{show_percent(minimum)}**. " + end
    return intro + ":\n" + "\n".join(items) + "\n\n" + end


def guidance(message: str, profile: dict, program=None, level=None) -> str:
    """Evidence for personal subject/marks questions, including an unknown target programme."""
    level = fees.program_level(program) if program else level or "ug"
    stream = parse_stream(message) or profile.get("stream")
    pct = fees.pg_degree_percent(profile) if level == "pg" else profile.get("percent")
    if re.search(r"\b(?:polytechnic|ecet|lateral|diploma)\b", message, re.I):
        from . import fact_service
        lateral = fact_service.get_fact("fact.admissions.lateral_entry")
        # The fee concession is unrelated to the entrance requirement.
        route = lateral.statement.split(" Lateral entry students pay")[0] if lateral else ""
        return (route + "\n" + options_text(qualification=message, level=level)).strip()
    if level == "ug" and profile.get("is_projected") and pct is not None:
        rule = rule_text(program, invite_check=False) if program else "Which programme are you considering?"
        return f"{rule}\n\nYour interim marks don’t decide eligibility. We’ll need your final Class 12 result."
    if not program:
        if pct is None and not stream:
            return ""
        return options_text(pct, stream, level=level, interest=message,
                            qualification=profile.get("qualifying_degree") or "")
    verdict = assess(program, pct, stream)
    if verdict.get("eligible") is False:
        return explain(verdict, interest=message)
    req = stream_requirement(program)
    if pct is None and stream and req.get("any_of") and stream not in req["any_of"]:
        return (f"**{fees.short_name(program)}** requires {req['label']}. With {stream}, you don't meet "
                "its subject requirement.\n\n" + options_text(stream=stream, exclude=program, interest=message))
    return ""


def explain(result: dict, score_text: str | None = None, *, interest="") -> str:
    """The wording every flow uses for an eligibility result. Never claims more than the data supports."""
    status = result.get("status")
    if status in (UNKNOWN_PROGRAM, NEED_MARKS):
        return ""
    name = result["program"]
    pct = result["percent_text"]
    qualifying = "your qualifying degree" if result.get("level") == "pg" else "10+2 / Intermediate"
    given = f"Based on the {score_text} you provided, your percentage is **{pct}**." if score_text else \
        f"Your percentage is **{pct}**."
    floor = show_percent(result["floor"])
    if status == BELOW or result.get("stream_ok") is False:
        if status == BELOW:
            reason = (f"{given} That's below the official **{floor} minimum** for **{name}** on the fee card, so you do not "
                      f"currently meet the general eligibility criteria for this programme.")
            if not result.get("minimum_confirmed"):
                reason += " This PG minimum is provisional and needs confirmation from Admissions."
        else:
            req = result["stream_requirement"]["label"]
            reason = f"**{name}** requires {req}. With {result['stream']}, you don't meet its subject requirement."
        options = options_text(result["percent"], result.get("stream"), level=result["level"],
                               exclude=result["program_key"], interest=interest)
        return (reason + "\n\n" + options).strip()
    lines = []
    req = result.get("stream_requirement") or {}
    if status == CONFIRM:
        listed = "; ".join(f"{s['source']}: {show_percent(s['percent'])}" for s in result["sources"])
        lines.append(f"{given} The minimum marks for **{name}** need confirmation from SR University ({listed}). "
                     f"Your score meets the lowest of these but not the highest, so I can't confirm your "
                     f"eligibility. Please confirm it with {ADMISSIONS_CONTACT}.")
    else:
        subjects = (f", and you studied the required subjects ({', '.join(req['any_of'])})"
                    if req.get("any_of") and result.get("stream_ok") else "")
        lines.append(f"{given} This meets the minimum marks (**{show_percent(result['ceiling'])}** in {qualifying}) "
                     f"listed for **{name}** in the {config.ADMISSION_YEAR} fee card{subjects}.")
        if result.get("minimum_confirmed") is False:
            lines.append("The postgraduate minimum is subject to confirmation by the Admissions Office.")
    if req.get("any_of") and not result.get("stream_ok"):
        lines.append(f"{name} also requires {req['label']}.")
    elif req.get("unstated"):
        lines.append("The required 10+2 subjects for this programme are confirmed by the Admissions Office.")
    closing = "Final admission depends on document verification and seat availability."
    if result.get("entrance_note") and status != BELOW:
        closing = (f"Note: the university's programme page also mentions: {result['entrance_note']}. The "
                   f"Admissions Office confirms whether this is needed for "
                   f"{config.ADMISSION_YEAR}. {closing}")
    lines.append(closing)
    return "\n\n".join(lines)


def stream_question(result: dict) -> str:
    req = result["stream_requirement"]
    return (f"One more thing: {result['program']} requires {req['label']}. Which subjects (group) did you "
            f"study in 10+2 / Intermediate?")


def stream_chips(result: dict) -> list[str]:
    return ["MPC (Maths, Physics, Chemistry)", "BiPC (Biology, Physics, Chemistry)", "MEC / CEC / Other"]


_OVERVIEW_ROWS = [
    ("B.Tech CSE / ECE (all specialisations)", "btech_cse"),
    ("Other B.Tech branches", "btech_mech"),
    ("B.Sc (Hons.) Agriculture", "bsc_agri"),
    ("BBA", "bba"),
    ("B.Com", "bcom"),
    ("BCA", "bca"),
    ("B.Des", "bdes"),
    ("MBA", "mba"),
    ("MCA", "mca"),
    ("M.Tech", "mtech"),
]


def _minimum_cell(program_key: str) -> str:
    t = thresholds(program_key)
    return show_percent(t["floor"]) + ("" if t["confirmed"] else " (subject to confirmation)")


def rule_text(program_key: str, *, invite_check: bool = True) -> str:
    """The eligibility rule for one programme, from the data file (v4.13.0): qualification, minimum marks (every
    documented minimum when the sources differ), the entrance note, and the closing caveat."""
    prog = fees.load_data()["programs"][program_key]
    t = thresholds(program_key)
    name = fees.clean_program_name(program_key)
    lines = [f"**Eligibility for {name} ({config.ADMISSION_YEAR})**", ""]
    lines.append(f"- Qualification: {prog.get('eligibility_note') or 'as listed by the Admissions Office'}")
    if t["conflict"]:
        parts = ", ".join(f"{show_percent(s['percent'])} in {s['source'].replace('the ', '', 1)}" for s in t["sources"])
        lines.append(f"- Minimum marks: SR University needs to confirm the {config.ADMISSION_YEAR} "
                     f"threshold ({parts}). You can call Admissions on {config.ADMISSIONS_PHONE}.")
    else:
        lines.append(f"- Minimum marks: {_minimum_cell(program_key)}")
    if t.get("entrance_note"):
        lines.append(f"- Entrance: {t['entrance_note']}")
    lines += ["", "Final admission depends on document verification and seat availability."]
    if invite_check:
        lines += ["", "Shall I check yours with your marks?"]
    return "\n".join(lines)


def overview_text() -> str:
    """Eligibility for the main programmes, built from the data file (never hand-written thresholds)."""
    data = fees.load_data()["programs"]
    lines = [f"### Admission eligibility at SR University ({config.ADMISSION_YEAR})", "",
             "Minimum marks from the 2027-28 fee card. Meeting the minimum is not a guarantee of admission.", "",
             "| Programme | Qualification | Minimum marks |", "|---|---|---|"]
    for label, key in _OVERVIEW_ROWS:
        if key in data:
            lines.append(f"| {label} | {data[key]['eligibility_note']} | {_minimum_cell(key)} |")
    lines += ["", "Final admission depends on document verification and seat availability."]
    return "\n".join(lines)
