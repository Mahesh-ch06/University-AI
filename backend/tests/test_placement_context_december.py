"""Synthetic student questions. No external model or callback."""
import pytest
from app.sru_agent import placement_answers, placements
from tests.test_applicant_context import chat  # noqa: F401


@pytest.mark.parametrize("branch", ["CSE", "MBA"])
async def test_public_brochure_overrides_earlier_branch(chat, branch):
    await chat(f"{branch} placements", phone=False)
    result = await chat("Placement highlights of SR University for 2026–27?", phone=False)
    assert result["cards"][0]["view"] == "overview"
    assert result["cards"][0]["highlights"]["includes_internships"]
    assert "academic group" not in result["answer"] and chat.model.calls == 0
    assert branch not in result["answer"]
    again = await chat("Overview of SR University's placement performance", phone=False)
    assert again["cards"][0]["view"] == "overview"
    assert branch not in again["answer"]
    assert placements.overview(f"{branch} highlights for placements in 2026–27") is None


async def test_placement_percentage_never_decides_admissions_or_cgpa(chat):
    result = await chat("I have 73% in academics. Can I attend campus placements?", phone=False)
    assert "official CGPA" in result["answer"] and "no active backlogs" in result["answer"]
    assert not result["cards"] and "Intermediate" not in result["answer"]
    assert not (await chat.state()).get("applicant_details", {}).get("percent")
    low = await chat("My CGPA is low. How can I improve my placement chances?", phone=False)
    assert "mock interviews" in low["answer"] and chat.model.calls == 0


async def test_combined_course_question_distinguishes_admission_from_drive(chat):
    result = await chat("BCA course details, eligibility criteria and placements", phone=False)
    assert all(word in result["answer"] for word in ("BCA", "10+2", "50%", "CSSP", "databases"))
    assert "CGPA" not in result["answer"] and not result["cards"] and chat.model.calls == 0


async def test_student_table_continuation_does_not_claim_hires(chat):
    await chat("CSE total students", phone=False)
    row = await chat("Cybersecurity (CSE table)", phone=False)
    assert "40 | 25 | 31 | 35" in row["answer"] and "914" not in row["answer"]
    result = await chat("How many CSE students are listed in the placement statistics?", phone=False)
    assert "1,456" in result["answer"] and "academic counts" in result["answer"]
    assert not placement_answers.read("How many CSE students listed in the table got jobs at Amazon?", {})


@pytest.mark.parametrize("q,term", [
    ("How many companies recruit students from SR University?", "150+"),
    ("How many total job offers have been received by SR University students?", "1,300+"),
    ("What is the highest salary package offered to an SR University student?", "Microsoft"),
    ("Which company offered the highest package?", "internship"),
])
def test_public_stat_is_specific(q, term):
    assert term in placements.single_stat(q, "placements", structured=True)
    assert placements.single_stat(q + " for Civil", "placements", structured=True) is None


async def test_training_followups_stay_on_topic(chat):
    await chat("Center for Student Services and Placements (CSSP)", phone=False)
    answer = await chat("Primary objective of CSSP", phone=False)
    assert all(word in answer["answer"] for word in ("soft skills", "technical skills", "corporate"))
    assert "Python" in (await chat("Which programming languages are covered in technical training?", phone=False))["answer"]
    assert chat.model.calls == 0


async def test_catalogue_count_is_per_branch_and_excludes_iep(chat):
    from app.sru_agent import fees
    result = await chat("How many B.Tech specializations are available?", phone=False)
    total = sum(len(fees.specialisations(key)) for key in fees.load_data()["programs"]
                if key.startswith("btech_") and key != "btech_iep")
    assert f"{total} specialisation options" in result["answer"]
    assert "once in each" in result["answer"] and chat.model.calls == 0


@pytest.mark.parametrize("question", [
    "Is 65% enough for placements?",
    "Can I get placed with 65%?",
    "Can I apply for campus drives with 65%?",
    "I have 65% in B.Tech. Can I apply for campus hiring?",
    "I have 65% in B.Tech CSE Quantum AI. Am I eligible for campus drives?",
])
async def test_placement_percentage_does_not_seed_future_admission(chat, question):
    from app.sru_agent import memory
    reply = await chat(question, phone=False)
    assert "official CGPA" in reply["answer"] and not reply["cards"]
    assert not (await memory.get_profile(chat.sid)).get("percent")
    assert not ((await chat.state()).get("applicant_details") or {}).get("percent")


@pytest.mark.parametrize("question", [
    "A recruiter has a 65% cutoff for this drive. What about past arrears?",
    "My CGPA is 7.5. What is the placement registration process?",
    "I got 650/1000. Which recruiters consider this?",
    "My CRT attendance is 67%. How do I register for the campus drive?",
    "A recruiter has a 65% cutoff. What are the fees?",
    "My CRT attendance is 65%. What are the scholarship options?",
    "I got 650 marks in the recruitment test",
    "I got 680 marks in my campus drive. Can I apply for a scholarship?",
    "I have 65% in B.Tech. Can I get a job at SRU?",
])
async def test_even_fallback_cannot_overwrite_prior_school_result(chat, question):
    from app.sru_agent import agent, memory, fee_intake
    saved = dict(percent=84, raw_marks=840, max_marks=1000, degree_percent=73)
    await memory.update_profile(chat.sid, **saved)
    assert not (saved.keys() | {"needs_marks_confirmation", "cgpa"}) & fee_intake.parse_details(question).keys()
    after = await agent._sync_marks(question, chat.sid, "chat", saved.copy(), {"active_program": "mca"})
    assert after == saved
    stored = await memory.get_profile(chat.sid)
    assert {k: stored.get(k) for k in saved} == saved


