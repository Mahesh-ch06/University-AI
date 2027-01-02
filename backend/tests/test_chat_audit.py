"""Synthetic replays of conversation failures. No production transcripts, IDs or provider calls."""
import pytest

from app.schemas.chat import SourceReference
from app.sru_agent import fee_intake, fee_plan, focused_answers, memory, quick_facts
from tests.test_applicant_context import SON, chat  # noqa: F401


SPECIFIC = "Girl students from states other than Telangana"
GENERAL = "Students from states other than Telangana"


@pytest.mark.parametrize("text, expected", [
    (SPECIFIC, ["girl_child_outside_telangana"]),
    (GENERAL, ["non_local"]),
    (f"{SPECIFIC} and {GENERAL}", ["girl_child_outside_telangana", "non_local"]),
    (f"{GENERAL} + {SPECIFIC} + {GENERAL}", ["non_local", "girl_child_outside_telangana"]),
])
def test_separate_selections_not_substrings(text, expected):
    assert [item["key"] for item in fee_plan.find_concessions(text)] == expected


async def test_one_selected_concession_one_pending_proof(chat):
    await chat("Special consideration", source="button")
    done = await chat(f'Apply the "{SPECIFIC}" concession to my B.Tech CSE fee', source="button")
    assert done["answer"].count("₹15,000") == 1
    assert SPECIFIC in done["answer"]
    assert " and Students from states" not in done["answer"]


@pytest.mark.parametrize("text", [
    "My son got 88% in emcent", "EAMCET score 91%", "87.5 percent in TG EAPCET", "EAPCET 76%",
])
async def test_ambiguous_score_does_not_change_a_confirmed_result(chat, text):
    parsed = fee_intake.parse_details(text)
    assert "percent" not in parsed and "eapcet_rank" not in parsed
    await chat(SON)
    result = await chat(text)
    assert "rank" in result["answer"] and "Intermediate" in result["answer"]
    current = await chat.state()
    assert current["applicant_details"]["percent"] == 94
    assert not current["applicant_details"].get("eapcet_rank")


def test_explicit_board_and_rank_are_still_independent():
    q = "82% in Intermediate with EAPCET rank 4500"
    parsed = fee_intake.parse_details(q)
    assert not fee_intake.ambiguous_exam_score(q)
    assert parsed["percent"] == 82 and parsed["eapcet_rank"] == 4500


@pytest.mark.parametrize("score,pct,merit,tuition", [(680, 68, 15, "1,44,500"), (940, 94, 30, "1,19,000")])
async def test_raw_score_before_board_reaches_fee_card(chat, score, pct, merit, tuition):
    await chat(f"My son got {score} marks in Intermediate")
    for label in ("Calculate scholarship for my marks", "Undergraduate (UG)",
                  "B.Tech Computer Science & Engineering (CSE)", "Telangana Intermediate (TSBIE)"):
        await chat(label, source="button")
    assessment = await chat("MPC (Maths, Physics, Chemistry)")
    assert f"{pct}%" in assessment["answer"] and f"{merit}%" in assessment["answer"]
    for label in ("None of these apply", "No hostel, I'm a day scholar", "No, I'll manage"):
        result = await chat(label, source="button")
    summary, = result["cards"]
    assert summary["type"] == "fee_tuition"
    assert summary["data"]["semester_tuition"]["confirmed"] == [f"₹{tuition}"] * 2
    assert f"₹{tuition}" in result["answer"] and "Semester 1" in result["answer"]
    assert summary["data"]["payable_confirmed"] not in result["answer"]
    assert f"{merit}%" in summary["data"]["category"]
    saved = (await chat.state())["applicant_details"]
    assert saved["max_marks"] == 1000 and saved["percent"] == pct
    assert "percent" not in await memory.get_profile(chat.sid)


async def test_raw_score_below_minimum_after_selecting_board(chat):
    await chat("My son scored 510 marks in Inter")
    for label in ("Calculate scholarship for my marks", "Undergraduate (UG)",
                  "B.Tech Computer Science & Engineering (CSE)", "Telangana Intermediate (TSBIE)"):
        result = await chat(label, source="button")
    assert "55%" in result["answer"] and "₹" not in result["answer"]


@pytest.mark.parametrize("question,must,avoid", [
    ("Do the university buses come to Karimnagar or Siddipet?", ("Karimnagar", "unconfirmed"), "highway"),
    ("Does SRU offer B.Tech CSE in Telugu medium?", ("English", "exams"), "specialisations"),
    ("Can I pay semester fees in USD or cryptocurrency?", ("Indian rupees", "SR University hasn’t confirmed"), "₹"),
    ("How much is the four year fee for lateral entry?", ("6 semesters", "3 years"), "₹"),
    ("What if an IEP student cannot go to the US?", ("SR University hasn’t confirmed", "credits", "semesters"), "automatically"),
    ("Which university awards the degree after 2+2?", ("awarding institution", "agreement"), "guaranteed"),
])
async def test_specific_question_beats_earlier_fee_topic(chat, question, must, avoid):
    await chat(SON)
    previous = await chat.state()
    calls = chat.model.calls
    result = await chat(question)
    assert all(s in result["answer"] for s in must) and avoid not in result["answer"]
    missing = must[0] in {"Karimnagar", "Indian rupees", "SR University hasn’t confirmed", "awarding institution"}
    assert [c["type"] for c in result["cards"]] == (["counsellor_update"] if missing else [])
    assert result["sources"]
    for source in result["sources"]:
        SourceReference.model_validate(source)
    current = await chat.state()
    assert current["applicant_details"] == previous["applicant_details"]
    assert current["active_program"] == previous["active_program"]
    assert chat.model.calls == calls


