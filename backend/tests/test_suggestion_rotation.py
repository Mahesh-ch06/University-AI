"""Public follow-ups can change subject without disturbing required choices."""
import pytest

from app.services import app_settings
from app.sru_agent import suggestion_policy as policy
from tests.test_applicant_context import chat  # noqa: F401


@pytest.fixture(autouse=True)
def next_steps(chat):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")


async def test_placement_buttons_switch_topic_and_reset_in_a_fresh_chat(chat):
    turn = await chat("Tell me about placements at SRU", phone=False, source="button")
    first = turn["suggestions"]
    for label in ["Placement training", "Technical skills"]:
        assert label in turn["suggestions"]
        turn = await chat(label, phone=False, source="button")
        assert label not in turn["suggestions"]
    assert "RDBMS" in turn["answer"]
    assert "Explore UG & PG programmes" in turn["suggestions"]
    assert "Corporate skills" in turn["suggestions"]
    menu = await chat("Explore UG & PG programmes", phone=False, source="button")
    assert menu["cards"][0]["type"] == "counsellor_choice"
    assert "placement" not in menu["answer"].lower()
    fresh = await chat("Placements", conv="new", phone=False)
    assert fresh["suggestions"] == first
    assert chat.model.calls == 0


@pytest.mark.parametrize("question", ["Placements", "CSE placements", "Library timings", "Student clubs"])
async def test_repeated_public_questions_offer_another_direction(chat, question):
    turns = [await chat(question, phone=False, source="button") for _ in range(5)]
    if "placements" in question.lower():
        assert turns[0]["answer"] != turns[1]["answer"]
    for i, turn in enumerate(turns[2:], 2):
        chips = turn["suggestions"]
        assert 1 <= len(chips) <= 4
        assert set(chips) - set(turns[i - 1]["suggestions"])
        assert not any(policy._STRONG_PUSH.search(c) for c in chips)
        assert any(c in chips for _, c in policy._OTHER_TOPICS if c != question)


async def test_typed_meal_followups_can_leave_the_hostel_topic(chat):
    for prompt in ["Hostel facilities", "Mess timings", "Breakfast timings"]:
        turn = await chat(prompt, phone=False)
    assert "Breakfast" in turn["answer"]
    assert "Student clubs" in turn["suggestions"]
    clubs = await chat("Student clubs", source="button", phone=False)
    assert "club" in clubs["answer"].lower() and "Breakfast" not in clubs["answer"]


@pytest.mark.parametrize("options, chips, extra, cards", [
    (True, ["CBSE", "State board"], {}, []),
    (True, ["CSE branch", "ECE branch"], {}, []),
    (True, ["Yes", "No"], {}, []),
    (False, ["Placement training"], {"fee_eval": {"active": True}}, []),
    (False, ["Placement training"], {"pending_action": "callback"}, []),
    (False, [], {}, [{"type": "counsellor_update"}]),
    (False, [], {}, [{"type": "get_academic_details"}]),
])
def test_required_controls_and_pending_steps_are_never_rotated(options, chips, extra, cards):
    state = {"active_topic": "placements", **extra}
    state["suggestion_trail"] = [{"topic": "placements", "scope": None, "shown": [], "tap": None}] * 3
    out, trail = policy.vary_browsing(chips, message="Placements", state=state, options=options,
                                     cards=cards, answer="Choose one.")
    assert out == chips and not trail


def test_long_sequences_stay_bounded_and_do_not_remember_student_text():
    state = {"active_topic": "placements"}
    previous = []
    for _ in range(20):
        out, trail = policy.vary_browsing(["Placement training", "Internships"], options=True,
                                         message="Placements for Asha", state=state, cards=[], answer="Results")
        assert out and out != previous and len(trail) <= 4
        assert "asha" not in str(trail).lower()
        previous, state["suggestion_trail"] = out, trail
