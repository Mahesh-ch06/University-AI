"""Fee, scholarship and eligibility maths. Pure Python, no AI.

The agent is NOT allowed to state a fee from memory. It must call these
functions, which read fee_policy_2027_28.json (the official 2027-28 fee card of 12 Dec 2026), so every
number is traceable. calculate_fee / fee_schedule is the ONLY fee calculator.
The Fee & Scholarship Calculator reads the same file through
/api/v1/agent/fee-config and /api/v1/agent/calculate.
"""
import json
import math
import re
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).with_name("fee_policy_2027_28.json")
HOSTEL_LABELS = {
    "non_ac_4": "Non-AC, 4-sharing", "non_ac_3": "Non-AC, 3-sharing",
    "ac_4": "AC, 4-sharing", "ac_3": "AC, 3-sharing", "ac_2": "AC, 2-sharing",
}
# score kind -> label shown to students
EXAM_LABELS = {
    "state_board": "State Board (10+2 / Inter) %",
    "cbse": "CBSE / ICSE %",
    "jee_percentile": "JEE Main percentile",
    "eapcet_rank": "TG/AP EAPCET rank",
    "ib": "IB Diploma score",
}
# A degree word in the question limits which programs may match, so that
# "mtech data science" is M.Tech and not B.Tech CSE.
_DEGREE_PREFIXES = {
    "mtech": ("mtech",), "mba": ("mba",), "mca": ("mca",), "msc": ("msc",),
    "bba": ("bba",), "bca": ("bca",), "bsc": ("bsc",), "bcom": ("bcom",),
    "bdes": ("bdes",), "btech": ("btech",),
}
_DEGREE_SPELLINGS = (
    (r"\bb\s?tech\b", "btech"), (r"\bm\s?tech\b", "mtech"), (r"\bb\s?sc\b", "bsc"),
    (r"\bm\s?sc\b", "msc"), (r"\bb\s?com\b", "bcom"), (r"\bb\s?des\b", "bdes"),
)


@lru_cache(maxsize=1)
def load_data() -> dict:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


def inr(amount) -> str:
    """Format rupees the Indian way: 340000 -> '₹3,40,000'."""
    n = int(round(amount))
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if n < 0 else "") + "₹" + s


def _normalise(text: str) -> str:
    t = (text or "").lower().replace(".", "")
    t = re.sub(r"[^a-z0-9&+ ]", " ", t)
    for pattern, word in _DEGREE_SPELLINGS:
        t = re.sub(pattern, word, t)
    # "agreeculter", "agricilture", "agrisulture" (12 Dec 2026 chats: "Bsc agreeculter" was told "not offered")
    t = re.sub(r"\bagr[a-z]{0,4}[cs][a-z]{0,3}t[a-z]{0,2}r[a-z]{0,3}\b",
               lambda m: m.group(0) if m.group(0).startswith("agricultur") else "agriculture", t)
    t = re.sub(r"\baml\b", "aiml", t)
    t = re.sub(r"\bfashion designing\b", "fashion design", t)
    t = re.sub(r"\belectric vechicles\b", "electric vehicles", t)
    if t.strip() == "school of design":
        t = "bdes"
    return " " + re.sub(r"\s+", " ", t).strip() + " "


# Aliases that name a specialisation, not a branch: several B.Tech branches offer them (ECE has AIML too).
_SPECIALISATION_ONLY_ALIASES = frozenset({"ai & ml", "ai and ml", "aiml", "ai ml", "data science", "cyber security",
                                          "cybersecurity", "quantum ai", "vlsi"})

# docs/80 (P0-10, real chats): lower-case "eee" is also the Telugu word "ee" ("this") said long, so
# "niku telugu eee ragam vachu ..." locked the chat to B.Tech EEE. Such an alias names the programme when it is
# typed in capitals ("EEE"), when the message is short ("eee fees", "what about eee"), or when a programme word is
# in the message ("eee robotics", "eee lo seat", "compare ece and eee").
_CONTEXT_ONLY_ALIASES = frozenset({"eee"})
_PROGRAMME_CONTEXT = re.compile(
    r"\b(?:b\s*\.?\s*tech|btech|branch(?:es)?|course|courses|programm?e?s?|degree|engineering|electrical|electronics|"
    r"speciali[sz]ation|stream|diploma|background|fees?|seats?|cut\s*-?off|rank|admission|join|joining|apply|"
    r"eligib\w*|placements?|package|salary|jobs?|career|scope|future|syllabus|curriculum|subjects?|labs?|faculty|"
    r"robotics|power|automation|ev|electric\s+vehicles?|compare|comparison|vs|versus|better|best|"
    r"cse|ece|mech|mechanical|civil|it|aiml|studied|studying|completed|semester|year)\b", re.IGNORECASE)


def _alias_counts(alias: str, raw: str) -> bool:
    """False when a context-only alias ("eee") is more likely a word of the student's language than the programme."""
    if alias not in _CONTEXT_ONLY_ALIASES:
        return True
    if re.search(rf"\b{alias.upper()}\b", raw or ""):
        return True                                        # typed as the programme: "EEE"
    words = re.findall(r"[a-z0-9]+", (raw or "").lower())
    if len(words) <= 4:
        return True                                        # "eee", "eee fees", "what about eee"
    return bool(_PROGRAMME_CONTEXT.search(re.sub(rf"\b{alias}\b", " ", raw or "", flags=re.IGNORECASE)))


def find_program(text: str):
    """Match free text like 'cse', 'mech', 'B.Tech AI & ML' to a program key."""
    if not text:
        return None
    programs = load_data()["programs"]
    if text in programs:
        return text
    t = _normalise(text)
    if t.strip() in programs:
        return t.strip()
    # A research area alone must not resolve to an undergraduate fee card.
    if re.search(r"\b(?:ph\s*d|doctorate|doctoral)\b", t) and not any(f" {d} " in t for d in _DEGREE_PREFIXES):
        return None

    degree = next((d for d in _DEGREE_PREFIXES if f" {d} " in t), None)
    allowed = [k for k in programs if not degree or k.startswith(_DEGREE_PREFIXES[degree])]

    best = None          # (length, key, alias): the longest alias in the text
    branch_best = None   # the longest alias that names a branch, not only a specialisation
    for key in allowed:
        for alias in programs[key]["aliases"]:
            if f" {alias} " not in t or not _alias_counts(alias, text):
                continue
            if best is None or len(alias) > best[0]:
                best = (len(alias), key, alias)
            if alias not in _SPECIALISATION_ONLY_ALIASES and (branch_best is None or len(alias) > branch_best[0]):
                branch_best = (len(alias), key, alias)
    # Dec 2026 (real chats): "join in ece aiml" matched CSE because "aiml" is longer than "ece". A specialisation
    # word (AIML, VLSI, data science...) can belong to several branches, so the branch the student named wins.
    if best and branch_best and best[2] in _SPECIALISATION_ONLY_ALIASES:
        return branch_best[1]
    if best:
        return best[1]
    # "mca", "mtech", "bcom" on their own name exactly one program
    if degree and degree in programs:
        return degree
    return None


_SHORT_NAMES = {"btech_cse": "B.Tech CSE", "btech_ece": "B.Tech ECE", "btech_eee": "B.Tech EEE",
                "btech_mech": "B.Tech Mechanical", "btech_civil": "B.Tech Civil",
                "btech_ai_robotics": "B.Tech AI & Robotics", "bsc_agri": "B.Sc Agriculture", "bba": "BBA",
                "mba": "MBA", "bca": "BCA", "mca": "MCA", "bcom": "B.Com", "bdes": "B.Des", "mtech": "M.Tech",
                "msc": "M.Sc"}


