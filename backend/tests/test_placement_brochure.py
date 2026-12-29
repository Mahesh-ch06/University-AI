"""Check the evidence available to Buddy, including branch changes and ambiguous score columns."""
import re
import uuid

import pytest

from app.sru_agent import agent, campus_guide, fees, knowledge, placement_brochure, placements
from app.sru_agent.response_builder import answer_citations
from .test_v417_model_first import Recorder, _text


@pytest.mark.parametrize(("question", "page", "expected"), [
    ("How many CSE recruiters?", 5, ("60+", "PayPal")),
    ("Which companies hire ECE students?", 6, ("40+", "Tata Technologies")),
    ("Which companies recruit from EEE?", 6, ("29+", "Toshiba")),
    ("Which companies come for eee on campus?", 6, ("29+", "Toshiba")),
    ("Which companies recruit ECE students in the brochure?", 6, ("40+", "Tata Technologies")),
    ("ME recruiters", 7, ("29+", "Hyundai Mobis")),
    ("Civil Engineering placements", 7, ("29+", "Larsen & Toubro")),
    ("Who recruits BBA graduates?", 8, ("combined MBA and BBA", "HDFC Bank")),
    ("MBA recruiters", 8, ("combined MBA and BBA", "Muthoot Finance")),
    ("B.Sc Agriculture companies", 8, ("Coromandel", "Syngenta")),
    ("Who hires MCA students?", 5, ("no separate recruiter list", "MCA")),
    ("M.Tech CSE recruiters", 5, ("no separate recruiter list", "M.Tech")),
    ("Which logos are on the placement brochure?", 3, ("A logo alone", "ICRISAT")),
])
def test_scoped_recruitment_evidence(question, page, expected):
    assert campus_guide.read(question, {}) is None
    result = campus_guide.study_evidence(question, "btech_cse", "")
    assert all(word in result for word in expected)
    assert f"page {page}" in result and "SRU_PLACEMENTS 2026-2027.pdf | id: P" in result
    assert "throughout" not in result
    if page == 8 or "MCA" in question or "M.Tech" in question:
        assert "60+ recruiters" not in result


def test_recruiter_follow_up_keeps_the_request_and_switches_branch():
    previous = "Which companies recruit CSE students?"
    answer = campus_guide.study_evidence("And EEE?", "btech_cse", previous)
    assert "Toshiba" in answer and "PayPal" not in answer
    assert not campus_guide.study_evidence("MCA hostel?", "btech_cse", previous)
    assert not campus_guide.study_evidence("ECE fees", "btech_cse", previous)
    assert not campus_guide.study_evidence("ECE?", "btech_cse", "What is the highest package?")
    assert "Toshiba" in campus_guide.study_evidence("Which companies visit for my branch?", "btech_eee", "")
    result = campus_guide.study_evidence("Compare CSE and ECE recruiters", None, "")
    assert "60+ recruiters" in result and "40+ recruiters" in result
    assert not campus_guide.study_evidence("How many recruiters?", "btech_cse", "")
    assert not campus_guide.study_evidence("How many placements were there in CSE?", None, "")
    assert not campus_guide.study_evidence("Is 70% throughout mandatory for CSE placements?", None, "")
    assert campus_guide.read("Campus recruiters", {}).card["groups"] == campus_guide.recruiter_groups()


def test_score_columns_keep_the_original_scope_and_labels():
    rows = placement_brochure._tables()["academic_profiles"]
    assert len(rows) == 10
    cse = rows["btech_cse"]["rows"]
    sums = [sum(col) for col in zip(*(v for k, v in cse.items() if k != "Total"), strict=True)]
    assert sums == cse["Total"] == [1456, 946, 1114, 1258]
    assert rows["btech_ece"]["rows"]["AI & ML"] == [32, 12, 17, 23]
    assert rows["mca"]["columns"] == rows["mba"]["columns"]
    assert rows["mca"]["columns"][2] == "60%, 60%, 55%"
    assert rows["bba"]["columns"][2] == "60%, 60%, 65%"
    assert rows["bsc_agri"]["columns"][2] == "65%"
    for key, table in rows.items():
        assert all(len(row) == len(table["columns"]) == 4 for row in table["rows"].values())
        result = placement_brochure.evidence(f"Academic profile of {fees.short_name(key)}", None, "")
        assert "overlapping score groups" in result and "cannot be added" in result
        assert " | ".join(table["columns"]) in result


@pytest.mark.parametrize("question", [
    "How many CSE students got offers?", "MCA placement rate", "CSE highest package",
    "Am I eligible for ECE admission with 60% throughout?", "How many MBA students were placed?",
    "How many agriculture students are placed according to the brochure?", "ECE placement percentage",
    "How many CSE students have been hired with 70% throughout?", "Technical skills", "CSE fee",
])
def test_profiles_never_supply_hiring_results_or_admission_rules(question):
    assert "Total No. of Students" not in campus_guide.study_evidence(question, "btech_cse", "")


