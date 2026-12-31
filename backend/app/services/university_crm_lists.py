"""The course, state and city menus of the university's own registration form, as the CRM knows them (docs/126).

The CRM refuses a course name it does not know, so the chat offers these names only. Courses and states: the CRM team's
lists of 31 Dec 2026. Cities: the public form on https://admission.sru.edu.in/, read on the same day."""

import json
from pathlib import Path


def _read(name: str):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


_LISTS = _read("university_crm_lists.json")
COURSES: dict[str, dict] = {c["name"]: c for c in _LISTS["courses"]}
STATES: dict[str, str] = {s["code"]: s["name"] for s in _LISTS["states"]}
CITIES: dict[str, list[str]] = _read("university_crm_cities.json")


def city(state_code: str, typed: str | None) -> str | None:
    """The CRM's own spelling of a city, or None for a place that is not on its list."""
    wanted = " ".join((typed or "").split()).casefold()
    return next((name for name in CITIES[state_code] if name.casefold() == wanted), None)
