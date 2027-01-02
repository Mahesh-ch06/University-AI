"""Estimates follow contact policy and use the current applicant, even without a model."""
import pytest

from app.sru_agent import config, fees, memory, merit
from tests.test_applicant_context import chat  # noqa: F401


@pytest.mark.parametrize("source", ["typed", "button"])
@pytest.mark.parametrize("phone", [False, True])
async def test_inter_marks_then_board(chat, source, phone, monkeypatch):
    if not phone:
        monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "optional")
    first = await chat("My son scored 650 marks in inter. Can he get a scholarship?", phone=phone)
    if not phone:
        assert first["cards"][0]["missing"] == ["name", "phone"] and "15%" not in first["answer"]
        await memory.update_profile(chat.sid, name="Asha", phone="9000012345")
        first = await chat("View fee details", phone=False, source="button", contact_action="phone_saved")
    assert "board" in first["answer"] and "contact_details_form" not in str(first["cards"])
    done = await chat("Telangana Intermediate (TSBIE)", source=source, phone=phone)
    assert "650/1000 (65%)" in done["answer"] and "15% tuition scholarship" in done["answer"]
    assert "son" in done["answer"] and "programme" in done["answer"]
    assert "verify" not in done["answer"] and "833 100 3030" not in done["answer"]
    assert done["sources"][0]["document_id"] == "fee-policy-2027-28"
    assert "contact_details_form" not in str(done["cards"])
    assert chat.model.calls == 0
    state = await chat.state()
    assert state["applicant_details"]["percent"] == 65
    assert "percent" not in await memory.get_profile(chat.sid)


@pytest.mark.parametrize(("marks", "rate"), [(599, 0), (600, 10), (649, 10), (650, 15), (700, 20), (980, 40)])
async def test_state_board_boundaries(chat, marks, rate):
    reply = await chat(f"I scored {marks}/1000 in Intermediate, what scholarship can I get?", phone=True)
    assert "contact_details_form" not in str(reply["cards"])
    assert (f"**{rate}% tuition scholarship" in reply["answer"] if rate else "below" in reply["answer"])
    assert chat.model.calls == 0


async def test_another_board_uses_its_own_total_and_slab(chat):
    done = await chat("My daughter got 450/500 in CBSE. Any merit scholarship?", phone=True)
    rate = fees.scholarship_for("bba", 90, "cbse")["percent"]
    assert "450/500 (90%)" in done["answer"] and f"{rate}% tuition" in done["answer"]


@pytest.mark.parametrize("question", [
    "I got 650 rank in EAPCET. Scholarship?", "650/1000 scholarship and hostel fees?",
    "Can I get a 65% scholarship?", "I have 80% in 10th, scholarship?",
    "My degree result is 65%. MBA scholarship?", "My first year inter result is 450/470. Scholarship?",
])
def test_other_questions_stay_in_their_own_flows(question):
    assert merit.estimate(question, [], {}, {}, None) is None


def test_no_score_carryover_after_a_topic_change():
    history = [{"role": "user", "text": "650 marks in Inter, any scholarship?"},
               {"role": "user", "text": "Are there campus buses?"}]
    assert merit.estimate("TSBIE", history, {}, {}, None) is None


async def test_programme_answer_continues_the_academic_check(chat):
    await chat("My son got 650 marks in inter. Scholarship?", phone=True)
    await chat("TSBIE", source="button", phone=True)
    answer = await chat("B.Tech CSE", phone=True)
    assert "65%" in answer["answer"] and "55%" in answer["answer"] and "MPC" in answer["answer"]
    assert "contact_details_form" not in str(answer["cards"])


@pytest.mark.parametrize("reply, shown", [("90%", "**90%** CBSE"), ("90", "**90%** CBSE"), ("500", "450/500 (90%)")])
async def test_non_state_board_is_settled_by_the_percentage(chat, reply, shown):
    await chat("My daughter got 450 marks. Can she get a scholarship?", phone=True)
    question = await chat("CBSE", source="button", phone=True)
    assert "What percentage is **450 marks** in CBSE?" == question["answer"]        # the total is never asked for
    answer = await chat(reply, phone=True)
    assert shown in answer["answer"]