def short_name(key: str) -> str:
    """'B.Tech CSE' for chips and short sentences (clean_program_name gives the full official name)."""
    return _SHORT_NAMES.get(key) or clean_program_name(key)


# Programmes whose fee-card name lists several specialisations under one fee (the specialisations are read
# from that name). The words a student may use for a specialisation, where they differ from its official name:
_MULTI_SPEC_GENERIC = {"mtech": "M.Tech", "msc": "M.Sc"}
_SPEC_WORDS = {
    "CSE": r"cse|computer\s+science",
    "Computer Science": r"cse|computer\s+science|\bcs\b",
    "Data Science": r"data\s*science|\bds\b",
    "AIML": r"aiml|aml|ai\s*(?:&|and|/)?\s*ml|artificial\s+intelligence|machine\s+learning",
    "Electronic Design Technology": r"electronic\s+design|\bedt\b",
    "Embedded Systems": r"embedded",
    "Advanced Manufacturing Systems": r"(?:advanced\s+)?manufacturing",
    "Thermal Engineering": r"thermal",
    "Construction Technology & Management": r"construction",
    "Power Electronics": r"power\s+electronics",
    "Genetics & Plant Breeding": r"genetics|plant\s+breeding",
    "Agriculture Extension Education": r"extension",
    "Agriculture Economics": r"agri\w*\s+economics",
}


_NOT_A_SPECIALISATION = re.compile(r"^(?:hons\.?|iep|icar[\w\s-]*)$", re.IGNORECASE)


def specialisations(key: str | None) -> list[str]:
    """The specialisations the fee card lists in a programme's name: "MBA (Finance, Operations, ...)", or grouped by
    branch as on the fee card of 12 Dec 2026: "M.Tech CSE (Data Science, AIML), ECE (VLSI, ...), EEE (Power
    Electronics)". A name with no comma-separated list ("B.Sc. (Hons.) Agriculture (ICAR-accredited)") has none."""
    name = (load_data().get("programs", {}).get(key or "", {}) or {}).get("name") or ""
    groups = re.findall(r"\(([^()]*)\)", name)
    if not any("," in g for g in groups):
        return []
    out: list[str] = []
    for group in groups:
        for item in (s.strip() for s in group.split(",")):
            if item and not _NOT_A_SPECIALISATION.match(item) and item not in out:
                out.append(item)
    return out


def named_specialisation(key: str | None, text: str | None) -> str | None:
    """The specialisation of `key` that `text` names, or None ("M.Tech" alone names none)."""
    low = (text or "").lower()
    if not low:
        return None
    for spec in specialisations(key):
        pat = _SPEC_WORDS.get(spec) or re.escape(spec.lower())
        if re.search(rf"(?<![a-z])(?:{pat})(?![a-z])", low):
            return spec
    return None


def unnamed_specialisations(key: str | None, text: str | None) -> list[str]:
    """The specialisations to offer when `text` names a one-fee, many-specialisation programme (M.Tech, M.Sc)
    without saying which one; [] otherwise."""
    if key not in _MULTI_SPEC_GENERIC or named_specialisation(key, text):
        return []
    return specialisations(key)


# Specialisation words a student uses for a B.Tech branch ("eee robotics", "mech ai"), mapped to the fee card's
# specialisation names.
_BTECH_SPEC_WORDS = {
    "Robotics and Automation": r"robotics?|automation",
    "AIML": r"aiml|aml\b|ai\s*(?:&|and|/)?\s*ml|machine\s+learning",
    "Data Science": r"data\s*science",
    "Cyber Security": r"cyber\s*security",
    "Quantum AI": r"quantum",
    "VLSI": r"vlsi",
    "Electric Vehicles": r"electric(?:al)?\s+vehicles?|\bev\b",
    "Renewable Energy": r"renewable",
    "Smart Manufacturing": r"smart\s+manufacturing",
}


def specialisation_not_offered(key: str | None, text: str | None) -> tuple[str, list[str]] | None:
    """(specialisation, programmes that list it) when `text` pairs B.Tech branch `key` with a specialisation that the
    fee card does not list for that branch ("EEE robotics"), else None. Dec 2026 (real chats): the model
    confirmed "B.Tech EEE with Robotics and Automation", which SRU does not list."""
    if not key or not str(key).startswith("btech_") or key == "btech_ai_robotics":
        return None
    low = (text or "").lower()
    offered = {s.lower() for s in specialisations(key)}
    if not offered:
        return None
    for spec, pat in _BTECH_SPEC_WORDS.items():
        if not re.search(rf"(?<![a-z])(?:{pat})", low) or spec.lower() in offered:
            continue
        if spec == "AIML" and re.search(r"ai\s*(?:&|and)\s*robotics", low):
            continue
        others = [short_name(k) for k in load_data()["programs"]
                  if k.startswith("btech_") and spec.lower() in {s.lower() for s in specialisations(k)}]
        if spec == "Robotics and Automation" and "btech_ai_robotics" in load_data()["programs"]:
            others.append(short_name("btech_ai_robotics"))
        return spec, others
    return None


def unqualified_aiml(text: str) -> bool:
    """A shared specialisation alone must not silently select the first matching B.Tech."""
    if not re.search(r"\b(?:ai\s*(?:&|and|/|-)?\s*ml|aml|machine learning)\b", text, re.I):
        return False
    remainder = re.sub(r"\b(?:artificial intelligence\s*(?:and|&)?\s*machine learning|ai\s*(?:&|and|/|-)?\s*ml|aml|machine learning)\b", " ", text, flags=re.I)
    return not find_program(remainder) and not re.search(r"\b(?:compare|vs|versus|difference|syllabus|meaning|full form|robotics)\b", text, re.I)


def chosen_spec(key: str | None, text: str, state: dict) -> str | None:
    """Use only the current applicant's choice for this exact programme."""
    selected = state.get("active_spec") or {}
    return named_specialisation(key, text) or (selected.get("name") if selected.get("program") == key else None)


def _is_generic_btech(text: str) -> bool:
    t = _normalise(text)
    return " btech " in t or " engineering " in t


