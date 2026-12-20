"""Synthetic end-to-end checks for typed questions, public facts, and chip navigation."""
import json
import uuid

import pytest

from app.sru_agent import conversation, focused_answers, guidance, memory, postprocess, quick_facts, router
from tests.test_applicant_context import chat  # noqa: F401
from tests.test_language_and_answer_quality import _chat

BARE = "Official university records do not explicitly specify this information. Please contact Admissions."


@pytest.mark.parametrize("message,required", [
    ("What is on the hostel menu?", ("vegetarian", "rice", "dal")),
    ("This week’s mess menu?", ("current", "mess supervisor")),
    ("Is non veg served every day in the hostel?", ("non-vegetarian", "which days")),
    ("How do I get a festival outpass?", ("Sruniv", "SMS", "warden", "deadline")),
    ("Can parents stay in the campus guest house?", ("overnight", "reception")),
    ("What is 23EE301SC101?", ("Basics of EV Systems", "23EE301SC101")),
    ("Is there WiFi in hostel? How do I apply for an out-pass?", ("Wi-Fi", "Sruniv", "guardian")),
    ("What is the medium of teaching at SRU? Is there a gym inside the girls' hostel?",
     ("English", "girls", "trainers", "warden")),
    ("How much to complete lateral entry for ECE?", ("6 semesters", "3 years")),
])
async def test_answers_all_of_the_question_without_generation(chat, message, required):
    reply = await chat(message)
    assert all(word in reply["answer"] for word in required)
    unresolved = required[0] in {"current", "non-vegetarian", "Sruniv", "overnight", "English"}
    assert chat.model.calls == 0
    assert [c["type"] for c in reply["cards"]] == (["counsellor_update"] if unresolved else [])


def test_handbook_content_must_still_exist(monkeypatch):
    monkeypatch.setattr(quick_facts, "_lines", lambda *a: [])
    for q in ("Hostel menu?", "How do I get an outpass?", "What is 23EE301SC101?"):
        assert not focused_answers.read(q, [], source="typed")


@pytest.mark.parametrize("q", [
    "Show the hostel menu and book a visit", "Hostel menu? How much is CSE tuition?",
    "Can I get an outpass? Call me back", "What is my scholarship? What is the outpass process?",
    "Is a visa required for IEP?", "What is my JEE rank scholarship?",
])
def test_action_or_uncovered_question_continues_through_the_agent(q):
    assert not focused_answers.read(q, [], source="typed")


async def test_application_discount_and_tuition_are_not_student_marks(chat):
    await chat("My son has 90% in Inter and wants B.Tech CSE")
    before = await chat.state()
    reply = await chat("Does a 50% discount apply to my application fee?")
    assert "checkout" in reply["answer"] and "₹" not in reply["answer"]
    merit = await chat("Can I get a 100% scholarship?")
    assert all(k in merit["answer"] for k in ("100%", "JEE Main", "1,000", "tuition only"))
    assert (await chat.state())["applicant_details"] == before["applicant_details"]


async def test_transfer_outcomes_and_fallback_are_separate(chat):
    q = "What is the success rate of the IEP transfer to the USA?"
    first = await chat(q)
    second = await chat(q)
    assert "cohort" in first["answer"] and "graduated" in first["answer"]
    assert "rate" in second["answer"] and "credits" not in second["answer"]
    after = await chat("If IEP visa is denied can I return to regular CSE? Will I lose all credits?")
    assert all(x in after["answer"] for x in ("credits", "fees", "semesters"))
    assert [c["type"] for c in after["cards"]] == ["counsellor_update"]
    assert chat.model.calls == 0


