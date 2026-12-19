"""Public widget turns from the December placement review, with no live model or student data."""
import pytest

from app.sru_agent import placement_answers as answers, placement_brochure
from tests.test_applicant_context import chat  # noqa: F401


async def test_catalogue_and_mechanical_journey(chat):
    menu = await chat("Explore UG & PG programmes", source="button", phone=False)
    assert "2027-28" in menu["answer"] and menu["cards"][0]["type"] == "counsellor_choice"
    assert "superseded" not in str(menu)
    await chat("Tell me about placements at SRU", phone=False)
    branch = await chat("Mechanical branch", source="button", phone=False)
    assert "₹4 LPA" in branch["answer"] and "Internships" in branch["suggestions"]
    internships = await chat("Internships", source="button", phone=False)
    assert "153 internships" in internships["answer"] and "Branch recruiters" in internships["suggestions"]
    full = await chat("full placement", phone=False)
    assert all(v in full["answer"] for v in ("Mechanical", "48 students", "17 | 27 | 34", "29+", "Hyundai Mobis"))
    assert not full["cards"] and len(full["sources"]) == 2
    highest = await chat("what is the highest package", phone=False)
    assert "₹6 LPA" in highest["answer"] and "Mechanical" in highest["answer"] and "₹51" not in highest["answer"]
    assert chat.model.calls == 0


async def test_incomplete_concession_answer_keeps_the_form(chat):
    await chat("Special consideration", source="button")
    before = (await chat.state())["fee_eval"]
    result = await chat("w")
    assert result["cards"][0]["type"] == "get_special_concessions"
    assert len(result["cards"]) == 1 and "₹" not in result["answer"] and "category" in result["answer"]
    assert (await chat.state())["fee_eval"] == before
    assert chat.model.calls == 0


async def test_followup_scope_and_unconfirmed_hires(chat):
    await chat("Tell me about placements at SRU", phone=False)
    await chat("Mechanical branch", phone=False)
    for key, word in (("Mechanical Engineering", "Blue Star"), ("B.Sc. Agriculture", "Coromandel"), ("ECE", "Tata Technologies")):
        result = await chat("who are theRecruiters for " + key, phone=False)
        assert word in result["answer"] and not result["cards"]
    profile = await chat(answers.PROFILE, source="button", phone=False)
    assert "VLSI" in profile["answer"] and "323" in profile["answer"]
    gap = await chat("Total No. of Students placed in B.Sc. Agriculture in 2026-2027", phone=False)
    assert "distinct students placed" in gap["answer"] and "85" not in gap["answer"]
    assert gap["cards"][0]["type"] == "counsellor_update" and gap["cards"][0]["missing"] == ["name", "phone"]
    assert "email" not in gap["answer"].lower() and chat.model.calls == 0


async def test_choose_aiml_without_conflating_streams(chat):
    result = await chat("AI & ML placment details of 2026-2027", phone=False)
    assert {"CSE AI & ML placements", "ECE AI & ML placements"} <= set(result["suggestions"])
    cse = await chat("B.Tech CSE AIML", phone=False)
    assert "446 students" in cse["answer"] and "326 | 374 | 418" in cse["answer"]
    ece = await chat("ECE AI & ML placements", source="button", phone=False)
    assert "32 students" in ece["answer"] and "12 | 17 | 23" in ece["answer"]
    high = await chat("what is the highest package of 2026-2027", phone=False)
    assert "49.30 LPA" in high["answer"] and "2027 graduating batch" in high["answer"]
    assert chat.model.calls == 0


async def test_tbi_and_cssp_continue_without_a_mobile_or_generation(chat):
    for question, match in [
        ("TBI", "incubator"), ("How many startups there in sru", "171"), ("how much fund raised", "₹105 crore+"),
        ("how much fund raised by startups", "₹16 crore+"), ("how many number of women entrepreneurs in srix", "37"),
        ("SRiX jobs and internships", "740+"), ("CSSP", "Centre for Student Services"),
        ("what cssp manily focuses on", "aptitude"), ("what Technical Skills will it provide", "RDBMS"),
        ("Corporate Skills", "logical reasoning"), ("Soft skills", "communicating"),
        ("Bridging Classrooms with Boardrooms OUTPERFORM of sru", "ICRISAT"),
    ]:
        result = await chat(question, phone=False)
        assert match in result["answer"] and not result["cards"], question
        assert result["sources"] and result["suggestions"]
    assert chat.model.calls == 0


def test_groups_and_columns_are_computed_from_the_tables():
    result = answers.read("placement results for all streams", {})
    assert "2,530 student entries" in result.reply.text and "1,456" in result.reply.text and "373" in result.reply.text
    for key, table in placement_brochure._tables()["academic_profiles"].items():
        reply = answers.read(answers.PROFILE, {"active_topic": "placements", "placement_program": key}).reply
        assert all(c in reply.text for c in table["columns"][1:])
        for label, row in table["rows"].items():
            assert label in reply.text and " | ".join(f"{n:,}" for n in row) in reply.text
        assert "overlap" in reply.text and "placement rate" in reply.text


@pytest.mark.parametrize("question", [
    "CSE placements for 2024", "Compare Civil and CSE recruiters", "CSE eligibility with 60% throughout",
    "CSE fees and placements", "Tell me the scholarship amount for MBA", "Is placement guaranteed for Mechanical?",
    "Which recruiters visited EEE in 2025?", "How many job offers for CSE?", "Is CSE placement training compulsory?",
    "Can I apply to SRiX for funding?", "I got 70% in Intermediate", "What are the CSE hostel charges?",
])
def test_no_shortcuts_for_other_questions(question):
    assert answers.read(question, {"active_topic": "placements", "active_program": "btech_eee"}) is None


async def test_repeated_curriculum_questions_keep_the_same_scope(chat):
    for question in ("ME (Robotics and Automation)", "B.Tech. - ME (Robotics and Automation) course details"):
        response = await chat(question, phone=False)
        assert "B.Tech Mechanical Engineering" in response["answer"] and "M.Tech" not in response["answer"]
    for question in ("Do design students need drawing skills before joining?", "MA English eligibility",
                     "Do design students need drawing skills before joining?",
                     "aretheadmissionsstartedfforthechemicalenggeringbrance"):
        result = await chat(question, phone=False)
        assert result["cards"][0]["type"] == "counsellor_update"
        assert "official" not in result["answer"].lower()
    assert chat.model.calls == 0


async def test_overall_recruiter_total_and_branch_list_have_different_scopes(chat):
    await chat("Tell me about placements at SRU", phone=False)
    await chat("Mechanical branch", source="button", phone=False)
    total = await chat("How many recruiters?", phone=False)
    assert "150+ recruiters" in total["answer"] and "across the university" in total["answer"]
    branch = await chat("Branch recruiters", source="button", phone=False)
    assert "29+ recruiters" in branch["answer"] and "Hyundai Mobis" in branch["answer"]
    assert "150+" not in branch["answer"] and chat.model.calls == 0


def test_student_count_and_named_full_report():
    profile = answers.read("How many students are there in Mechanical?", {})
    assert "48 | 17 | 27 | 34" in profile.reply.text
    report = answers.read("Full placement details for Mechanical Engineering", {})
    assert "48 students" in report.reply.text and "Hyundai Mobis" in report.reply.text