def clean_program_name(key: str, specialization: str | bool | None = None, user_text: str | None = None) -> str:
    """Returns the exact, clean program name based on user selection without dumping all specializations."""
    low_text = (user_text or "").lower()
    spec = specialization.lower() if isinstance(specialization, str) else ""

    if key in ("btech_cse", "btech_cse_core", "cse"):
        # Check for specific specializations
        if any(k in spec for k in ("aiml", "ai & ml", "ai and ml", "ai/ml", "aml", "machine learning")) or re.search(r"\b(?:aiml|ai\s*&?\s*ml|ai\s*and\s*ml|ai/ml|aml|machine\s+learning)\b", low_text):
            return "B.Tech CSE (Artificial Intelligence & Machine Learning)"
        if any(k in spec for k in ("data science", "datascience", "ds")) or re.search(r"\b(?:data\s+science|datascience|ds)\b", low_text):
            return "B.Tech CSE (Data Science)"
        if any(k in spec for k in ("cyber security", "cybersecurity", "cyber", "infosec")) or re.search(r"\b(?:cyber\s*security|cybersecurity|cyber|infosec)\b", low_text):
            return "B.Tech CSE (Cyber Security)"
        if any(k in spec for k in ("quantum ai", "quantum")) or re.search(r"\b(?:quantum\s*ai|quantum)\b", low_text):
            return "B.Tech CSE (Quantum AI)"
        if any(k in spec for k in ("robotics & automation", "robotics and automation", "robotics")) or re.search(r"\b(?:robotics(?:\s*(?:&|and)\s*automation)?)\b", low_text):
            return "B.Tech CSE (Robotics & Automation)"
        return "B.Tech Computer Science & Engineering (CSE)"

    if key == "btech_ai_robotics":
        return "B.Tech in Artificial Intelligence & Robotics"

    if key == "btech_ece":
        selected = named_specialisation(key, spec or low_text)
        if selected == "AIML":
            return "B.Tech ECE (Artificial Intelligence & Machine Learning)"
        if selected:
            return f"B.Tech ECE ({selected})"
        return "B.Tech Electronics & Communication Engineering (ECE)"

    if key == "btech_eee":
        return "B.Tech Electrical & Electronics Engineering (EEE)"

    if key == "btech_mech":
        return "B.Tech Mechanical Engineering"

    if key == "btech_civil":
        return "B.Tech Civil Engineering"

    if key == "btech_biotech":
        return "B.Tech Biotechnology"

    if key == "btech_food_tech":
        return "B.Tech Food Technology"

    if key == "btech_iep":
        return "B.Tech International Engineering Program (IEP)"

    if key == "bsc_agri":
        return "B.Sc (Hons.) Agriculture"

    if key == "mba":
        return "Master of Business Administration (MBA)"

    if key == "bba":
        return "Bachelor of Business Administration (BBA)"

    if key == "bca":
        return "BCA (Bachelor of Computer Applications)"

    if key == "mca":
        return "MCA (Master of Computer Applications)"

    if key in _MULTI_SPEC_GENERIC:
        # One fee and one eligibility rule for every specialisation: "M.Tech" unless the student named one
        # (v4.19.1: "M.Tech" was shown as "M.Tech Computer Science & Engineering").
        spec_named = named_specialisation(key, " ".join(x for x in (spec, low_text) if x))
        return f"{_MULTI_SPEC_GENERIC[key]} ({spec_named})" if spec_named else _MULTI_SPEC_GENERIC[key]

    try:
        data = load_data()
        prog = data.get("programs", {}).get(key, {})
        raw_name = prog.get("name", key)
        if "(AIML," in raw_name or "(Core," in raw_name:
            return "B.Tech Computer Science & Engineering (CSE)"
        return raw_name
    except Exception:
        return key



_UG_MARKERS = (
    "board", "board_key", "academic_stage", "raw_marks", "max_marks",
    "stream", "eapcet_rank", "jee_percentile", "ib_score",
)


_STUDY_LEVEL_UG = re.compile(r"\b(?:ug|under\s*-?\s*grad\w*|bachelor(?:'?s)?)\b", re.IGNORECASE)
_STUDY_LEVEL_PG = re.compile(r"\b(?:pg|post\s*-?\s*grad\w*|master(?:'?s)?)\b", re.IGNORECASE)


def program_level(program: str | None) -> str | None:
    """Return 'ug' or 'pg' when the programme key or text resolves to a known programme, else None."""
    key = find_program(str(program)) if program else None
    if not key:
        return None
    return (load_data().get("programs", {}).get(key, {}) or {}).get("level", "ug")


def said_study_level(message: str | None) -> str | None:
    """Return 'ug' or 'pg' when the message names exactly one study level (e.g. 'PG courses', 'Undergraduate')."""
    text = message or ""
    ug, pg = bool(_STUDY_LEVEL_UG.search(text)), bool(_STUDY_LEVEL_PG.search(text))
    return "ug" if ug and not pg else "pg" if pg and not ug else None


def is_pg_program(program: str | None) -> bool:
    """Return True when the resolved programme is at PG level."""
    return program_level(program) == "pg"


def _parse_bounded_score(value, *, label: str, lo: float, hi: float | None = None, as_int: bool = False):
    """Validate an academic score input; returns (clean_value, error_message_or_None)."""
    if value is None or value == "":
        return None, None
    if isinstance(value, bool):
        return None, f"{label} must be a valid number."
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None, f"{label} must be a valid number."
    if not math.isfinite(num):
        return None, f"{label} must be a finite number."
    if num < lo or (hi is not None and num > hi):
        bound = f"between {lo:g} and {hi:g}" if hi is not None else f"at least {lo:g}"
        return None, f"{label} must be {bound}."
    return (int(num) if as_int else num), None


def _validate_scores(percent=None, eapcet_rank=None, jee_percentile=None, ib_score=None, jee_rank=None):
    """Validate and normalize academic score inputs; returns (cleaned_dict, error_message_or_None)."""
    specs = (
        ("percent", percent, "Percentage", 0.0, 100.0, False),
        ("eapcet_rank", eapcet_rank, "EAPCET rank", 1.0, None, True),
        ("jee_percentile", jee_percentile, "JEE Main percentile", 0.0, 100.0, False),
        ("ib_score", ib_score, "IB score", 0.0, 45.0, False),
        ("jee_rank", jee_rank, "JEE Main rank", 1.0, None, True),
    )
    cleaned = {}
    for key, val, label, lo, hi, as_int in specs:
        num, err = _parse_bounded_score(val, label=label, lo=lo, hi=hi, as_int=as_int)
        if err:
            return None, err
        cleaned[key] = num
    return cleaned, None


def pg_degree_percent(data: dict | None) -> float | None:
    """Return qualifying-degree percentage for PG, never reusing UG 10+2 marks."""
    d = data or {}
    if d.get("degree_percent") not in (None, ""):
        try:
            return float(d["degree_percent"])
        except (TypeError, ValueError):
            return None
    if d.get("percent") not in (None, ""):
        prev_prog = find_program(str(d.get("program_interest") or d.get("program") or ""))
        prev_is_ug = bool(prev_prog and not is_pg_program(prev_prog))
        has_ug_evidence = any(d.get(k) not in (None, "") for k in _UG_MARKERS) or prev_is_ug
        if not has_ug_evidence:
            try:
                return float(d["percent"])
            except (TypeError, ValueError):
                return None
    return None


def _match_slab(slabs, value):
    val = round(value, 2)
    for slab in slabs:
        if slab["min"] <= val <= slab["max"]:
            return slab["percent"]
    return 0


def _scores(percent=None, board="state_board", eapcet_rank=None, jee_percentile=None, ib_score=None,
            level="ug", jee_rank=None):
    scores = []
    if percent is not None:
        # PG scholarships use the percentage in the qualifying degree, whatever the school board was.
        is_cbse = level != "pg" and str(board or "").lower() in ("cbse", "icse")
        scores.append(("cbse" if is_cbse else "state_board", float(percent)))
    if eapcet_rank is not None:
        scores.append(("eapcet_rank", int(eapcet_rank)))
    if jee_percentile is not None:
        scores.append(("jee_percentile", float(jee_percentile)))
    if ib_score is not None:
        scores.append(("ib", float(ib_score)))
    if jee_rank is not None:
        scores.append(("jee_rank", int(jee_rank)))
    return scores


def jee_rank_offers(jee_rank) -> list[dict]:
    """The fee card's JEE Main RANK offers that `jee_rank` qualifies for, in the card's own words: the Chancellor's
    Merit Scholarship (top 1,000) and the free laptop of the QS Ranking Merit Scholarship (top 20,000). The limits
    come from `special_scholarships[].rule` in the fee policy, never from code. [] for no rank or one outside them.
    A JEE Main rank is not an EAPCET rank and not a JEE percentile (the card's merit slabs use the percentile)."""
    try:
        rank = int(jee_rank)
    except (TypeError, ValueError):
        return []
    if rank < 1:
        return []
    return [dict(s) for s in special_scholarships()
            if (s.get("rule") or {}).get("exam") == "jee_main_rank" and rank <= int(s["rule"].get("max_rank") or 0)]