def test_do_not_show_an_unknown_amount_beside_a_disclaimer():
    from app.sru_agent.answer_check import check

    reply, problems = check("The hostel charge is ₹77,777.")
    assert problems and "77,777" not in reply and "room type" in reply


async def test_concerns_do_not_assert_rejection_or_guess_a_building(chat):
    reply = await chat("I am not eligible for MBA", phone=False)
    assert "50%" in reply["answer"] and "degree" in reply["answer"] and reply["sources"]
    place = await chat("Where is the Mechanical Engineering block located on campus?", phone=False)
    assert "reception" in place["answer"] and "library" not in place["answer"]
    assert "833 100 3030" not in place["answer"] and chat.model.calls == 0


@pytest.mark.parametrize("query", ["What is the NIRF ranking of SR University?", "SRU’s NIRF rank?", "NIRF"])
async def test_category_specific_ranking_is_direct_and_sourced(chat, query):
    result = await chat(query, phone=False)
    assert "Engineering category:** 91st in India" in result["answer"] and "University category" in result["answer"]
    assert "2025" in result["answer"] and result["sources"] and chat.model.calls == 0


def test_nirf_does_not_answer_a_different_year_or_institution():
    from app.sru_agent import focused_answers
    for query in ("NIRF rank 2028", "NIRF ranking of IIT Bombay", "Can I get a loan based on NIRF?"):
        assert focused_answers.read(query, [], source="typed") is None


async def test_merit_uses_the_immediately_preceding_result(chat):
    await chat("I scored 92% in my intermediate.", phone=True)
    calls = chat.model.calls
    done = await chat("I want B.Tech CSE. What scholarship can I get?", phone=True)
    assert "92%" in done["answer"] and "tuition scholarship" in done["answer"]
    assert "contact_details_form" not in str(done["cards"]) and chat.model.calls == calls


async def test_old_result_does_not_leak_into_a_new_applicant_or_topic(chat):
    await chat("My son scored 92% in Intermediate.", phone=True)
    result = await chat("My daughter wants BBA. What scholarship can she get?", phone=True)
    assert "92%" not in result["answer"] and "tuition scholarship" not in result["answer"]


@pytest.mark.parametrize("fragment", ["With your score", "The campus has a variety of opportunities for"])
async def test_incomplete_opening_never_becomes_the_saved_answer(chat, monkeypatch, fragment):
    from app.sru_agent import agent, llm_loop

    async def unavailable(self, contents, cfg):
        yield "text", fragment
        self.link["error_kind"] = "busy"
        raise llm_loop.ModelUnavailable("agent request time budget exhausted")

    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: True)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", unavailable)
    done = await chat("What is the student community like at SR University?", phone=False)
    assert fragment not in done["answer"] and done["answer"] in agent._LIMIT_REPLY_OPTIONS
    assert "833 100 3030" not in done["answer"]
    assert done["suggestions"] == list(agent._BUSY_CHIPS)


async def test_explicit_calculation_survives_a_provider_timeout(chat, monkeypatch):
    from app.sru_agent import agent, llm_loop

    async def unavailable(self, contents, cfg):
        yield "text", "Your total"
        self.link["error_kind"] = "busy"
        raise llm_loop.ModelUnavailable("agent request time budget exhausted")

    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: True)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", unavailable)
    done = await chat("I got 85% in intermediate. Calculate my B.Tech CSE fee.")
    assert "₹" in done["answer"] and "Your total" not in done["answer"]
    assert done["sources"] and any(c["type"] == "calculate_fee" for c in done["cards"])


@pytest.mark.parametrize("mode", ["strict", "value_first", "invalid"])
async def test_merit_cannot_skip_the_contact_policy(chat, monkeypatch, mode):
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", mode)
    question = "My son scored 650/1000 in Telangana Intermediate. What scholarship can he get?"
    held = await chat(question, phone=False)
    assert held["cards"][0]["type"] == "contact_details_form"
    assert "your name and 10-digit mobile number" in held["answer"] and "skip" not in held["answer"] and "15%" not in held["answer"]
    assert "15%" not in (await chat("TSBIE", phone=False, source="button"))["answer"]
    done = await chat(question, phone=True)
    assert "650/1000" in done["answer"] and "15% tuition scholarship" in done["answer"]


