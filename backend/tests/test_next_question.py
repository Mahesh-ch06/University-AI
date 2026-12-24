"""The question after an answer: about the student, about the subject, answerable, and never too much (docs/116)."""
from __future__ import annotations

import re

import pytest

from app.sru_agent import next_question, wording
from tests.journeys import Chat, public_chat  # noqa: F401

BOOK = wording.book(next_question.BOOK)


def _closing(shown) -> str:
    return shown.text.split("\n")[-1]


def test_every_question_is_written_for_each_language_and_used():
    named = {key for subject in BOOK["subjects"] for key in subject["ask"]}
    assert named == set(BOOK["questions"]) == set(BOOK["lines"])
    for key, line in BOOK["lines"].items():
        assert set(line) == set(BOOK["languages"]), key
        assert all("?" in text for text in line.values()) and not re.search(r"\d", " ".join(line.values())), key


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("question, says, asks", [
    ("What are the mess timings?", "serves four meals a day", "stay in the hostel"),
    ("Where is the gym?", "beside Block 1", "play a sport"),
    ("What sports are there?", "beside Block 3", "Which sport do you play"),
    ("Where is SRU located?", "Warangal", "travelling from home"),
    ("What are the library timings?", "8:00 PM", "books or online"),
    ("What is the NIRF rank?", "91st", "What matters most to you")])
async def test_an_answer_goes_on_with_a_question_about_the_student(public_chat, question, says, asks):
    chat = Chat()
    await chat.give(name="Asha")
    shown = await chat.say(question)
    assert says in shown.text and asks in _closing(shown) and shown.text.count("?") == 1, shown
    assert shown.chips and not shown.phone_form and shown.streamed == shown.text


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("key", [k for k, q in BOOK["questions"].items() if q["chips"]])
async def test_every_button_has_a_checked_answer(public_chat, key):
    """The model is off here: a button that needs it would say "I'm busy"."""
    for chip in BOOK["questions"][key]["chips"]:
        chat = Chat()
        await chat.give(name="Asha")
        shown = await chat.tap(chip)
        assert shown.chips != ["Try again"] and len(shown.text) > 25, (chip, shown)


@pytest.mark.asyncio(loop_scope="session")
async def test_yes_no_and_going_elsewhere(public_chat):
    chat = Chat()
    await chat.give(name="Asha")
    await chat.say("What are the mess timings?")
    rooms = await chat.say("yes")
    assert "4-sharing" in rooms.text                         # the first choice of the question
    fine = await chat.say("no")
    assert fine.text == "No problem. What would you like to know next?" and not fine.cards


@pytest.mark.asyncio(loop_scope="session")
async def test_it_pauses_when_the_student_passes_two_over_and_never_repeats(public_chat):
    chat = Chat()
    await chat.give(name="Asha")
    shown = [await chat.say(q) for q in ("What are the mess timings?", "Where is the gym?", "What are the library timings?",
                                         "What is the NIRF rank?", "Mess timings")]
    asked = [_closing(s) for s in shown if _closing(s).count("?") and not s.name_asked]
    assert len(asked) == len(set(asked)) and "?" not in shown[2].text


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("question", ["Is ragging there?", "thanks", "Who is the chancellor?", "Why should I choose SR University?",
                                      "Can I get biryani?", "Is non-veg food available in the canteen?"])
async def test_it_stays_quiet_where_a_question_does_not_belong(public_chat, question):
    chat = Chat()
    await chat.give(name="Asha")
    shown = await chat.say(question)
    assert not any(line["en"] in shown.text for line in BOOK["lines"].values()), shown


@pytest.mark.asyncio(loop_scope="session")
async def test_the_name_question_is_the_only_question(public_chat):
    chat = Chat()
    await chat.say("Where is SRU located?")
    shown = await chat.say("What are the mess timings?")
    assert shown.name_asked and "?" not in shown.text


def test_an_answer_that_already_offers_something_is_left_alone():
    state = {}
    assert next_question.choose("mess timings", "Dinner is at 7:30 PM.", state) == "stay"
    assert next_question.choose("mess timings", "Dinner is at 7:30 PM. Let me know if you'd like the menu.", state) is None
    assert next_question.choose("mess timings", "Which day?", state) is None
    assert next_question.choose("placements", "Choose a programme below, or type its name.", state) is None
    assert next_question.choose("Is the hostel safe?", "Yes.", state) is None
    assert next_question.choose("mess timings", "Dinner is at 7:30 PM.", {"next_asked": ["stay"]}) == "late_food"