def jee_rank_tuition_percent(jee_rank, level: str = "ug") -> int:
    """100 when the JEE Main rank earns the Chancellor's Merit Scholarship (tuition only), else 0. Undergraduate
    only: JEE Main is an undergraduate entrance."""
    if level == "pg":
        return 0
    return max((int((s.get("rule") or {}).get("tuition_scholarship_percent") or 0) for s in jee_rank_offers(jee_rank)),
               default=0)


def jee_rank_limits() -> dict:
    """{'chancellors_merit': 1000, 'qs_ranking_merit': 20000}: the rank limits printed on the fee card."""
    return {s["key"]: int(s["rule"]["max_rank"]) for s in special_scholarships()
            if (s.get("rule") or {}).get("exam") == "jee_main_rank" and s["rule"].get("max_rank")}


def _score_text(kind: str, value, level: str = "ug") -> str:
    """'Intermediate 85%', 'EAPCET rank 40,000' ... for showing a score back to the student."""
    if kind == "eapcet_rank":
        return f"EAPCET rank {int(value):,}"
    if kind == "jee_percentile":
        return f"JEE Main {value:g} percentile"
    if kind == "ib":
        return f"IB score {value:g}/45"
    if kind == "jee_rank":
        return f"JEE Main rank {int(value):,}"
    if level == "pg":
        return f"qualifying degree {value:g}%"
    return f"{'CBSE/ICSE' if kind == 'cbse' else 'Intermediate'} {value:g}%"


def _no_slab_reason(kind: str, table: list) -> str:
    """Why a score earned no scholarship, in words a student understands."""
    if kind == "eapcet_rank":
        worst = max(s["max"] for s in table)
        return f"rank-based scholarships cover EAPCET ranks 1 to {int(worst):,} only"
    lowest = min(s["min"] for s in table)
    unit = {"jee_percentile": " percentile", "ib": " (IB score)"}.get(kind, "%")
    return f"merit scholarship starts at {lowest:g}{unit}"


def scholarship_for(program_key, percent=None, board="state_board",
                    eapcet_rank=None, jee_percentile=None, ib_score=None, jee_rank=None) -> dict:
    """Best scholarship across the scores given, plus what EACH score earns by itself.
    Never guesses a missing table. A JEE Main rank in the top 1,000 earns the Chancellor's Merit Scholarship
    (100% of tuition); otherwise the rank earns no slab (the card's JEE slabs use the percentile)."""
    cleaned, err = _validate_scores(percent, eapcet_rank, jee_percentile, ib_score, jee_rank)
    if err:
        return {"percent": 0, "basis": None, "basis_text": None, "not_configured": [],
                "considered": [], "error": err}
    percent = cleaned["percent"]
    eapcet_rank = cleaned["eapcet_rank"]
    jee_percentile = cleaned["jee_percentile"]
    ib_score = cleaned["ib_score"]
    jee_rank = cleaned["jee_rank"]
    data = load_data()
    prog = data["programs"][program_key]
    level = prog.get("level", "ug")
    slab_set = data["slab_sets"].get(prog["slab_set"], {})
    best, basis, basis_text, missing, considered = 0, None, None, [], []
    for kind, value in _scores(percent, board, eapcet_rank, jee_percentile, ib_score, level, jee_rank):
        label = _score_text(kind, value, level)
        if kind == "jee_rank":
            pct = jee_rank_tuition_percent(value, level)
            entry = {"score": label, "scholarship_percent": pct}
            if pct:
                entry["note"] = "Chancellor's Merit Scholarship (JEE Main rank in the top 1,000): tuition fee only"
            else:
                entry["note"] = ("the merit slab for JEE Main uses the percentile; the rank decides the Chancellor's "
                                 "Merit Scholarship (top 1,000) and the free laptop (top 20,000)")
            considered.append(entry)
            if pct > best:
                best, basis, basis_text = pct, f"jee rank {int(value)}", f"{label} (Chancellor's Merit Scholarship)"
            continue
        table = slab_set.get(kind) or []
        if not table:
            missing.append(kind)
            considered.append({"score": label, "scholarship_percent": 0,
                               "note": "this score is not used for scholarships in this program"})
            continue
        pct = _match_slab(table, value)
        entry = {"score": label, "scholarship_percent": pct}
        if not pct:
            entry["note"] = _no_slab_reason(kind, table)
        considered.append(entry)
        if pct > best:
            best, basis, basis_text = pct, f"{kind.replace('_', ' ')} {value:g}", label
    return {"percent": best, "basis": basis, "basis_text": basis_text, "not_configured": missing,
            "considered": considered}


def _exam_label(kind: str, prog: dict) -> str:
    if prog.get("level") == "pg" and kind == "state_board":
        return "Qualifying degree %"
    return EXAM_LABELS[kind]


def _range_text(kind: str, slab: dict) -> str:
    lo, hi = slab["min"], slab["max"]
    if kind == "eapcet_rank":
        return f"{lo:,} – {hi:,}"
    if kind == "ib":
        return f"{lo:g} and above" if hi >= 45 else f"{lo:g} – {hi:g}"
    unit = " %ile" if kind == "jee_percentile" else "%"
    if hi >= 100:
        return f"{lo:g}{unit} and above"
    return f"{lo:g} – {int(hi * 10) / 10:g}{unit}"


def _next_slab(program_key, pct_now, percent=None, board="state_board",
               eapcet_rank=None, jee_percentile=None, ib_score=None, jee_rank=None):
    """The next higher slab for the score the student gave: what it needs and what it saves."""
    data = load_data()
    prog = data["programs"][program_key]
    slab_set = data["slab_sets"].get(prog["slab_set"], {})
    scores = _scores(percent, board, eapcet_rank, jee_percentile, ib_score, prog.get("level", "ug"))
    if not scores:
        return None
    kind, _value = scores[0]
    higher = sorted((s for s in slab_set.get(kind) or [] if s["percent"] > pct_now),
                    key=lambda s: s["percent"])
    if not higher:
        return None
    nxt = higher[0]
    extra = round(prog["tuition_per_year"] * (nxt["percent"] - pct_now) / 100)
    return {"scholarship_percent": nxt["percent"],
            "requires": f"{_exam_label(kind, prog)}: {_range_text(kind, nxt)}",
            "extra_saving_first_year": inr(extra)}