@pytest.mark.parametrize("question", [
    "The recruiter requires 70% but I scored 85.5% in Class 12 CBSE.",
    "I scored 85.5% in 12th CBSE, but my CRT attendance is 65%.",
    "My CRT attendance is 75% and I got 855/1000 in Intermediate.",
])
def test_mixed_scores_belong_to_their_own_question(question):
    from app.sru_agent import fee_intake
    assert fee_intake.parse_details(question)["percent"] == 85.5


async def test_crt_attendance_and_cgpa_are_both_answered(chat):
    for text in ("What CRT attendance and CGPA do I need for campus placements?",
                 "Campus placements ki CRT attendance entha undali, CGPA entha undali?"):
        reply = await chat(text, phone=False)
        assert "90% CRT" in reply["answer"] and "6.0 CGPA" in reply["answer"].replace("*", ""), text
    assert "CGPA" not in (await chat("CRT attendance", phone=False))["answer"]


async def test_crt_and_classroom_attendance_are_different(chat):
    reply = await chat("My CRT attendance is 67%. How do I register for the campus drive?")
    assert "90% CRT" in reply["answer"] and "75%" not in reply["answer"]
    assert reply["sources"]


async def test_actual_school_percentage_still_drives_scholarship(chat):
    from app.sru_agent import memory
    answer = await chat("I got 65% in 12th CBSE, what scholarship do I get for B.Tech CSE?")
    assert (await memory.get_profile(chat.sid))["percent"] == 65
    assert "15%" in answer["answer"]


@pytest.mark.parametrize("suffix", ["", " at SRU", " at SR University"])
async def test_highest_company_answer_without_prior_topic(chat, suffix):
    answer = await chat(f"Which company offered the highest package{suffix}?", phone=False)
    assert all(w in answer["answer"] for w in ("Microsoft", "2024", "₹51 LPA", "internship"))
    assert not answer["cards"] and chat.model.calls == 0
    assert placements.single_stat(f"Which company offered the highest package{suffix} for Civil?",
                                  "placements", structured=True) is None


@pytest.mark.parametrize("question, value", [
    ("How many total job offers have been received by SR University students?", "1,300+"),
    ("How many companies recruit students from SR University?", "150+"),
    ("Which company offered the highest package at SRU?", "Microsoft"),
    ("Which company offered the highest salary package at SR University?", "Microsoft"),
    ("Which company offered the highest package at SRU in 2025?", "Amazon"),
    ("How many companies recruited from SRU?", "150+"),
    ("Which company offered the highest package?", "Microsoft"),
    ("Total job offers", "1,300+"),
    ("What is the highest package at SRU?", "₹51 LPA"),
])
async def test_sru_stat_drops_previous_mba_prompt(chat, question, value):
    await chat("MBA placements", phone=False)
    response = await chat(question, phone=False)
    assert value in response["answer"] and "MBA" not in response["answer"]
    assert not response["cards"]


@pytest.mark.parametrize("scope", ["for Civil", "in 2030", "in 2024 and 2025", "for MBA in 2025"])
def test_qualified_employer_question_cannot_receive_overall_high(scope):
    text = f"Which company offered the highest salary package at SRU {scope}?"
    assert placements.single_stat(text, "placements", structured=True) is None


async def test_bca_question_with_preface_and_careers_button(chat):
    response = await chat("Tell me about BCA course details, eligibility criteria and placements", phone=False)
    assert all(w in response["answer"] for w in ("10+2", "50%", "CSSP", "databases"))
    assert "BCA careers" in response["suggestions"]
    careers = await chat("BCA careers", source="button", phone=False)
    assert "web developer" in careers["answer"] and chat.model.calls == 0


async def test_explain_diploma_to_school_route_transition(chat):
    await chat("B.Tech Biotechnology eligibility")
    await chat("Sbtet")
    await chat("what will be the 4 year fee for lateral entry")
    question = await chat("Scholarships", source="button")
    assert "10+2" in question["answer"] and "diploma lateral entry" in question["answer"]
    assert question["cards"][0]["type"] == "counsellor_board_selection"
    stage = await chat("Other State Board", source="button")
    assert "Intermediate" in stage["answer"]


async def test_branch_high_is_not_overridden_by_university_followup_policy(chat):
    await chat("MBA placements", phone=False)
    reply = await chat("Highest package", phone=False)
    assert "School of Business" in reply["answer"] and "₹51" not in reply["answer"]


async def test_overview_repeat_keeps_visible_card_and_details_stay_in_text(chat):
    for prompt in ("Overview of SR University's placement performance", "SRU placement highlights for 2026–27"):
        answer = await chat(prompt, phone=False)
        assert answer["cards"][0]["view"] == "overview"
        assert answer["cards"][0]["highlights"]["includes_internships"]
    followup = await chat("What is the average engineering package at SRU?", phone=False)
    assert "₹8–8.5 LPA" in followup["answer"] and not followup["cards"]