async def test_auto_detect_switches_languages_for_same_concern(chat):
    for question, code, word in [
        ("IEP lo US vellakapothe regular CSE ki marochha? Fee difference untunda?", "te", "adagandi"),
        ("IEP mein visa reject ho gaya toh kya hoga?", "hi", "poochhiye"),
        ("IEP sathi visa nahi milala tar kay hoil?", "mr", "vichara"),
    ]:
        reply = await chat(question)
        assert reply["language"]["language"] == code
        assert all(x in reply["answer"] for x in (word, "credits", "fees"))
        assert [c["type"] for c in reply["cards"]] == ["counsellor_update"]


async def test_explicit_language_choice_wins(chat):
    await memory.update_profile(chat.sid, preferred_language="en", preferred_script="Latn")
    reply = await chat("IEP mein visa reject ho gaya toh kya hoga?")
    assert reply["language"]["language"] == "en" and "We’re awaiting confirmation from SR University" in reply["answer"]


def test_only_uninterrupted_followups_keep_the_iep_topic():
    history = [{"role": "user", "text": q} for q in (
        "Which degree do you get for the 2+2 IEP?", "Can I finish in India if I cannot go to the US?")]
    q = "Will my completed credits count?"
    assert "credit mapping" in guidance.helpful_gap(conversation.read(q, history).search(q), "")
    history.append({"role": "user", "text": "I want BBA."})
    assert "iep" not in conversation.read(q, history).search(q).lower()


def test_programme_overview_then_specific_followup(monkeypatch):
    turns, _ = _chat(monkeypatch, [BARE] * 12, [
        "Tell me about M.Tech in CSE", "Are M.Tech admissions still open for 2026?",
        "I meant the year 2026", "B.Tech EEE electric vehicles", "What is 23EE301SC101?", "Eligibility criteria"])
    replies = [t[-1]["answer"] for t in turns]
    assert "Data Science" in replies[0] and "Manufacturing" not in replies[0]
    assert "2026 intake" in replies[1] and "2026 intake" in replies[2] and replies[1] != replies[2]
    assert "Battery Management" in replies[3] and "EV Systems" in replies[4]
    assert "EEE" in replies[5] and "50%" in replies[5]


def test_missing_board_and_low_marks_never_get_an_assumed_price(monkeypatch):
    turns, _ = _chat(monkeypatch, [BARE] * 10, [
        "My son has 94% in MPC and wants B.Tech CSE", "What if I ask about the Mechanical block?",
        "How much for his CSE again?", "My daughter has 49% in Inter and wants EEE"])
    answers = [t[-1]["answer"] for t in turns]
    assert "Mechanical" in answers[1]
    assert all(x in answers[2] for x in ("CSE", "94%", "board"))
    assert all(x in answers[3] for x in ("49%", "50%", "EEE"))
    assert all("₹" not in a for a in answers)


def test_repeated_raw_marks_get_a_specific_next_question(monkeypatch):
    turns, _ = _chat(monkeypatch, [BARE] * 5,
                     ["I got 875 marks in Telangana Intermediate, interested in CSE"] * 3)
    a, b, c = [t[-1]["answer"] for t in turns]
    assert "87.5%" in a and "55%" in a
    assert len({a, b, c}) == 3 and "subjects" in b and "87.5%" in b


async def test_placement_clarification_is_not_a_salary_question(chat):
    a = await chat("What are star batches?")
    b = await chat("Are students divided into batches based on performance?")
    c = await chat("During placements")
    assert a["answer"] != b["answer"]
    assert all(s in c["answer"] for s in ("training", "CGPA", "backlogs"))
    assert "salary" not in c["answer"]


def test_do_not_treat_a_referral_as_a_fact_or_strip_factual_caveats():
    assert guidance.empty_referral(BARE)
    assert guidance.empty_referral("This is not explicitly mentioned in the provided handbook passages.")
    assert guidance.empty_referral("The official source does not specify how 2+2 credits transfer.")
    assert not guidance.empty_referral("The hostel serves lunch. I can't confirm today's menu.")
    assert not guidance.empty_referral("Official policy does not allow that change.")
    assert postprocess.accreditation_wording("Top-tier Tier-1 NBA accreditation") == "Tier-1 NBA accreditation"