@pytest.mark.parametrize("origin", ["typed", "button"])
async def test_loan_eligibility_does_not_restart_course_intake(chat, origin):
    await chat("B.Tech CSE fees")
    reply = await chat("Check PM-Vidyalaxmi eligibility", source=origin)
    assert "PM-Vidyalaxmi" in reply["answer"] and "bank" in reply["answer"]
    assert "which board" not in reply["answer"] and "Step " not in reply["answer"]
    assert not reply["cards"]


async def test_held_payment_question_resumes_after_contact_gate(chat):
    result = await chat("Can I pay my semester fees in USD?", phone=False)
    assert result["cards"] and "Indian rupees" not in result["answer"]
    result = await chat("9876543210", phone=False)
    assert result["cards"][0]["missing"] == ["name"] and "Indian rupees" not in result["answer"]
    result = await chat("Asha Verma", phone=False)
    assert "Indian rupees" in result["answer"] and "₹" not in result["answer"]


async def test_unspaced_research_followup_avoids_ug_estimate(chat):
    await chat("B.Tech CSE fees")
    await chat("ecephdprogramparttime")
    result = await chat("whatwillbethefeestructure")
    assert "Part-time Ph.D." in result["answer"] and "₹35,000" in result["answer"]         # docs/125
    assert "₹60,000" not in result["answer"] and "B.Tech" not in result["answer"]
    assert not focused_answers.read("B.Tech ECE fees", [{"role": "user", "text": "PhD fees"}], source="typed")


def test_specific_answers_are_grounded_and_never_swallow_another_question(monkeypatch):
    asks = "What is the medium of instruction? Which bus routes are available?"
    both = focused_answers.read(asks, [], source="typed")
    assert "English" in both.text and "Karimnagar" in both.text and len(both.sources) == 2
    assert not focused_answers.read(asks + " What is the MBA fee?", [], source="typed")
    assert not focused_answers.read("Apply the lateral entry concession to my fee", [], source="button")
    assert not focused_answers.read("Can I pay tuition in USD?", [], source="button")
    monkeypatch.setattr(quick_facts, "_lines", lambda *a: [])
    result = focused_answers.read(asks, [], source="typed")
    assert not result.sources and "English" not in result.text and "Karimnagar" not in result.text


async def test_passive_ack_and_incomplete_turn_do_not_replay_an_overview(chat):
    await chat("What is the medium of instruction?")
    reply = await chat("OK")
    assert reply["answer"] == "Got it." and not reply["cards"]
    incomplete = await chat("v")
    assert "send the rest" in incomplete["answer"] and not incomplete["cards"]


async def test_iep_certificate_follow_up_is_not_a_promise(chat):
    q = "After 2+2 which university will issue the certificate?"
    first = await chat(q)
    again = await chat(q)
    assert "SR University hasn’t confirmed" in first["answer"] and "sample certificate" in again["answer"]
    assert first["answer"] != again["answer"]


def test_mixed_scores_and_unrelated_requests_are_not_shortcuts():
    d = fee_intake.parse_details("85% EAPCET rank 1500")
    assert d["eapcet_rank"] == 1500 and d["percent"] == 85
    for text in ("How much is the MBA fee and can I pay in USD?",
                 "Buses to Warangal and hostel availability?", "What is 2+2?",
                 "Can I take a city bus from the station?"):
        assert not focused_answers.read(text, [], source="typed")


async def test_multiple_programmes_checked_without_a_new_selection(chat):
    await chat(SON)
    result = await chat("Does SRU offer B.Sc Nursing, Physiotherapy or LLB?")
    assert all(name in result["answer"] for name in ("Nursing", "Physiotherapy", "LLB"))
    assert "fee card" in result["answer"] and "available" not in result["answer"]
    assert (await chat.state())["active_program"] == "btech_cse"
    mixed = await chat("Does SRU offer BBA, BCA or Law?")
    assert all(name in mixed["answer"] for name in ("BBA", "BCA", "Law", "couldn't find"))
    assert (await chat.state())["active_program"] == "btech_cse"


async def test_single_branch_after_postgraduate_enquiry_needs_a_level(chat):
    await chat("M.Tech mechanical fees")
    answer = await chat("Mechanical")
    assert "M.Tech" in answer["answer"] and "B.Tech" in answer["answer"] and "₹" not in answer["answer"]
    assert not focused_answers.read("B.Tech CSE", [{"role": "user", "text": "M.Tech fees"}], source="typed")
