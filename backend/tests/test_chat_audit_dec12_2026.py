"""Fixes from the 12 Dec 2026 student chats: "will you recommend SRU?", ICAR typed as "I car", misspelled
agriculture, invented bank-loan tie-ups and PM-Vidyalaxmi, NBA/ICAR wording and placement years."""
import json
from pathlib import Path

import pytest

from app.sru_agent import dialogue, fact_service, fees, quick_facts, response_builder
from app.sru_agent.lingo import normalize

BACKEND = Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------- "will you recommend me to join SRU?"
@pytest.mark.parametrize("question", [
    "will u recommend me to join sru", "would you recommend SRU?", "should i join sru",
    "Should I take admission in SR University", "is sru worth joining", "is it worth joining sru",
    "is SRU a good choice", "is joining sru a good idea", "do you suggest sru", "sru worth it?",
])
def test_join_decision_is_detected(question):
    assert fact_service.is_join_decision(question)


@pytest.mark.parametrize("question", [
    "is sru good", "is mbbs available", "i want to join sru", "fee for cse", "recommend me a branch",
    "which branch should i choose", "why should i choose sru",
])
def test_other_questions_are_not_a_join_decision(question):
    assert not fact_service.is_join_decision(question)


def test_join_decision_gets_broad_verified_facts_and_a_direct_answer_note():
    facts = fact_service.retrieve("will u recommend me to join sru", k=6)
    aspects = {f.metadata["aspect"] for f in facts}
    assert len(facts) >= 3 and "placements" in aspects
    note = response_builder.situation_note("will u recommend me to join sru")
    assert note.startswith("THE STUDENT ASKS WHETHER YOU RECOMMEND JOINING SRU")
    assert "never refuse" in note and "'premier'" in note


def test_join_decision_gets_no_admission_push_note():
    assert response_builder._admission_hint_note("should i join sru") is None


# ----------------------------------------------------------------- ICAR
@pytest.mark.parametrize("message", ["ICAR accreditation for which course", "I car valla use enti",
                                     "iccar accreditation undha", "I.C.A.R approved?"])
def test_icar_is_recognised_however_it_is_typed(message):
    assert normalize.mentions_icar(message)


@pytest.mark.parametrize("message", ["can i car pool to campus", "I car parking available?"])
def test_a_car_question_is_not_icar(message):
    assert not normalize.mentions_icar(message)


def test_icar_note_names_the_accredited_school_and_programme_and_excludes_btech():
    note = response_builder.situation_note("ICAR accreditation is for btech cse ai or bsc agriculture?")
    assert "School of Agriculture" in note and "B.Sc. (Hons.) Agriculture" in note
    assert "16 March 2026" in note and "does NOT apply to any B.Tech programme" in note
    assert "Never say the accreditation is not for B.Sc. Agriculture" in note


def test_icar_is_not_answered_by_the_vehicle_rule_or_the_programme_menu():
    assert quick_facts.answer("I car valla use enti") is None
    assert dialogue.decide("I car valla use enti", {}, {}) is None


def test_icar_fact_says_school_and_bsc_agriculture():
    fact = next(f for f in fact_service.retrieve("ICAR accreditation", k=4)
                if f.fact_id == "fact.rankings.icar_accreditation")
    assert "B.Sc. (Hons.) Agriculture" in fact.statement and "NAEAB" in fact.statement


# ----------------------------------------------------------------- agriculture spelling
@pytest.mark.parametrize("text", ["bsc agreeculter", "school of agrisulture", "agricilture land"])
def test_misspelled_agriculture_is_bsc_agriculture(text):
    assert fees.find_program(text) == "bsc_agri"


@pytest.mark.parametrize("text", ["agreement", "agritech"])
def test_words_that_only_look_like_agriculture_are_not(text):
    assert fees.find_program(text) is None


def test_misspelled_agriculture_gets_an_english_gloss():
    assert "agriculture" in normalize.phrase_gloss("How many agreeculter courses available")


def test_agriculture_family_note_lists_the_fee_card_programmes():
    message = "How many agriculture courses are available"
    assert response_builder.is_agriculture_family_question(message)
    note = response_builder.agriculture_family_note(message)
    assert note and "B.Sc. (Hons.) Agriculture" in note and "MBA in Agri Business Management" in note


