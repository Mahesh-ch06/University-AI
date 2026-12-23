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
        assert 1 <= len(chips) <= policy.MAX_CHIPS
        assert set(chips) - set(turns[i - 1]["suggestions"])
        assert not any(policy._STRONG_PUSH.search(c) for c in chips)
        # A CSE question asked again gets one clarifying question whose choices are its own (FLOW-03); every other
        # repeat also leaves a way to another subject, and never one with nothing to do with it.
        if "Which part should I go into" in turn["answer"]:
            assert chips == ["Branch recruiters", "Internships", "Placement training"]
        else:
            assert any(c in chips for _, c in policy._OTHER_TOPICS if c != question)
        if "placements" in question.lower():
            assert not {"Library timings", "Hostel life", "Hostel facilities", "Student clubs"} & set(chips)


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


async def test_stream_picker_keeps_choices_without_sending_the_new_branch_back_to_it(chat):
    first = await chat("CSE placements", phone=False)
    assert "All placement streams" in first["suggestions"]
    streams = await chat("All placement streams", source="button", phone=False)
    assert streams["suggestions"] == ["CSE placements", "ECE placements", "Mechanical placements", "Agriculture placements"]
    next_branch = await chat("Agriculture placements", source="button", phone=False)
    assert "Coromandel" in next_branch["answer"] and "Explore UG & PG programmes" in next_branch["suggestions"]
    assert "All placement streams" not in next_branch["suggestions"]
    assert "Branch recruiters" in next_branch["suggestions"]
    names = await chat("Branch recruiters", source="button", phone=False)
    assert "Savannah" in names["answer"] and "Savannah" not in next_branch["answer"]


async def test_incubator_and_library_navigation_do_not_bounce_back_or_request_contact(chat):
    await chat("SRiX facilities", source="button", phone=False)
    funds = await chat("SRiX funding", source="button", phone=False)
    assert "SRiX facilities" not in funds["suggestions"]
    result = await chat("Library e-resources", source="button", phone=False)
    assert "IEEE Xplore" in result["answer"] and "DELNET" in result["answer"]
    assert result["sources"] and not result["cards"]
    assert not chat.model.calls


@pytest.mark.parametrize("button, expected", [
    ("AI & Computer Science", "Cybersecurity"), ("Robotics & IoT", "Robotics & Automation"),
    ("Electronics", "VLSI"), ("Agriculture", "Agronomy"),
])
async def test_lab_menu_buttons_use_the_handbook(chat, button, expected):
    menu = await chat("Labs", phone=False, source="button")
    assert button in menu["suggestions"]
    reply = await chat(button, phone=False, source="button")
    assert expected in reply["answer"]
    assert reply["sources"][0]["document_id"].startswith("13_laboratories")
    assert not chat.model.calls and not reply["cards"]


async def test_library_resources_do_not_send_students_straight_back_to_opening_hours(chat):
    hours = await chat("Library timings", phone=False, source="button")
    assert "Library e-resources" in hours["suggestions"]
    resources = await chat("Library e-resources", phone=False, source="button")
    assert "Library timings" not in resources["suggestions"]
    assert "Explore UG & PG programmes" in resources["suggestions"]


async def test_who_coordinates_placements_and_follow_up(chat):
    answer = await chat("Who is responsible for placements at SRU?", phone=False)
    assert "CSSP" in answer["answer"] and "CJAC" in answer["answer"]
    assert answer["sources"] and not answer["cards"]
    accepted = await chat("Yes", phone=False)
    assert "Technical skills" in accepted["suggestions"] and not chat.model.calls