@pytest.mark.parametrize("channel", ["web", "widget"])
async def test_stream_uses_the_same_answer_and_sources_for_both_surfaces(monkeypatch, channel):
    monkeypatch.setattr(router, "_conversation_resolver", None)
    monkeypatch.setattr(router, "_on_turn_complete", None)
    session = uuid.uuid4().hex
    await memory.update_profile(session, name="Test Parent", phone="9876543210", welcome_actions_shown=True)
    for source, message, expected in [
        ("typed", "What is the medium of teaching? How do I get an out-pass?", ("English", "Sruniv")),
        ("button", "Check PM-Vidyalaxmi eligibility", ("merit", "bank")),
    ]:
        req = router.AgentRequest(session_id=session, conversation_id=session, channel=channel,
                                  source=source, message=message)
        response = await router.agent_stream(req)
        events = [json.loads(row.removeprefix("data: ")) async for row in response.body_iterator
                  if row.startswith("data: ")]
        assert events[-1]["type"] == "done" and events[-1]["sources"]
        assert "".join(e["delta"] for e in events if e["type"] == "token") == events[-1]["answer"]
        assert all(word in events[-1]["answer"] for word in expected)
        assert not events[-1].get("cards")


async def test_loan_button_keeps_the_next_steps(chat):
    result = await chat("Education loan assistance", source="button")
    assert all(word in result["answer"] for word in ("bank", "admission letter", "fee structure"))
    assert "₹" not in result["answer"] and "Check PM-Vidyalaxmi eligibility" in result["suggestions"]
    assert result["sources"] and chat.model.calls == 0


def test_marks_before_course_get_the_next_missing_detail(monkeypatch):
    turns, _ = _chat(monkeypatch, [BARE] * 6, [
        "My son got 670 marks in inter", "Total course cost", "My son got 84% in Inter"])
    a, b, c = [t[-1]["answer"] for t in turns]
    assert "670" in a and "maximum" in a and "board" in a and "67%" not in a
    assert "programme" in b and "branch" in b
    assert "84%" in c and "programme" in c and "₹" not in c


def test_grad_rule_detour_does_not_evaluate_a_school_score(monkeypatch):
    turns, _ = _chat(monkeypatch, [BARE] * 8, [
        "My son got 94% in Inter. Calculate his B.Tech CSE fee with AC 3-sharing hostel.",
        "I want to know about MBA eligibility", "OK", "What if he gets a 1,500 rank in EAPCET?"])
    first, rule, ack, last = [t[-1]["answer"] for t in turns]
    assert ack == "Got it."
    assert "MBA" in rule and "Bachelor" in rule and "94%" not in rule
    assert "CSE" in first and "CSE" in last


async def test_general_placement_threshold_and_top_recruiters_differ(chat):
    first = await chat("What CGPA do I need to sit for placements?")
    assert all(k in first["answer"] for k in ("6.0", "general", "7.5", "top recruiters", "backlogs"))
    assert not first["cards"]
    second = await chat("Highest package at SRU?")
    assert not second["cards"]
    assert "51 LPA" in second["answer"] and "49.30 LPA" in second["answer"]


@pytest.mark.parametrize("q,lang", [
    ("What is the highest package at SRU?", "en"),
    ("SRU lo highest package entha?", "te"),
    ("SRU ka highest package kitna hai?", "hi"),
])
async def test_highest_reported_package_is_not_the_latest(chat, q, lang):
    reply = await chat(q)
    assert reply["language"]["language"] == lang
    assert "51 LPA (Microsoft, 2024)" in reply["answer"]
    assert "49.30 LPA (ServiceNow, 2026)" in reply["answer"]
    assert reply["sources"] and not chat.model.calls


