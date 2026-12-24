"""Sports and food facts for the fixed campus replies, read from the verified facts store.

The sports list, the sports area beside Block 3, the gym beside Block 1, the canteen menu and the midnight delivery for
hostel students come from knowledge_base/verified_facts.json (fact.campus.sports, fact.campus.food; SRU updates of 22
and 23 Dec 2026). The fixed
replies in campus_life, study_guidance, focused_answers and responses read them here, so a correction is made once,
in data. Each function returns "" or [] when the fact is missing or expired, and callers then leave the detail out.
"""
from __future__ import annotations

from . import fact_service

SPORTS = "fact.campus.sports"
FOOD = "fact.campus.food"
SPORTS_SOURCE = {"document_id": SPORTS, "title": "SRU sports facilities (Dec 2026)"}
FOOD_SOURCE = {"document_id": FOOD, "title": "SRU canteen and midnight food (Dec 2026)"}


def _metadata(fact_id: str) -> dict:
    fact = fact_service.get_fact(fact_id)
    if not fact or fact.verification_status != "verified" or not fact_service._is_active(fact):
        return {}
    return dict(fact.metadata or {})


def listed(names: list[str]) -> str:
    """'a, b and c'."""
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)


def sports() -> list[str]:
    return list(_metadata(SPORTS).get("sports") or [])


def indoor() -> list[str]:
    return list(_metadata(SPORTS).get("indoor") or [])


def outdoor() -> list[str]:
    return list(_metadata(SPORTS).get("outdoor") or [])


def location() -> str:
    """Where the sports area (every sport, but not the gym) is, e.g. "beside Block 3"; "" if not verified."""
    return str(_metadata(SPORTS).get("location") or "")


def gym_location() -> str:
    """Where the gym is: it is not in the sports area. E.g. "beside Block 1"; "" if not verified."""
    return str(_metadata(SPORTS).get("gym_location") or "")


def sports_sentence() -> str:
    """The SRU sentence on the sports facilities, then where the sports area and the gym are."""
    names = sports()
    if not names:
        return ""
    text = "The facilities include a wide range of indoor and outdoor sports such as " + listed(names) + "."
    if where := location():
        text += f" The sports area is **{where}**."
    if gym := gym_location():
        text += f" The gym is **{gym}**."
    return text


def canteen() -> str:
    return str(_metadata(FOOD).get("canteen") or "")


def canteen_details() -> dict:
    """The canteen's structured details: dishes, what it serves, and who can order until when. {} when expired."""
    return {k: v for k, v in _metadata(FOOD).items() if k in ("dishes", "serves", "order")}


def late_night() -> str:
    return str(_metadata(FOOD).get("late_night") or "")
