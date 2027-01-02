"""Public widget turns from the December placement review, with no live model or student data."""
import pytest

from app.sru_agent import memory, placement_answers as answers, placement_brochure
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
    assert gap["cards"][0]["type"] == "counsellor_update" and gap["cards"][0]["missing"] == ["phone"]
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


@pytest.mark.parametrize("question", ["Placements", "Tell me about placement", "About placements at SRU",
                                      "How are SRU placements?", "Tell me about SRU placements and careers"])
async def test_overview_answers_first_and_accepts_the_actual_invitation(chat, question):
    first = await chat(question, phone=False)
    assert first["cards"][0]["view"] == "overview"
    assert "Accenture" in first["answer"] and "paid internships" in first["answer"]
    assert first["answer"].endswith("prepare for interviews?")
    assert all(term not in first["answer"].lower() for term in (
        "preferred branch", "engineering options", "students were placed", "offer count", "1,300", "3,500"))
    assert "Explore by branch" in first["suggestions"] and "CSE branch" not in first["suggestions"]
    accepted = await chat("Yes, please", phone=False)
    assert "CSSP" in accepted["answer"] and "Technical skills" in accepted["suggestions"]
    assert "RDBMS" in (await chat("Technical skills", source="button", phone=False))["answer"]
    assert chat.model.calls == 0


async def test_overview_branch_is_optional_and_previous_question_keeps_its_scope(chat):
    await chat("Tell me about placements at SRU", source="button", phone=False)
    choices = await chat("Explore by branch", source="button", phone=False)
    assert "CSE branch" in choices["suggestions"]
    result = await chat("CSE branch", source="button", phone=False)
    assert "60+ recruiters" in result["answer"] and "Microsoft" in result["answer"]
    assert "1,456" not in result["answer"]
    companies = await chat("Which companies?", phone=False)
    assert "PayPal" in companies["answer"] and "CSE" in companies["answer"]
    count = await chat("how many got placed?", phone=False)
    assert "914" in count["answer"] and "1,456" in count["answer"]
    switched = await chat("What about ECE?", phone=False)
    assert "323" in switched["answer"] and "373" in switched["answer"] and "CSE" not in switched["answer"]
    assert "₹5 LPA" in (await chat("What about the average?", phone=False))["answer"]
    assert chat.model.calls == 0


@pytest.mark.parametrize("question", ["How many students has been placed at CSE?", "How many CSE students got jobs?",
                                      "CSE placement count?", "How many placements were there in CSE?"])
async def test_cse_placed_count_never_converts_academic_rows_or_offers(chat, question):
    reply = await chat(question, phone=False)
    body = reply["answer"]
    assert "SR University hasn’t confirmed how many **CSE students were placed**" in body
    assert "class sizes" in body and "**914** in core CSE" in body and "**1,456** including specialisations" in body
    assert "60+ recruiters" in body and "PayPal" in body and "1,300" not in body
    assert all(str(n) not in body for n in [561, 665, 756, 1258])
    assert "p. 5" in reply["sources"][0]["title"]
    assert [c["type"] for c in reply["cards"]] == ["counsellor_update"]
    core = await chat("how many in CSE core?", phone=False)
    assert "914" in core["answer"] and "class size" in core["answer"] and "1,456" not in core["answer"]
    assert chat.model.calls == 0


def test_even_brochure_changes_cannot_turn_a_class_size_into_an_outcome(monkeypatch):
    table = placement_brochure._tables()["academic_profiles"]["btech_cse"]
    monkeypatch.setitem(table["rows"], "CSE", [123, 99, 100, 119])
    monkeypatch.setitem(table["rows"], "Total", [1789, 105, 111, 121])
    text = answers.read("How many students got placed in CSE?", {}).reply.text
    assert "123" in text and "1,789" in text and "can’t confirm" in text
    assert "914" not in text and "1,456" not in text
    for query in ("How many CSE students got placed at Microsoft?", "How many CSE students were placed in 2023?",
                  "How many CSE students placed above 10 LPA?", "How many CSE students placed vs ECE?"):
        assert answers.read(query, {}) is None


def assert_cse_summary(result):
    text = result["answer"]
    cse, sru = text.split("**Across SRU**")
    assert all(label in cse for label in (
        "CSE", "Kencha Bhavana", "2026 batch", "₹46.38 LPA", "Amazon",
        "₹1.10 lakh/month", "60+ recruiters", "Microsoft", "ServiceNow", "PayPal", "1,506 internships", "CS & AI"))
    assert all(label in sru for label in (
        "1,300+ job offers", "Highest package", "₹51 LPA", "Microsoft", "2024", "Latest high",
        "₹49.30 LPA", "ServiceNow", "2026", "include internships", "Engineering average", "₹8–10 LPA"))
    assert all(label not in cse for label in ("₹51 LPA", "₹49.30 LPA", "₹8–10 LPA", "1,300+"))
    assert all(label not in text for label in ("914", "1,456", "ECE", "Mechanical"))
    assert not result["cards"]
    assert {source["document_id"] for source in result["sources"]} == {
        placement_brochure._tables()["source"], answers.placements.PACKAGES, answers.placements._PRESENTATION}


