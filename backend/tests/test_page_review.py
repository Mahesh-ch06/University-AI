"""Faults found by reading the acceptance conversations as the page shows them (docs/116)."""
import pytest

from app.sru_agent import fee_coordinator
from tests.journeys import Chat, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.parametrize("follow_up", ["What about Sundays?", "And on Sunday?", "Sunday?"])
async def test_a_short_day_question_stays_on_the_library(public_chat, follow_up):  # noqa: F811           TALK-19
    chat = Chat()
    await chat.say("library timings")
    shown = await chat.say(follow_up)
    assert "10:00 AM" in shown.text and "4:00 PM" in shown.text and not public_chat.asked


async def test_the_menu_of_a_two_programme_fee_line_keeps_short_buttons(public_chat):  # noqa: F811            FLOW-01
    chat = Chat()
    await chat.say("Explore programmes")
    await chat.say("Undergraduate")
    shown = await chat.say("B.Tech Applied Chemistry")
    labels = shown.done.get("suggestion_labels") or {}
    assert "Placements" in shown.chips and all(len(labels.get(c, c)) <= 40 for c in shown.chips)


@pytest.mark.parametrize("question", ["Can I still check my fee?", "What are the fees?", "How much does it cost to study here?"])
async def test_a_saved_number_without_a_course_asks_which_course(public_chat, question):  # noqa: F811         CALL-10
    chat = Chat()
    await chat.say("Please do not call me")
    assert (await chat.say(question)).phone_form
    await chat.give(name="Asha", number="9000011111")
    shown = await chat.tap("View fee details", contact_action="phone_saved")
    assert shown.text.startswith("Which programme") and shown.types == ["counsellor_program_selection"]
    quote = await chat.say("B.Tech ECE")
    assert "ECE" in quote.text and "fee_tuition" in quote.types and not public_chat.asked


@pytest.mark.parametrize("message", ["hostel fee", "What is my sister's fee?", "MBA fees", "Is the fee refundable?", "study here", "What are the fees for 2029-30?"])
def test_a_question_that_names_something_is_not_sent_to_the_course_list(message):
    assert not fee_coordinator.fee_without_a_course(message)