@pytest.mark.parametrize("q", [
    "What is the highest package for MBA?", "What is the highest package in 2025?",
    "Highest package and average package?", "How do I pay the application fee?",
    "Is there a refund on the application form fee?", "Do I need a minimum CGPA to keep my scholarship?",
])
def test_scoped_questions_must_not_receive_the_overall_record(q):
    assert not focused_answers.read(q, [], source="typed")


async def test_missing_fee_is_not_zero_and_executive_pay_is_not_a_placement(chat):
    fee = await chat("What is the application form fee?")
    assert [c["type"] for c in fee["cards"]] == ["counsellor_update"]
    assert "We’re awaiting confirmation from SR University about the application form fee" in fee["answer"] and "₹" not in fee["answer"] and fee["sources"]
    assert "not part of my fee estimate" in fee["answer"] and "Enrolment charges are separate" in fee["answer"]
    salary = await chat("How much does the vice chancellor earn?")
    assert "We’re awaiting confirmation from SR University" in salary["answer"] and "salary" in salary["answer"]
    assert "does not publish" not in salary["answer"]
    assert [c["type"] for c in salary["cards"]] == ["counsellor_update"]


async def test_result_counts_are_different_from_intake(chat):
    reply = await chat("How many students failed the semester exams last year?")
    assert "exam results" in reply["answer"] and "semester" in reply["answer"]
    assert "enrolment" not in reply["answer"] and "class size" not in reply["answer"]


@pytest.mark.parametrize("question, word", [
    ("library timings cheppandi", "untundi"),
    ("library timings kya hai?", "khuli"),
    ("library timings kay aahet?", "ughadi"),
])
async def test_roman_library_hours_keep_the_verified_times(chat, question, word):
    result = await chat(question)
    assert all(w in result["answer"] for w in ("8:00 AM", "4:00 PM", "10:00 PM", word))
    assert result["sources"] and chat.model.calls == 0


async def test_overall_rank_never_borrows_a_category_win(chat):
    result = await chat("Is SRU ranked number one in India?")
    assert "first overall" in result["answer"] and "91st" in result["answer"]
    assert "101–150" in result["answer"] and "engineering" in result["answer"]
    assert result["sources"] and not result["cards"]
    assert not focused_answers.read("Was SRU first in ARIIA?", [], source="typed")


@pytest.mark.parametrize("question", [
    "Who leads admissions at SRU?", "Who heads the admissions office?",
    "Who is the Senior Director of Admissions and Marketing?", "SRU admissions director?",
])
async def test_public_office_uses_the_leadership_faq(chat, question):
    reply = await chat(question)
    assert "Deshmukh" in reply["answer"] and "Senior Director" in reply["answer"]
    assert "Leadership" in reply["sources"][0]["title"]
    assert not chat.model.calls and not reply["cards"]


def test_no_office_holder_without_a_unique_role_match(monkeypatch):
    assert "Director of Evaluation" in focused_answers.read(
        "Who is the Director of Evaluation?", [], source="typed").text
    monkeypatch.setattr(focused_answers, "_OFFICE_HOLDERS", {})
    assert not focused_answers.read("Who runs admissions?", [], source="typed")


@pytest.mark.parametrize("question", [
    "Who leads admissions at another college?", "Who heads MBA admissions?",
    "Who is the director of admissions and how can I apply?", "Give me the director's private number",
    "Is SRU bad for CSE placements?", "Why is SRU bad at resolving complaints?",
    "What are the disadvantages of SRU and can you book a visit?",
])
def test_extra_scope_never_receives_a_generic_opinion_or_office_holder(question):
    assert not focused_answers.read(question, [], source="typed")


async def test_broad_criticism_gets_a_real_tradeoff_and_a_followup(chat):
    answer = await chat("Why is SRU bad?")
    assert all(term in answer["answer"] for term in ("75%", "attendance", "NIRF", "91st", "median"))
    assert len(answer["sources"]) == 2 and not answer["cards"]
    again = await chat("What are the downsides of SRU?")
    assert "75%" not in again["answer"] and "students placed" in again["answer"]
    assert not chat.model.calls