def check_eligibility(program: str, percent=None, stream: str | None = None) -> dict:
    """Admission eligibility on marks, from the single eligibility module (never a threshold written here).
    Admission eligibility is NOT scholarship eligibility: scholarships are calculate_fee / scholarship_for."""
    from . import eligibility
    key = find_program(program)
    if not key and _is_generic_btech(program):
        # "btech" with no branch: the minimums differ by branch (CSE / ECE fee band), so ask the branch.
        return {"status": "need_branch",
                "ask_student": "Ask which B.Tech branch they want; minimums differ between branches."}
    if not key:
        return {"status": "unknown_program", "known_programs": list_programs()["programs"]}
    if percent in (None, ""):
        prog = load_data()["programs"].get(key) or {}
        out = {"status": "need_marks", "program": clean_program_name(key),
               "ask_student": "Ask what percentage they scored in 10+2 / Intermediate (never the total or maximum marks), "
                              "or the degree percentage for a PG programme. Do not assume any marks."}
        # v4.17.0: the subject requirement and minimum are known without marks, so a stream question ("I'm from
        # BiPC, can I join CSE?") is answered from them first; marks are asked only for the marks check.
        if prog.get("eligibility_note"):
            out["required_subjects"] = prog["eligibility_note"]
        if prog.get("min_percent") is not None:
            out["minimum_percent"] = prog["min_percent"]
        if stream and (guidance := eligibility.guidance("", {"stream": stream}, key)):
            out.update(eligible=False, explanation=guidance)
            out.pop("ask_student", None)
            return out
        if out.get("required_subjects"):
            out["answer_first"] = ("If the student asked about their stream or subjects, answer that from "
                                   "required_subjects before asking for marks.")
        return out
    clean_pct, err = _parse_bounded_score(percent, label="Percentage", lo=0.0, hi=100.0)
    if err:
        return {"status": "invalid_input", "program": clean_program_name(key), "error": err}
    result = eligibility.assess(key, clean_pct, stream)
    return {
        "status": "ok",
        "program": result["program"],
        "your_percent": result["percent"],
        "eligibility_status": result["status"],
        "eligible": result["eligible"],
        "lowest_listed_minimum": result["floor"],
        "highest_listed_minimum": result["ceiling"],
        "sources_disagree": result["conflict"],
        "requirement": (result.get("stream_requirement") or {}).get("label") or load_data()["programs"][key]["eligibility_note"],
        "explanation": eligibility.explain(result),
        "instruction": ("Give the student the 'explanation' text in your own words without changing any figure. "
                        "below_minimum: say clearly they do not meet the minimum on these marks; never say they "
                        "qualify. needs_confirmation: the official sources disagree, so do not say eligible or "
                        "not eligible; ask them to confirm with the Admissions Office. Never invent alternative "
                        "pathways or exceptions."),
    }


def list_programs(level: str | None = None) -> dict:
    data = load_data()
    want = level.lower() if isinstance(level, str) and level.lower() in ("ug", "pg") else None
    return {"status": "ok", "academic_year": data["academic_year"], "programs": [
        {"key": k, "name": p["name"], "level": p.get("level", "ug"),
         "tuition_per_year": inr(p["tuition_per_year"]),
         "minimum_percent": p["min_percent"]} for k, p in data["programs"].items()
        if not want or p.get("level", "ug") == want]}


def program_info(program: str) -> dict:
    """Eligibility, duration, tuition and scholarship slabs for one program (no student marks needed)."""
    data = load_data()
    key = find_program(program)
    if not key:
        return {"status": "unknown_program", "known_programs": list_programs()["programs"]}
    prog = data["programs"][key]
    slab_set = data["slab_sets"].get(prog["slab_set"], {})
    slabs = {}
    for kind, table in slab_set.items():
        if table:
            slabs[_exam_label(kind, prog)] = [
                f"{_range_text(kind, s)} -> {s['percent']}% scholarship"
                for s in sorted(table, key=lambda s: s["percent"])]
    info = {
        "status": "ok", "academic_year": data["academic_year"], "source": data["source"],
        "program": prog["name"], "level": prog.get("level", "ug"),
        "duration_years": prog.get("duration_years"),
        "minimum_percent": prog["min_percent"],
        "eligibility": prog["eligibility_note"],
        "tuition_per_year": inr(prog["tuition_per_year"]),
        "tuition_per_semester": inr(prog["tuition_per_year"] / 2),
        "tuition_split": "Only tuition is split equally between the two semesters; other charges are added by the calculator.",
        "yearly_tuition_increase": inr(prog["yearly_increase"]),
        "merit_scholarship_slabs": slabs,
        "reminder": "Admission depends on seat availability and document verification.",
    }
    if prog.get("min_percent_confirmed") is False:
        info["note"] = f"The {prog['min_percent']:g}% PG minimum is subject to confirmation by the Admissions Office."
    if prog.get("duration_years") is None:
        info["duration_note"] = "Course duration is not in the fee policy. Do not state one."
    return info


def special_concessions(category: str = "") -> dict:
    """Annual special-category concessions from the fee card, optionally filtered by a keyword."""
    data = load_data()
    items = data.get("special_concessions", [])
    ignore = {"state", "level", "student", "students", "from", "any", "the", "and", "for", "child",
              "children", "scholarship", "concession", "discount", "fee", "there"}
    words = [w for w in re.findall(r"[a-z]+", (category or "").lower()) if len(w) > 2 and w not in ignore]
    matched = [c for c in items
               if any(w in c["label"].lower() or w in c["key"] for w in words)] if words else []
    return {
        "status": "ok", "academic_year": data["academic_year"],
        "matching": [{"category": c["label"], "per_year": inr(c["amount"])} for c in matched],
        "all_categories": [{"category": c["label"], "per_year": inr(c["amount"]),
                            **({"selectable": False, "note": c.get("note", "")} if not c.get("selectable", True) else {})}
                           for c in items],
        "note": data.get("special_concession_note", ""),
        "instruction": "If 'matching' is empty, say plainly that the category asked about is not in the "
                       "official list, then mention the closest listed categories. Do not ask the student "
                       "for personal hardship details; documents go to the Admissions Office.",
    }


def charge_amount(key: str, variant: str | None = None) -> int:
    """One fee head from the fee card, e.g. charge_amount('other_fee') -> 15000."""
    c = load_data()["charges"][key]
    return int(c[variant] if variant else (c.get("amount") or 0))


def transport_fee_notice() -> str:
    """Transport is an optional service with a route-dependent fee, not a fee estimate item."""
    return load_data()["transport_note"]


def hostel_per_year() -> dict:
    """Hostel room fees per year, as printed on the official 2027-28 fee card (same for boys and girls)."""
    return dict(load_data().get("hostel", {}).get("per_year", {}))


def room_sharing(text: str) -> str:
    """'2', '3' or '4' (the default) from "AC 2-sharing", "3 seater", "double sharing"... in a student's words."""
    low = (text or "").lower()
    if re.search(r"(?<!\d)2\s*[- ]?(?:shar|bed|person|member|sea)|\b(?:double|twin)\s*(?:shar|room|bed|occupancy)", low):
        return "2"
    if re.search(r"(?<!\d)3\s*[- ]?(?:shar|bed|person|member|sea)|\btriple\s*(?:shar|room|bed|occupancy)", low):
        return "3"
    return "4"


def hostel_increase_note() -> str:
    """The fee card's yearly hostel increase ("up to ₹10,000"), as a sentence; empty if the card has none."""
    up_to = load_data().get("hostel", {}).get("yearly_increase_up_to")
    return (f"The hostel fee can increase by up to {inr(up_to)} every year; later years here use the Year 1 "
            f"hostel rate." if up_to else "")


def hostel_one_time_charges(hostel: str | None) -> list[tuple[str, str, int]]:
    """(key, label, amount) of the one-time hostel charges for a room type: registration, electricity and
    caution deposits."""
    if not hostel or hostel == "none":
        return []
    ch = load_data()["charges"]
    out = []
    for key in load_data().get("hostel", {}).get("one_time", ()):
        c = ch.get(key)
        if not c:
            continue
        amount = c["ac" if str(hostel).startswith("ac") else "non_ac"] if "ac" in c and "non_ac" in c else c.get("amount", 0)
        if amount:
            out.append((key, c["label"], int(amount)))
    return out


def special_scholarships() -> list[dict]:
    """Chancellor's Merit Scholarship, QS Ranking Merit Scholarship and the early admission gift (fee card)."""
    return [dict(s) for s in load_data().get("special_scholarships", [])]


