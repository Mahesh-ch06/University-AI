"""docs/93: the International Engineering Programme (IEP) from the 2026 brochure (12 Dec 2026).

Handbook page 17 and fact.international.iep hold the brochure's facts; the fee at SR University comes from the
2027-28 fee card (fee_policy_2027_28.json, btech_iep). These tests keep the three in step and keep what the brochure
does not state (US fees, visa, English tests, transfer GPA) marked as unverified.
"""
import json
import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
HANDBOOK = (BACKEND / "data/handbook/17_international_engineering_programme_iep_2026.md").read_text()
FACTS = json.loads((BACKEND / "app/sru_agent/knowledge_base/verified_facts.json").read_text())["facts"]
IEP = next(f for f in FACTS if f["fact_id"] == "fact.international.iep")
POLICY = json.loads((BACKEND / "app/sru_agent/fee_policy_2027_28.json").read_text())["programs"]["btech_iep"]


def test_the_iep_page_is_registered_for_both_indexes():
    from scripts.ingest_handbook_docs import HANDBOOK_DOCS
    row = next(d for d in HANDBOOK_DOCS if d["file"] == "17_international_engineering_programme_iep_2026.md")
    assert row["title"] and row["effective_date"]


def test_pathways_courses_and_partners_match_the_brochure():
    for text in (HANDBOOK, IEP["statement"]):
        assert "3+1" in text and "2+2" in text
        assert "Computer Science" in text and "Electronics & Communication" in text
    for uni in ("UMass Lowell", "University of Missouri", "University of Central Missouri", "Saint Louis University",
                "University of New Haven"):
        assert uni in HANDBOOK and uni in IEP["statement"]


def test_the_sru_fee_is_the_fee_cards():
    tuition, step = POLICY["tuition_per_year"], POLICY["yearly_increase"]
    assert (tuition, step) == (340000, 10000)
    for text in (HANDBOOK, IEP["statement"]):
        assert "₹3,40,000" in text and "₹10,000" in text
    # the scholarship examples on the page are the fee card's tuition less the merit percentage
    assert "30% scholarship:\n  ₹2,38,000" in HANDBOOK or "30% scholarship: ₹2,38,000" in HANDBOOK
    assert round(tuition * 0.7) == 238000 and round(tuition * 0.6) == 204000 and "₹2,04,000" in HANDBOOK


def test_what_the_brochure_does_not_state_is_left_unverified():
    assert "not verified" in HANDBOOK and "could not be verified" in HANDBOOK
    for topic in ("visa", "TOEFL", "CGPA", "living costs"):
        assert topic in HANDBOOK
    assert "fees in the USA are not stated" in IEP["statement"]
    # no US tuition figure in dollars was invented
    assert not re.search(r"\$\s?\d|USD\s?\d", HANDBOOK + IEP["statement"])


def test_brochure_claims_are_attributed_not_asserted():
    assert "the university's own claims" in HANDBOOK and "The brochure says" in HANDBOOK
    assert "91st all-India rank in the Engineering category" in HANDBOOK