async def test_scholarship_followup_after_contact_form(chat):
    question = "My daughter scored 650 marks in Intermediate. Is there a scholarship?"
    held = await chat(question, phone=False)
    assert held["cards"][0]["reason"] == "fee"
    resumed = await chat(question, phone=True)
    assert "board" in resumed["answer"]
    result = await chat("Telangana Intermediate (TSBIE)", source="button")
    assert "daughter" in result["answer"] and "15% tuition scholarship" in result["answer"]
    assert "verify" not in result["answer"]


RESULT = "My Telangana Intermediate MPC result is 920/1000. What is my first-year B.Tech CSE tuition after scholarship?"
NET = "So how much tuition will I pay in rupees for the first year of B.Tech CSE after my 30% scholarship?"


async def test_scholarship_is_never_the_applicants_exam_score(chat):
    from app.sru_agent import tools

    for question in [RESULT, NET, NET.replace("30%", "40%")]:
        done = await chat(question)
        assert "920/1000 (92%)" in done["answer"] and "30% tuition scholarship" in done["answer"]
        assert "₹2,38,000" in done["answer"] and "₹2,63,000" in done["answer"]
        assert not done["cards"] and done["sources"][0]["document_id"].startswith("fee-policy-")
    assert chat.model.calls == 0
    profile = await memory.get_profile(chat.sid)
    assert profile["percent"] == 92 and profile["academic_stage"] == "completed"
    assert (await chat.state())["active_program"] == "btech_cse"
    context = {"source": "typed", "message": NET, "profile": profile}
    assert tools._student_scores({"percent": 30}, context, program_key="btech_cse")["percent"] == 92


async def test_live_scholarship_follow_up_and_hypothetical(chat):
    await chat("What is the annual B.Tech CSE fee?")
    await chat("Please show only standard tuition without scholarship.")
    await chat("I got 920 out of 1000 in Telangana Intermediate MPC. What merit scholarship could I get?")
    answer = await chat("What is my first year tuition after that?")
    assert "₹2,38,000" in answer["answer"] and "₹2,63,000" in answer["answer"]
    await chat("What if I had 85 percent instead?")
    recalled = await chat("Go back to my actual score. What was it?")
    assert "920/1000 (92%)" in recalled["answer"] and "mobile" not in recalled["answer"]


@pytest.mark.parametrize("phrase", ["30% scholarship", "30 percent tuition waiver", "scholarship of 30%",
                                    "discount is 30%", "30% off", "30% merit scholarship"])
def test_distinguish_award_rates_and_school_years(phrase):
    from app.sru_agent import fee_intake

    details = fee_intake.parse_details(f"With {phrase} what is first year tuition?")
    assert "academic_stage" not in details and "percent" not in details
    assert fee_intake.parse_details(f"With {phrase} I scored 92% in MPC")["percent"] == 92
    assert fee_intake.parse_details("I am in Intermediate first year")["academic_stage"] == "1st_year"


async def test_net_tuition_obeys_contact_policy(chat, monkeypatch):
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "strict")
    done = await chat(RESULT, phone=False)
    assert "contact_details_form" in str(done["cards"]) and "₹" not in done["answer"]


def test_claimed_award_alone_never_authorises_an_estimate():
    assert merit.estimate(NET, [], {}, {}, None) is None
    assert merit.estimate(RESULT.replace("920/1000", "450/470"), [], {}, {}, None) is None


async def test_scoped_fee_questions_use_the_policy(chat):
    await chat(RESULT)
    answer = await chat("How much for all four years without a hostel?")
    quote = fees.calculate_fee("btech_cse", percent=92, board="state_board")
    assert quote["full_course_total"] in answer["answer"] and "30%" in answer["answer"]
    exam = await chat("Are exam fees included?")
    assert quote["exam_fee_per_semester"] in exam["answer"] and "per semester" in exam["answer"]
    refund = await chat("What is the refund policy if I leave before classes start?")
    assert "refund policy" in refund["answer"] and "Admissions Office" in refund["answer"]
