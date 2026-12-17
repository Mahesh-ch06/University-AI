"""Public estimates use the current fee policy and the correct applicant. No contact or model needed."""
import pytest

from app.sru_agent import fees, memory, merit
from tests.test_applicant_context import chat  # noqa: F401


@pytest.mark.parametrize("source", ["typed", "button"])
@pytest.mark.parametrize("phone", [False, True])
async def test_inter_marks_then_board(chat, source, phone):
    first = await chat("My son scored 650 marks in inter. Can he get a scholarship?", phone=phone)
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
    reply = await chat(f"I scored {marks}/1000 in Intermediate, what scholarship can I get?", phone=False)
    assert "contact_details_form" not in str(reply["cards"])
    assert (f"**{rate}% tuition scholarship" in reply["answer"] if rate else "below" in reply["answer"])
    assert chat.model.calls == 0


async def test_another_board_uses_its_own_total_and_slab(chat):
    done = await chat("My daughter got 450/500 in CBSE. Any merit scholarship?", phone=False)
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
    await chat("My son got 650 marks in inter. Scholarship?", phone=False)
    await chat("TSBIE", source="button", phone=False)
    answer = await chat("B.Tech CSE", phone=False)
    assert "65%" in answer["answer"] and "55%" in answer["answer"] and "MPC" in answer["answer"]
    assert "contact_details_form" not in str(answer["cards"])


async def test_non_state_board_gets_explicit_total(chat):
    await chat("My daughter got 450 marks. Can she get a scholarship?", phone=False)
    question = await chat("CBSE", source="button", phone=False)
    assert "maximum" in question["answer"]
    answer = await chat("500", phone=False)
    assert "450/500 (90%)" in answer["answer"]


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