def _allocate(amount: int, where, semesters: int = 2) -> list[int]:
    """Place an annual amount in one semester (1, 2) or split it ('split')."""
    out = [0] * semesters
    if where == "split":
        first = round(amount / semesters)
        out[0] = first
        for i in range(1, semesters):
            out[i] = (amount - first) // (semesters - 1)
        out[-1] += amount - sum(out)
    else:
        out[max(0, min(semesters, int(where or 1)) - 1)] = amount
    return out


def _concession_items(concessions) -> list[dict]:
    """Selected special-category concessions (keys or labels) that the fee card lists and a student may claim."""
    items = {c["key"]: c for c in load_data().get("special_concessions", [])}
    by_label = {c["label"].lower(): c for c in items.values()}
    chosen = []
    for c in concessions or ():
        key = c.get("key") if isinstance(c, dict) else c
        item = items.get(key) or by_label.get(str(key or "").lower())
        if item and item.get("selectable", True) and item not in chosen:
            chosen.append(item)
    return chosen


def max_concessions_for(program_key: str | None) -> int:
    """How many special concessions a programme allows: two for UG and MBA, one for other PG programmes."""
    data = load_data()
    rules = data.get("special_concession_rules", {})
    prog = data["programs"].get(program_key or "", {})
    if prog.get("level") == "pg" and program_key not in rules.get("two_concession_pg_programs", []):
        return int(rules.get("max_concessions_pg", 1))
    return int(rules.get("max_concessions", 2))


def concession_band_limit(program_key: str | None) -> int | None:
    """The most a year's merit scholarship + two concessions may take off tuition before the 2nd concession stops
    applying: the 40% scholarship band of the programme's standard tuition (None for an unknown programme)."""
    data = load_data()
    prog = data["programs"].get(program_key or "")
    if not prog:
        return None
    band = float(data.get("special_concession_rules", {}).get("second_concession_band_percent", 40))
    return round(int(prog["tuition_per_year"]) * band / 100)


def _apply_concession_limits(chosen: list[dict], scholarship_amount: int,
                             program_key: str | None) -> tuple[list[dict], list[str]]:
    """The concessions that apply, by the fee card's rules, and why any were left out.

    - UG and MBA: at most two. The second applies only if the overall fee stays within the 40% scholarship band,
      i.e. merit scholarship + both concessions are no more than 40% of the standard tuition.
    - Other PG programmes: only one.
    The larger concession counts as the first.
    """
    if not chosen:
        return [], []
    max_count = max_concessions_for(program_key)
    ordered = sorted(chosen, key=lambda c: -int(c["amount"]))
    flags: list[str] = []
    if len(ordered) > max_count:
        flags.append("Only one special category concession is permitted for this postgraduate programme."
                     if max_count == 1 else f"At most {max_count} special category concessions apply together.")
    limited = ordered[:max_count]
    band = concession_band_limit(program_key)
    if len(limited) > 1 and band is not None and int(scholarship_amount) + sum(int(c["amount"]) for c in limited) > band:
        flags.append(f"The second concession applies only if your merit scholarship and both concessions stay within "
                     f"the 40% scholarship band ({inr(band)} a year for this programme), so only the first one "
                     f"(\"{limited[0]['label']}\") is applied. The Admissions Office confirms.")
        limited = limited[:1]
    return limited, flags


def fee_schedule(program_key: str, scholarship_percent: float = 0, *, hostel: str | None = None,
                 transport: bool = False, specialization: bool = False, concessions=()) -> dict:
    """THE semester-wise fee engine (steps 3-14 of the fee policy). Deterministic, component based.

    Tuition is the only amount split between the two semesters. Every other head is placed where the
    policy (or its configurable ``schedule``) says: one-time charges once, annual charges whole in one
    semester, optional charges only when chosen, and no merit scholarship on any charge.
    """
    data = load_data()
    prog = data["programs"][program_key]
    rules = data.get("schedule", {})
    n_sem = int(rules.get("semesters_per_year", 2))
    years = prog.get("duration_years") or 1
    base = int(prog["tuition_per_year"])
    inc = int(prog["yearly_increase"])
    scholarship = round(base * float(scholarship_percent) / 100)                       # step 4-5
    continues = rules.get("scholarship_continues_every_year", True)
    charges = data["charges"]
    hostel_fee = hostel_per_year().get(hostel, 0) if hostel and hostel != "none" else 0
    spec_on = bool(specialization) and program_key in rules.get("specialization_fee_programs", [])
    chosen = _concession_items(concessions)
    limited_concessions, concession_flags = _apply_concession_limits(chosen, scholarship, program_key)
    concession_total = sum(int(c["amount"]) for c in limited_concessions)

    out_years, course_total = [], 0
    for y in range(1, years + 1):
        sch_y = scholarship if (y == 1 or continues) else 0
        annual = base - sch_y + (y - 1) * inc                                            # step 6
        ded = min(concession_total, annual)
        sem_tuition = _allocate(annual, "split", n_sem)                                   # step 8
        sems = [{"semester": s + 1, "items": [{"key": "tuition", "label": "Tuition", "amount": sem_tuition[s],
                                                "kind": "tuition"}]} for s in range(n_sem)]

        def put(key, label, amount, where, kind="charge"):
            for s, amt in enumerate(_allocate(int(amount), where, n_sem)):
                if amt:
                    sems[s]["items"].append({"key": key, "label": label, "amount": amt, "kind": kind})

        # step 9: concessions, an annual deduction from tuition (never more than the year's tuition or cap)
        if ded:
            first = int(rules.get("concession_semester", 1)) - 1 if rules.get("concession_semester") != "split" else None
            parts = _allocate(ded, "split" if first is None else first + 1, n_sem)
            for s in range(n_sem):                     # a deduction never exceeds that semester's tuition
                over = parts[s] - sem_tuition[s]
                if over > 0:
                    parts[s] -= over
                    parts[(s + 1) % n_sem] += over
            for s, amt in enumerate(parts):
                if amt:
                    sems[s]["items"].append({"key": "concession", "label": "Special concession",
                                             "amount": -amt, "kind": "concession"})
        # steps 10-11: charges, placed by the policy
        if y == 1:
            c = charges["enrollment_fee"]
            put("enrollment_fee", c["label"], c["amount"], c.get("semester", 1))
        if y == 1 or rules.get("other_fee_every_year", True):
            put("other_fee", charges["other_fee"]["label"], charges["other_fee"]["amount"],
                charges["other_fee"].get("semester", 1))
        c = charges["exam_fee"]                                   # every semester (fee card)
        if c.get("kind") == "per_semester" or rules.get("exam_fee_every_semester"):
            for s in range(n_sem):
                put("exam_fee", c["label"], c["amount"], s + 1)
        elif y == 1:
            put("exam_fee", c["label"], c["amount"], c.get("semester", 1))
        if spec_on and y >= charges["specialization_fee"].get("from_year", 2):
            put("specialization_fee", charges["specialization_fee"]["label"], charges["specialization_fee"]["amount"],
                charges["specialization_fee"].get("semester", 1))
        # Transport preference may be collected, but no unconfirmed bus amount is payable here.
        if hostel_fee:
            put("hostel", f"Hostel ({HOSTEL_LABELS.get(hostel, hostel)})", hostel_fee, rules.get("hostel_semester", 1),
                "optional")
            if y == 1:
                for key, label, amount in hostel_one_time_charges(hostel):
                    put(key, label, amount, 1, "optional")
        for s in sems:                                                                    # step 12
            s["total"] = sum(i["amount"] for i in s["items"])
        year_total = sum(s["total"] for s in sems)                                        # step 13
        course_total += year_total
        out_years.append({"year": y, "tuition_before_scholarship": base + (y - 1) * inc, "scholarship": sch_y,
                          "annual_tuition": annual, "concession": ded,
                          "semesters": sems, "total": year_total})
    return {"years": out_years, "duration_known": bool(prog.get("duration_years")),
            "course_total": course_total if prog.get("duration_years") else None,           # step 14
            "concessions": [{"key": c["key"], "label": c["label"], "amount": c["amount"]} for c in limited_concessions],
            "concession_flags": concession_flags}


