"""Page-specific evidence from the supplied 2026–27 placement brochure extract."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from . import fees, knowledge
from .handbook_context import _passage_block

_TABLES = Path(__file__).resolve().parents[1] / "data" / "placement_brochure_2026_27.json"
_TRAINING = "21_placement_brochure_2026_27.md"
_EMPLOYERS = re.compile(r"\b(?:recrui\w*|companies|company|firms?|employers?|hiring|hire[sd]?)\b", re.I)
_LOGOS = re.compile(r"\blogos?\b.*\b(?:brochure|placements?|recruiters?)\b|"
                    r"\b(?:brochure|placements?|recruiters?)\b.*\blogos?\b", re.I)
_MY_PROGRAM = re.compile(r"\b(?:my branch|my course|my programme|for it|for this branch)\b", re.I)
_PROFILE = re.compile(r"\b(?:academic profiles?|academic scores?|score (?:groups?|bands?))\b|"
                      r"\b60\s*%\s*,\s*60\s*%|\bstudents?\b.*\b(?:throughout|brochure)\b|"
                      r"\b(?:throughout|brochure)\b.*\bstudents?\b", re.I)
_OUTCOMES = re.compile(r"\b(?:placed|selected|hired|recruited|got|received|offers?|jobs?|eligible|eligibility|"
                       r"cutoffs?|admissions?|scholarships?|criteria|salar(?:y|ies)|stipends?|internships?|packages?|mandatory|required|guarantee\w*|"
                       r"placement (?:rate|percentage))\b", re.I)
_BRANCH_ONLY = re.compile(
    r"(?:(?:and|what about|how about|for|in) )?(?:b\.?tech\.? )?"
    r"(?:cse|ece|eee|civil|mech(?:anical)?|mca|mba|bba|m\.?tech|(?:b\.?sc\.? )?agri(?:culture)?)"
    r"(?: engineering)?[?.! ]*", re.I)
_EEE = re.compile(r"\belectrical\s+(?:and|&)\s+electronics\b", re.I)
_AIML = re.compile(r"\b(?:ai\s*(?:and|[&/])?\s*ml|artificial intelligence (?:and|&) machine learning)\b", re.I)
_SKILL = re.compile(r"\b(technical|corporate|soft|coding) skills?\b", re.I)
_TRAINING_QUERY = re.compile(r"\b(?:cssp|placement) (?:training|preparation|prep)\b|"
                             r"\b(?:training|prepare|preparation) for (?:campus )?placements?\b", re.I)


@lru_cache(maxsize=1)
def _tables() -> dict:
    return json.loads(_TABLES.read_text(encoding="utf-8"))


def _page(title: str, page: int, text: str) -> str:
    return _passage_block(f"SRU placements 2026–27 · {title} (page {page})", _tables()["source"], text)


def _academic_profile(program: str) -> str:
    table = _tables()["academic_profiles"].get(program)
    if not table:
        return ""
    lines = ["SRU 2026–27 academic profile. These are student counts in overlapping score groups. "
             "They cannot be added or used to infer placements, offers, eligibility or admission cutoffs.",
             "Programme | " + " | ".join(table["columns"])]
    lines += [name + " | " + " | ".join(map(str, row)) for name, row in table["rows"].items()]
    return _page(f"{fees.short_name(program)} academic profile", table["page"], "\n".join(lines))


def _recruiters(program: str) -> str:
    group = "mba_bba" if program in {"mba", "bba"} else program
    entry = _tables()["recruiters"].get(group)
    if entry:
        label = "MBA and BBA" if group == "mba_bba" else fees.short_name(program)
        return _page(f"{label} recruiters", entry["page"], entry["text"])
    if program in {"mtech", "mca"}:
        return _page(f"{fees.short_name(program)} recruiter coverage", 5,
                     f"The brochure gives no separate recruiter list for {fees.short_name(program)}. "
                     "The CSE examples are labelled for CSE only.")
    return ""


def _programme(text: str) -> str | None:
    # The brochure abbreviates these departments. Avoid treating the pronoun 'me' as Mechanical.
    if re.search(r"\bCE\b", text):
        return fees.find_program(re.sub(r"\bCE\b", "Civil Engineering", text))
    if re.search(r"\bME\b", text) and not re.search(r"\b(?:tell|give|show|for|help) ME\b", text, re.I):
        return fees.find_program(re.sub(r"\bME\b", "Mechanical Engineering", text))
    # Lowercase "eee" is context sensitive in Roman Telugu. Supply the recruitment context here only.
    if _EMPLOYERS.search(text) and re.search(r"\beee\b", text):
        text = f"placements {text}"
    return fees.find_program(text)


def scoped(message: str) -> bool:
    """A scoped question should never open the university-wide company leaderboard."""
    return bool(_LOGOS.search(message) or _MY_PROGRAM.search(message) or _programme(message))


def _training(skills: list[str]) -> str:
    # Select by section, so "corporate skills" will not also receive the technical syllabus.
    headings = {"technical skills" if skill == "coding" else f"{skill} skills" for skill in skills}
    hits = knowledge.search("CSSP placement training", k=10)
    return "\n\n".join(
        _passage_block(hit["title"], hit["source"], hit["text"])
        for hit in hits if hit["source"] == _TRAINING and "CSSP placement training" in hit["title"]
        and (not headings or hit["title"].split(" > ")[-1].casefold() in headings)
    )


def evidence(message: str, active_program: str | None, previous: str) -> str:
    if _LOGOS.search(message):
        entry = _tables()["logos"]
        return _page("Logo panel", entry["page"], entry["text"])
    skills = _SKILL.findall(message.casefold())
    if skills or _TRAINING_QUERY.search(message):
        return _training(skills)
    employer = _EMPLOYERS.search(message)
    profile = not employer and _PROFILE.search(message) and not _OUTCOMES.search(message)
    recruiters = employer or (
        re.search(r"\bplacements?\b", message, re.I) and not _OUTCOMES.search(message)
        and not re.search(r"\b(?:how many|total|count|percentage|rate|statistics|average|median|highest)\b", message, re.I)
    )
    follow = _BRANCH_ONLY.fullmatch(message.strip()) and _EMPLOYERS.search(previous)
    if not (profile or recruiters or follow):
        return ""
    if re.search(r"\b20(?!26\b|27\b)\d{2}\b", message):
        return ""  # A different cohort needs its own evidence.
    # "Electrical and Electronics" is one department, even in a comparison.
    message = _EEE.sub("EEE", message)
    program = _programme(message)
    if not program and _MY_PROGRAM.search(message):
        program = active_program
    if not program:
        return ""
    # Both CSE and ECE publish AI & ML rows. A specialisation alone cannot select between them.
    if program == "btech_cse" and _AIML.search(message) and not _programme(_AIML.sub("", message)):
        programs = [active_program] if active_program in {"btech_cse", "btech_ece"} else ["btech_cse", "btech_ece"]
        select = _academic_profile if profile else _recruiters
        return "\n\n".join(select(key) for key in programs)
    if profile:
        return _academic_profile(program)
    if program in {"mca", "mtech"}:
        return _recruiters(program)
    programs = [program]
    # Keep distinct departments when a student compares two recruiter lists.
    if re.search(r"\b(?:and|vs|versus)\b|[,/]", message, re.I):
        for part in re.split(r"\b(?:and|vs|versus)\b|[,/]", message, flags=re.I):
            if match := _programme(part):
                programs.append(match)
    return "\n\n".join(dict.fromkeys(_recruiters(key) for key in programs)).strip()
