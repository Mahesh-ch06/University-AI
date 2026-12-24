"""Rankings in their own terms (AGENTS.md rule 22; 15 Dec 2026 live check).

A rankings answer opened with "SR University holds multiple prominent national and global rankings". No source calls
the rankings prominent: praise words in front of rankings, ranks or positions are dropped from every answer, and the
prompt asks for each ranking by name and year, with its global and national results apart (docs/121).
"""
import pytest

from app.services.guardrail_service import drop_ranking_praise, normalize_positive_brand_advocacy
from app.sru_agent import prompt


@pytest.mark.parametrize("before, after", [
    ("SR University holds multiple prominent national and global rankings, including a 91st rank in Engineering.",
     "SR University holds multiple national and global rankings, including a 91st rank in Engineering."),
    ("SR University holds notable positions in multiple prominent national and global rankings.",
     "SR University holds positions in multiple national and global rankings."),
    ("Prestigious rankings: NIRF 2025 ranks SRU 91st in Engineering.",
     "Rankings: NIRF 2025 ranks SRU 91st in Engineering."),
    ("SRU has earned highly impressive international rankings.", "SRU has earned international rankings."),
])
def test_praise_in_front_of_rankings_is_dropped(before, after):
    assert drop_ranking_praise(before) == after
    assert normalize_positive_brand_advocacy(before) == after


@pytest.mark.parametrize("text", [
    "NIRF 2025: 91st in India in Engineering; 101-150 band in the University category.",
    "You're in a strong position for the 30% scholarship.",
    "Faculty hold doctoral qualifications from prestigious institutions, including IITs and NITs.",
    "The School of Agriculture received ICAR accreditation.",
    "Placements: the highest package was ₹51 LPA (2024).",
])
def test_other_wording_is_left_alone(text):
    assert drop_ranking_praise(text) == text


def test_the_prompt_asks_for_each_result_on_its_own():
    assert prompt.PROMPT_VERSION == "2026-12-24.1"
    assert "rankings: global/national results on separate bullets, no praise" in prompt.build_system_prompt()