def verification_flags(program_key: str, percent=None, jee_percentile=None, ib_score=None,
                       eapcet_rank=None) -> list[str]:
    """Things the Admissions Office must verify before the estimate is final (never hidden from the student)."""
    data = load_data()
    prog = data["programs"][program_key]
    flags = []
    if percent is not None and float(percent) < float(prog["min_percent"]):
        flags.append(f"Your marks are below the {prog['min_percent']:g}% minimum listed for this programme; "
                     f"admission needs verification by the Admissions Office.")
    if prog.get("min_percent_confirmed") is False:
        flags.append(f"The {prog['min_percent']:g}% minimum for postgraduate programmes is subject to confirmation.")
    if jee_percentile is not None and 94.5 < float(jee_percentile) < 95:
        flags.append(data.get("jee_gap_note", ""))
    return [f for f in flags if f]


def calculate_fee(program: str, percent=None, board="state_board", eapcet_rank=None,
                  jee_percentile=None, hostel="none", specialization=False,
                  ib_score=None, transport=False, concessions=(), jee_rank=None) -> dict:
    """The ONE fee calculator (chatbot, admission flow and frontend all call it).

    Order: resolve programme -> check minimum -> base tuition -> scholarship -> increment -> concessions ->
    split tuition -> place charges -> semester payables -> annual payable -> course total.
    """
    data = load_data()
    key = find_program(program)                                                          # step 1
    if key in ("btech_cse", "btech_ece") and (picked := named_specialisation(key, program)):
        specialization = picked
    if not key:
        return {"status": "unknown_program",
                "ask_student": "Ask which course or branch they mean.",
                "known_programs": list_programs()["programs"]}
    cleaned, err = _validate_scores(percent, eapcet_rank, jee_percentile, ib_score, jee_rank)
    if err:
        return {"status": "invalid_input", "program_key": key,
                "program": clean_program_name(key, specialization=specialization, user_text=program),
                "error": err}
    percent = cleaned["percent"]
    eapcet_rank = cleaned["eapcet_rank"]
    jee_percentile = cleaned["jee_percentile"]
    ib_score = cleaned["ib_score"]
    jee_rank = cleaned["jee_rank"]
    prog = data["programs"][key]
    sch = scholarship_for(key, percent, board, eapcet_rank, jee_percentile, ib_score, jee_rank)
    pct = sch["percent"]
    base = prog["tuition_per_year"]                                                       # step 3
    plan = fee_schedule(key, pct, hostel=hostel, transport=transport, specialization=specialization,
                        concessions=concessions)
    y1 = plan["years"][0]
    s1, s2 = y1["semesters"][0], y1["semesters"][1]
    has_hostel = any(i["key"] == "hostel" for i in s1["items"] + s2["items"])
    hostel_fee = hostel_per_year().get(hostel, 0) if has_hostel else 0
    spec_applies = bool(specialization) and key in data.get("schedule", {}).get("specialization_fee_programs", [])

    def money_rows(sem):
        return [{"key": i["key"], "item": i["label"], "amount": inr(i["amount"]), "kind": i["kind"]}
                for i in sem["items"]]

    result = {
        "status": "ok",
        "academic_year": data["academic_year"],
        "source": data["source"],
        "policy_id": data.get("policy_id"),
        "data_status": "verified" if data.get("verified") else
        "UNVERIFIED: tell the student the final fee will be confirmed by the Admissions Office",
        "program_key": key,
        "program": clean_program_name(key, specialization=specialization, user_text=program),
        "raw_program_name": prog["name"],
        "scholarship_percent": pct,
        "scholarship_basis": sch["basis"],
        "scholarship_basis_text": sch["basis_text"],
        # What each score earns by itself. The best one is applied; scholarships are not added together.
        "scores_considered": sch["considered"],
        "tuition_first_year": inr(base),
        "scholarship_amount_per_year": inr(y1["scholarship"]),
        "tuition_first_year_after_scholarship": inr(y1["annual_tuition"]),
        "per_semester_after_scholarship": inr(s1["items"][0]["amount"]),
        "saving_first_year": inr(y1["scholarship"]),
        "one_time_enrollment_fee": inr(charge_amount("enrollment_fee")),
        "exam_fee_per_semester": inr(charge_amount("exam_fee")),
        "other_fee_per_year": inr(charge_amount("other_fee")),
        "has_hostel": has_hostel,
        "hostel": {
            "type": HOSTEL_LABELS.get(hostel),
            "per_year": inr(hostel_fee),
            "one_time": [{"item": label, "amount": inr(amount)} for _k, label, amount in hostel_one_time_charges(hostel)],
            "yearly_increase_note": hostel_increase_note(),
        } if has_hostel else None,
        "transport_per_year": None,  # Compatibility field. The university confirms the amount at admission.
        "specialization_fee_per_year": inr(charge_amount("specialization_fee")) if spec_applies else None,
        "concessions_applied": [{"category": c["label"], "per_year": inr(c["amount"])} for c in plan["concessions"]],
        "concession_first_year": inr(y1.get("concession", 0)) if y1.get("concession") else None,
        "semester_1": {"items": money_rows(s1), "total": inr(s1["total"])},
        "semester_2": {"items": money_rows(s2), "total": inr(s2["total"])},
        "sem1_total_payable": inr(s1["total"]),
        "sem2_total_payable": inr(s2["total"]),
        # A semester with no one-time or annual charges (Year 1, Semester 2).
        "total_per_semester": inr(s2["total"]),
        "first_year_total_payable": inr(y1["total"]),
        "yearly_increase": inr(prog["yearly_increase"]),
        "schedule": [{"year": y["year"], "annual_tuition": inr(y["annual_tuition"]),
                      "semesters": [{"semester": s["semester"], "items": money_rows(s), "total": inr(s["total"])}
                                    for s in y["semesters"]],
                      "total": inr(y["total"])} for y in plan["years"]],
        "not_included": ["books and personal expenses"]
        + ([] if has_hostel else ["hostel (optional)"]),
        "notes": [],
        "flags": verification_flags(key, percent, jee_percentile, ib_score, eapcet_rank)
        + list(plan.get("concession_flags") or [])
        # several concessions: the cap rules above say how many apply; each is still verified on proof
        + (["Each special concession is applied after the Admissions Office verifies its proof."]
           if len(plan["concessions"]) > 1 else []),
    }
    if plan["course_total"] is not None:
        result["duration_years"] = prog["duration_years"]
        result["year_by_year"] = [{"year": y["year"], "tuition": inr(y["tuition_before_scholarship"]),
                                   "after_scholarship": inr(y["annual_tuition"]),
                                   "per_semester": inr(y["semesters"][0]["items"][0]["amount"]),
                                   "total_payable": inr(y["total"])} for y in plan["years"]]
        result["full_course_total"] = inr(plan["course_total"])
    else:
        result["notes"].append("Course duration is not set in the fee policy, so no full-course total.")

    nxt = _next_slab(key, pct, percent, board, eapcet_rank, jee_percentile, ib_score)
    if nxt:
        result["next_scholarship_slab"] = nxt
    if has_hostel:
        result["hostel_options_per_year"] = {HOSTEL_LABELS[k]: inr(v) for k, v in hostel_per_year().items()}
        if hostel_increase_note():
            result["notes"].append(hostel_increase_note())
    if sch["not_configured"]:
        result["notes"].append(
            "No scholarship table is configured for: " + ", ".join(sch["not_configured"]) +
            ". Do NOT state a scholarship for that score; say the Admissions Office will confirm it.")
    given = _scores(percent, board, eapcet_rank, jee_percentile, ib_score, jee_rank=jee_rank)
    if not given:
        result["notes"].append("No marks or rank given, so no scholarship applied. Ask for marks to personalise.")
    elif pct == 0 and not sch["not_configured"]:
        result["notes"].append("This score is outside the merit scholarship slabs, so the standard fee applies. "
                               "Another score (board %, JEE, EAPCET) may still qualify.")
    result["notes"].append("Merit scholarship applies to tuition only, subject to marksheet verification.")
    if jee_rank is not None and prog.get("level", "ug") != "pg":
        # The fee card's JEE Main RANK offers (12 Dec 2026): the Chancellor's Merit Scholarship (top 1,000, tuition
        # only) and the free laptop (top 20,000). The rank card is verified by the Admissions Office.
        offers = jee_rank_offers(jee_rank)
        result["jee_rank_offers"] = [{"name": o["name"], "benefit": o["benefit"], "who": o["who"]} for o in offers]
        if offers:
            result["flags"].append("JEE Main rank offers are confirmed by the Admissions Office against the official "
                                   "JEE Main rank card.")
        if len(offers) > 1:
            result["flags"].append("The fee card lists the Chancellor's Merit Scholarship and the free laptop "
                                   "separately; the Admissions Office confirms whether both are given together.")
    if percent is not None:
        # Admission eligibility is separate from the scholarship: a 23% student gets no "you qualify".
        from . import eligibility                                                         # step 2
        verdict = eligibility.assess(key, float(percent))
        result["admission_eligibility"] = {
            "status": verdict["status"], "eligible": verdict["eligible"],
            "lowest_listed_minimum": verdict["floor"], "highest_listed_minimum": verdict["ceiling"],
            "explanation": eligibility.explain(verdict),
        }
        if verdict["status"] == eligibility.BELOW:
            result["instruction"] = ("The student's marks are BELOW the programme minimum. Lead with the "
                                     "admission_eligibility explanation: they do not meet the minimum on these "
                                     "marks. Do not present this fee as a fee they can pay or say they qualify.")
    return result