def test_training_skills_are_distinct_from_the_mca_curriculum():
    skills = campus_guide.study_evidence("Corporate skills", "mca", "CSSP")
    assert "game-based aptitude" in skills and "verbal ability" in skills and "MCA R23" in skills
    assert "hackathons" not in skills
    technical = campus_guide.study_evidence("technical skills", "mca", "Corporate skills")
    assert "RDBMS" in technical and "hackathons" in technical and "MCA R23" in technical
    assert "game-based aptitude" not in technical
    assert "work well with others" in campus_guide.study_evidence("soft skills", "mba", "")
    assert "game-based aptitude" in campus_guide.study_evidence("MCA placement training", "mca", "")


@pytest.mark.parametrize(("question", "terms"), [
    ("SRiX jobs created", ["740+ jobs", "₹105 crore+", "₹16 crore+", "registered"]),
    ("Microsoft AI and ML Centre of Excellence", ["Microsoft", "collaboration"]),
    ("School of Agriculture faculty and labs", ["19 School", "16 with PhDs", "soil science", "Mohana"]),
    ("IBAP", ["3+2", "UMass Lowell", "Finance or Business Analytics"]),
    ("MTech in CSE a masters?", ["two-year", "Power Electronics", "Data Science"]),
    ("PhD Chancellor Fellowship", ["own application form", "full-time", "55%", "9618027788"]),
])
def test_indexed_topics_from_the_two_uploads(question, terms):
    assert any(p["source"].startswith(("21_", "22_")) and all(t in p["text"] for t in terms)
               for p in knowledge.search(question)), question


@pytest.mark.parametrize(("question", "needle"), [
    ("Which companies hire ECE students?", "Tata Technologies"),
    ("How many CSE students have 70% throughout?", "914 | 561 | 665 | 756"),
    ("What technical skills does CSSP teach?", "hackathons"),
    ("MCA corporate skills", "game-based aptitude"),
    ("MCA placement preparation", "game-based aptitude"),
    ("Which companies come for eee on campus?", "Toshiba"),
])
async def test_brochure_reaches_the_chat_model_without_an_overview(question, needle):
    model = Recorder([_text("Please check the brochure for the relevant year.")])
    events = [event async for event in agent.run_agent(question, uuid.uuid4().hex, "chat",
                                                       source="typed", client=model)]
    assert events[-1]["type"] == "done"
    assert model.prompts and needle in model.prompts[0]
    assert not any(card.get("topic") == "placements" for card in events[-1]["cards"])


def test_poster_retains_verified_packages_and_internship_note():
    data = placements.highlights("overview")
    assert data["includes_internships"] and data["offers"] == "1,300+"
    assert [(row["company"], row["package"]) for row in data["years"]] == [
        ("ServiceNow", "₹49.30 LPA"), ("Amazon", "₹46.38 LPA"), ("Microsoft", "₹51 LPA")]


def test_two_departments_on_the_same_page_have_distinct_citations():
    passages = campus_guide.study_evidence("Compare ECE and EEE recruiters", None, "")
    ece, eee = re.findall(r"id: (P\w+)\]", passages)
    result = answer_citations(
        f"SRU lists 40+ recruiters for ECE [{ece}]. SRU lists 29+ recruiters for EEE [{eee}].", [], passages)
    assert not result["contradicted"]
    assert len(result["sources"]) == 2
    assert "ECE" in result["sources"][0]["title"] and "EEE" in result["sources"][1]["title"]
    assert all("2026–27" in ref["title"] and "page 6" in ref["title"] for ref in result["sources"])


@pytest.mark.parametrize("join", ["and", "&"])
def test_full_eee_name_is_one_department(join):
    question = f"Which companies recruit Electrical {join} Electronics Engineering students?"
    result = campus_guide.study_evidence(question, None, "")
    assert "Toshiba" in result and "Tata Technologies" not in result
    assert not campus_guide.study_evidence("Which companies recruited ECE students in 2023?", None, "")


def test_ai_ml_rows_belong_to_different_departments():
    question = "How many AI and ML students had 70% throughout?"
    combined = campus_guide.study_evidence(question, None, "")
    assert "446 | 326" in combined and "32 | 12" in combined
    ece = campus_guide.study_evidence(question, "btech_ece", "")
    assert "32 | 12" in ece and "446 | 326" not in ece
    assert "32 | 12" not in campus_guide.study_evidence("CSE AI & ML academic profile", "btech_ece", "")
