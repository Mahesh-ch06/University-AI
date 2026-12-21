"""Fixed answers and the home page state only facts the sources confirm (13 Dec 2026 knowledge audit).

Handbook 09 says the current NAAC grade is not confirmed, and handbooks 09, 10 and 12 give 150+ recruiters.
The 'About SRU' and 'Why choose SRU' fixed answers and the widget's home page used to say "NAAC 'A'" and
"250+ recruiters" (AGENTS.md rules 5 and 22).
"""
import re
from pathlib import Path

from app.sru_agent import agent

ROOT = Path(__file__).resolve().parents[2]
NAAC_GRADE = re.compile(r"NAAC\s*['‘’]?A['‘’]?(\s*grade)?", re.IGNORECASE)


def test_fixed_about_and_why_answers_claim_no_naac_grade():
    for text in (agent._ABOUT_SRU_TEXT, agent._WHY_CHOOSE_SRU_TEXT):
        assert not NAAC_GRADE.search(text)
        assert "NBA Tier-I" in text and "programme accreditation" in text


def test_recruiter_count_matches_the_handbook():
    assert "150+ recruiters" in agent._ABOUT_SRU_TEXT
    assert "250+" not in agent._ABOUT_SRU_TEXT
    handbook = (ROOT / "backend/data/handbook/09_verified_sru_facts.md").read_text()
    assert "150+ recruiters" in handbook


def test_home_page_claims_no_naac_grade():
    """The full-page chat (docs/112) replaced the landing page and its stats strip. The page still claims no NAAC
    grade, and if "NBA Tier-I" is shown again it must be called a programme accreditation, never a university tier
    (AGENTS.md rule 22)."""
    page = (ROOT / "frontend/src/pages/ChatPage.tsx").read_text()
    assert not NAAC_GRADE.search(page)
    if "NBA Tier-I" in page:
        assert "programme accreditation" in page


def test_handbook_still_says_the_naac_grade_is_unconfirmed():
    handbook = (ROOT / "backend/data/handbook/09_verified_sru_facts.md").read_text()
    assert "The current NAAC grade is not confirmed in these sources." in handbook


def test_placement_card_shows_the_sourced_recruiter_count():
    """'80+' in the sources is international collaborations, not recruiting MNCs; the recruiter count is 150+."""
    from app.sru_agent import campus_guide
    card = campus_guide.read("Placement overview", {}).card
    assert card["highlights"]["recruiters"] == "150+"
    widget = (ROOT / "frontend/src/components/CampusGuide.tsx").read_text()
    assert "data.recruiters" in widget
    assert "80+" not in widget and "150+" not in widget