def rankings() -> dict:
    """Rankings and accreditations exactly as printed on the official fee card."""
    data = load_data()
    return {"status": "ok", "source": data["source"], "rankings": data.get("rankings", [])}


def compare_programs(program_a: str, program_b: str, **score) -> dict:
    """Side-by-side academic, eligibility & fee comparison of two SRU programmes or specialisations."""
    from . import comparisons

    rows = []
    for raw_name in (program_a, program_b):
        target = comparisons.resolve_target(str(raw_name or ""))
        fee_input = target["key"] if target else raw_name
        r = calculate_fee(fee_input, **score)
        if r.get("status") != "ok":
            return {"status": "unknown_program", "unknown": raw_name,
                    "known_programs": list_programs()["programs"]}
        row = {k: r.get(k) for k in (
            "program", "scholarship_percent", "tuition_first_year",
            "tuition_first_year_after_scholarship", "per_semester_after_scholarship", "sem1_total_payable",
            "sem2_total_payable", "first_year_total_payable", "yearly_increase", "duration_years",
            "full_course_total")}
        if target:
            prof = comparisons.comparison_profile(target)
            row.update({
                "program": prof["name"],
                "short_label": prof["short_label"],
                "level": prof["level"],
                "eligibility": prof["eligibility"],
                "minimum_percent": prof["minimum_percent"],
                "focus": prof["focus"],
                "core_subjects": prof["core_subjects"],
                "labs": prof["labs"],
                "careers": prof["careers"],
                "key_advantage": prof["key_advantage"],
            })
        rows.append(row)
    data = load_data()
    return {"status": "ok", "academic_year": data["academic_year"], "source": data["source"],
            "comparison": rows,
            "instruction": "Compare strictly the two named programmes/specialisations in a concise Markdown table. "
                           "Include tuition figures ONLY if the student explicitly asked about fees or cost."}


def fee_config() -> dict:
    """Everything the Fee & Scholarship Calculator needs to draw itself. Every payable in here is produced
    by fee_schedule (the one engine); the frontend shows these numbers and never does fee maths itself."""
    data = load_data()
    programs = []
    for key, prog in data["programs"].items():
        slab_set = data["slab_sets"].get(prog["slab_set"], {})
        exams = [{"key": k, "label": _exam_label(k, prog)} for k in EXAM_LABELS if slab_set.get(k)]
        percents = sorted({0} | {s["percent"] for table in slab_set.values() for s in table})
        slabs = []
        for pct in percents:
            ranges, bounds = {}, {}
            for kind, table in slab_set.items():
                hit = [s for s in table if s["percent"] == pct]
                if hit:
                    ranges[kind] = _range_text(kind, hit[0])       # text to show
                    bounds[kind] = [hit[0]["min"], hit[0]["max"]]  # numbers to match a score against
            plan = fee_schedule(key, pct)
            y1 = plan["years"][0]
            slabs.append({"scholarship_percent": pct, "ranges": ranges, "bounds": bounds,
                          "annual_tuition": y1["annual_tuition"], "saving_per_year": y1["scholarship"],
                          "tuition_per_semester": y1["semesters"][0]["items"][0]["amount"],
                          "semesters": [{"semester": s["semester"], "total": s["total"],
                                         "items": [{"label": i["label"], "amount": i["amount"], "kind": i["kind"]}
                                                   for i in s["items"]]} for s in y1["semesters"]],
                          "first_year_total": y1["total"], "course_total": plan["course_total"],
                          "years": [{"year": y["year"], "annual_tuition": y["annual_tuition"], "total": y["total"]}
                                    for y in plan["years"]] if plan["course_total"] else []})
        programs.append({
            "id": key, "name": prog["name"], "level": prog.get("level", "ug"),
            "tuition_per_year": prog["tuition_per_year"],
            "yearly_increase": prog["yearly_increase"],
            "duration_years": prog.get("duration_years"),
            "minimum_percent": prog["min_percent"],
            "minimum_confirmed": prog.get("min_percent_confirmed", True),
            "eligibility": prog.get("eligibility_note", ""),
            "specialization_fee_applies": key in data.get("schedule", {}).get("specialization_fee_programs", []),
            "exams": exams, "slabs": slabs,
        })
    return {
        "status": "ok", "academic_year": data["academic_year"], "source": data["source"],
        "policy_id": data.get("policy_id"),
        "charges": {k: {kk: vv for kk, vv in v.items()} for k, v in data["charges"].items()},
        "schedule": {k: v for k, v in data.get("schedule", {}).items() if not k.startswith("_")},
        "hostel_per_year": hostel_per_year(), "hostel_labels": HOSTEL_LABELS,
        "hostel_status": data.get("hostel", {}).get("source", ""),
        "hostel_yearly_increase_up_to": data.get("hostel", {}).get("yearly_increase_up_to"),
        "special_concessions": [c for c in data.get("special_concessions", []) if c.get("selectable", True)],
        "special_concession_rules": {k: v for k, v in data.get("special_concession_rules", {}).items()
                                     if not k.startswith("_")},
        "special_concession_note": data.get("special_concession_note", ""),
        "special_scholarships": special_scholarships(),
        "terms": data.get("terms", []),
        "programs": programs,
    }