@pytest.mark.parametrize("question", [
    "cse placements", "How are placements in CSE?", "BTech CSE placements",
    "CSE 2026 placements", "CSE placements 2026–27", "CSE placement details",
    "CSE placements and recruiters", "CSE higest package, latest highest package with avg package and recurers",
    "CSE highest package and latest highest package", "Latest highest package in CSE",
])
async def test_cse_summary_keeps_scope_on_the_first_answer_and_repeat(chat, question):
    first = await chat(question, phone=False)
    assert_cse_summary(first)
    assert "Branch recruiters" in first["suggestions"]
    second = await chat(question, phone=False)
    assert_cse_summary(second)
    assert "J.P. Morgan" in second["answer"] and "₹19.75 LPA" in second["answer"]
    assert "₹1.25 lakh per month at Microsoft" in second["answer"]
    assert chat.model.calls == 0


@pytest.mark.parametrize("selection", ["CSE", "CSE branch"])
async def test_branch_picker_yes_and_stream_switch(chat, selection):
    await memory.update_profile(chat.sid, name="Asha")
    await chat("Placements", phone=False)
    await chat("Explore by branch", source="button", phone=False)
    result = await chat(selection, source="button" if selection.endswith("branch") else "typed", phone=False)
    assert_cse_summary(result)
    detail = await chat("Yes please", phone=False)
    assert all(name in detail["answer"] for name in ("RealPage", "Tech Mahindra", "TCS", "Deloitte", "BNP Paribas"))
    assert "LPA" not in detail["answer"]
    switched = await chat("What about ECE?", phone=False)
    assert all(v in switched["answer"] for v in ("Mandala Harshini", "₹14.5 LPA", "₹5 LPA", "40+ recruiters"))
    assert "CSE" not in switched["answer"] and "Amazon" not in switched["answer"]
    second = await chat("Branch recruiters", source="button", phone=False)
    assert "Tata Technologies" in second["answer"] and "Oasis Automation Technologies" in second["answer"]
    assert "PayPal" not in second["answer"] and chat.model.calls == 0


async def test_selected_placement_branch_summary_and_specific_statistics(chat):
    await chat("CSE placements", phone=False)
    assert_cse_summary(await chat("Placements", phone=False))
    result = await chat("CSE highest package", phone=False)
    assert "individual" in result["answer"] and "₹46.38 LPA" in result["answer"]
    assert "₹51" not in result["answer"] and "₹49.30" not in result["answer"]
    result = await chat("CSE average package", phone=False)
    assert "CSE" in result["answer"] and "LPA" not in result["answer"]
    assert result["cards"][0]["type"] == "counsellor_update"
    assert chat.model.calls == 0


@pytest.mark.parametrize("branch,expected", [
    ("Mechanical", ["₹6 LPA", "₹4 LPA", "153 internships", "29+ recruiters", "Blue Star"]),
    ("EEE", ["₹12 LPA", "₹4 LPA", "125 internships", "29+ recruiters", "Toshiba"]),
    ("Civil", ["₹6 LPA", "101 internships", "29+ recruiters", "Sobha"]),
    ("MBA", ["School of Business", "₹14 LPA", "₹5 LPA", "MBA and BBA together", "124 internships"]),
    ("BBA", ["School of Business", "₹14 LPA", "₹5 LPA", "MBA and BBA together", "155 internships"]),
    ("B.Sc. Agriculture", ["148 internships", "Coromandel", "VNR Seed"]),
    ("MCA", ["no separate MCA package figures or recruiter list"]),
    ("M.Tech CSE", ["no separate M.Tech package figures or recruiter list"]),
])
async def test_other_streams_do_not_inherit_cse_examples(chat, branch, expected):
    result = await chat(branch + " placements", phone=False)
    assert all(word in result["answer"] for word in expected)
    assert all(word not in result["answer"] for word in ("Kencha", "60+ recruiters", "1,506", "₹8–10 LPA"))
    assert result["sources"] and not result["cards"] and chat.model.calls == 0


def test_record_and_latest_are_read_independently_and_missing_results_are_omitted(monkeypatch):
    data = answers.placements.fact_service.get_fact(answers.placements.PACKAGES).metadata
    monkeypatch.setitem(data, "superstars", [
        {"year": "2027", "company": "Example Co", "package_lpa": 48},
        *reversed(data["superstars"])])
    monkeypatch.setitem(data, "average_lpa_max", 9.25)
    reply = answers.read("CSE placements", {}).reply
    assert "₹51 LPA" in reply.text and "₹48 LPA" in reply.text and "₹49.30 LPA" not in reply.text
    assert "₹8–9.25 LPA" in reply.text
    monkeypatch.setattr(answers.placements.fact_service, "retrieve", lambda *a, **k: [])
    reply = answers.read("CSE placements", {}).reply
    assert "60+ recruiters" in reply.text and "Across SRU" not in reply.text
    assert all(s["document_id"] != answers.placements.PACKAGES for s in reply.sources)


def test_placement_contacts_and_specific_questions():
    contact = answers.read("How do I contact the placement cell?", {}).reply
    assert "director.placements@sru.edu.in" in contact.text and "8520" not in contact.text
    assert "Creative" in answers.read("Civil recruiters", {}).reply.text
    assert "Zen Technologies" in answers.read("Mechanical recruiters", {}).reply.text
    for q in ("CSE fees and placements", "CSE highest package at Amazon", "CSE placements for 2024",
              "CSE vs MBA placements", "CSE highest and average packages in 2030"):
        assert answers.read(q, {}) is None