# ----------------------------------------------------------------- education loans and PM-Vidyalaxmi
@pytest.mark.parametrize("message", [
    "is bank loan available", "PM vidhya laxmi scheme details", "pm vidya lakshmi", "PM-Vidyalaxmi",
    "loans for btech?", "any tie ups with banks", "education loan without collateral",
])
def test_loan_questions_are_recognised(message):
    assert response_builder.is_loan_question(message)


@pytest.mark.parametrize("message", ["what is the fee", "eminent faculty", "bank near campus"])
def test_other_questions_are_not_loan_questions(message):
    assert not response_builder.is_loan_question(message)


@pytest.mark.parametrize("message", ["is bank loan available for btech", "PM vidhya laxmi scheme details",
                                     "do you have tie ups with banks for education loan"])
def test_loan_questions_get_the_pm_vidyalaxmi_fact(message):
    assert fact_service.detect_aspects(message) == ["loans"]
    picked = [f.fact_id for f in fact_service.retrieve(message, k=3)]
    assert "fact.finance.pm_vidyalaxmi" in picked and all(p.startswith("fact.finance.") for p in picked)


def test_pm_vidyalaxmi_fact_is_attributed_and_claims_no_bank_tie_up():
    data = json.loads((BACKEND / "app/sru_agent/knowledge_base/verified_facts.json").read_text())
    fact = next(f for f in data["facts"] if f["fact_id"] == "fact.finance.pm_vidyalaxmi")
    assert "6 November 2024" in fact["statement"] and "U-1318" in fact["statement"]
    assert "no verified loan tie-up with any bank" in fact["statement"]
    assert fact["metadata"]["sru_bank_tie_up_verified"] is False
    assert "PIB" in fact["source"]


def test_loan_note_forbids_invented_bank_tie_ups():
    from app.sru_agent import education_loans
    note = education_loans.turn_note("is there any loan facility with canara bank")
    assert note.startswith("EDUCATION LOAN / FINANCIAL ASSISTANCE QUESTION")
    assert "NO verified bank tie-up" in note and "never promise approval" in note
    assert "Canara Bank" in note and "no verified tie-up with it" in note


def test_loans_are_not_answered_by_a_canned_reply():
    assert quick_facts.answer("is there an education loan") is None


def test_loan_handbook_page_is_registered_and_names_no_partner_bank():
    from scripts.ingest_handbook_docs import HANDBOOK_DOCS
    assert any(d["file"] == "18_education_loans_pm_vidyalaxmi.md" for d in HANDBOOK_DOCS)
    text = (BACKEND / "data/handbook/18_education_loans_pm_vidyalaxmi.md").read_text()
    assert "SR University has no verified loan tie-up or partnership with any bank" in text and "U-1318" in text


def test_prompts_no_longer_claim_sbi_or_union_bank_support():
    for name in ("system.md", "rag.md"):
        text = (BACKEND / "prompts" / name).read_text()
        assert "State Bank of India" not in text and "Union Bank" not in text
        assert "on-campus banking support" not in text


# ----------------------------------------------------------------- NBA / ICAR wording and placement years
def test_prompts_name_nba_tier_one_as_a_programme_accreditation_for_five_branches():
    for name in ("system.md", "rag.md"):
        text = (BACKEND / "prompts" / name).read_text()
        assert "Tier-1 NBA" not in text and "ICAR Agriculture" not in text
        assert "NBA Tier-I" in text and "CSE, ECE, EEE, ME" in text


def test_placement_fact_gives_the_highest_package_by_year():
    data = json.loads((BACKEND / "app/sru_agent/knowledge_base/verified_facts.json").read_text())
    fact = next(f for f in data["facts"] if f["fact_id"] == "fact.placements.packages_and_averages")
    assert fact["metadata"]["highest_by_year"] == {"2024": 51.0, "2025": 46.38, "2026": 49.3}
    assert "₹51 LPA in 2024" in fact["statement"] and "₹49.30 LPA in 2026" in fact["statement"]
