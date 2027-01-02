"""Three small gaps closed on 1 January 2027 (docs/134): is the library open then, where is the placement cell, and what
is the fine for ragging. Every figure is read from the handbook."""
import re

import pytest

from app.sru_agent import library, places, placement_answers, quick_facts, standing
from tests.journeys import Chat, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

WEEK, END, HALL = "8:00 AM to 8:00 PM", "10:00 AM to 4:00 PM", "8:00 AM to 10:00 PM"
PRICE = re.compile(r"₹\s?[\d,]+")


def _said(question, state=None, history=()):
    answer = places.read(question, state or {}, list(history))
    return answer.reply.text if answer else ""


async def test_the_hours_used_here_are_the_librarys_own():
    hours = library.facts()
    assert (hours["weekdays"], hours["weekends"], hours["reading_hall"]) == (WEEK, END, HALL)


# ---- the library ----
@pytest.mark.parametrize("question, lead, shown, hidden", [
    ("Is the library open at 7 PM on Sunday?", "No, ", END, WEEK),
    ("Is the library open at 7 in the evening on Sunday?", "No, ", END, WEEK),
    ("Sunday 7 PM ki library open untunda?", "No, ", END, WEEK),
    ("Will the library be open at 11 AM on Saturday?", "Yes, ", END, WEEK),
    ("Is the library open at 7 PM on Monday?", "Yes, ", WEEK, END),
    ("Is the library open at 8:30 PM on weekdays?", "No, ", WEEK, END),
    ("Is the library open at 9 PM?", "No, ", WEEK, "depends"),
    ("Is the library open at 11 AM?", "Yes, ", WEEK, "depends"),
    ("Is the library closed at 9 PM?", "Yes, ", WEEK, "depends"),
    ("Is the library closed on Sunday?", "No, ", END, WEEK),
    ("Is the library open on Sunday?", "Yes, ", END, WEEK),
    ("Is the library open till 9 PM on Monday?", "No, ", "8:00 PM", "4:00 PM"),
    ("Is the library open till 7 PM on Monday?", "Yes, ", "8:00 PM", "4:00 PM"),
    ("Is the library open before 9 AM on Sunday?", "No, ", "opens at **10:00 AM**", WEEK),
    ("Is the library open at 8 AM on Monday?", "Yes, ", WEEK, END),               # the minute it opens
    ("Is the library open at 8 PM on Monday?", "No, ", "closes at **8:00 PM**", END),   # the minute it closes
    ("Can I study in the library at 11 PM?", "No, ", HALL, "until"),
    ("Is the reading hall open at 9 PM on Sunday?", "Yes, ", HALL, END),
    ("Can I study in the reading hall at 11 PM?", "No, ", HALL, END)])
async def test_a_yes_or_no_question_about_the_library_gets_yes_or_no_and_the_hours(question, lead, shown, hidden):
    text = _said(question)
    assert text.startswith(lead) and shown in text and hidden not in text, text


async def test_the_day_is_named_when_the_answer_depends_on_it():
    text = _said("Is the library open at 7 PM?")
    assert text.startswith("It depends on the day.") and WEEK in text and END in text
    assert text.index("open at **7:00 PM**") < text.index(WEEK) < text.index("closed") < text.index(END)


@pytest.mark.parametrize("question", ["Is the library open on Diwali?", "Is the library open on festivals?", "Is the library open on holidays?"])
async def test_a_festival_has_the_hours_of_a_holiday(question):
    text = _said(question)
    assert "on holidays" in text and END in text and WEEK not in text


@pytest.mark.parametrize("question", [
    "Library timings?", "When does the library open?", "What time does the library close on Sunday?", "Is the library open today?",
    "Is the library open 24 hours?", "Is the library open at 7 on Sunday?", "Is the library not open on Sunday?"])
async def test_no_yes_or_no_where_none_was_asked_or_the_time_is_unclear(question):
    """"At 7" can be the morning or the evening: the hours, and no verdict."""
    text = _said(question)
    assert text and not re.match(r"Yes|No\b|It depends", text), text


@pytest.mark.parametrize("question", ["Is the canteen open at 9 PM?", "Is the mess open at 9 PM?", "Is the library and gym open at 7 PM on Sunday?"])
async def test_other_places_are_not_answered_with_library_hours(question):
    assert not _said(question) and not places.library_hours(question)


async def test_the_next_short_question_keeps_the_day_the_time_and_the_place():
    state, history, said = {}, [], []
    for question in ("Is the library open at 7 PM on Sunday?", "And on Monday?", "And at 9 PM?", "And the reading hall?", "When does it close?"):
        answer = places.read(question, state, history)
        said.append(answer.reply.text)
        state = {places.KEY: answer.state(question)}
        history += [{"role": "user", "text": question}, {"role": "model", "text": answer.reply.text}]
    assert [text.split(",")[0] for text in said[:4]] == ["No", "Yes", "No", "Yes"]
    assert "Mondays" in said[1] and "**9:00 PM** on Mondays" in said[2] and "Reading Hall" in said[3]
    assert HALL in said[4] and not said[4].startswith(("Yes", "No"))


async def test_midnight_is_kept_for_the_next_question_too():
    first = "Is the library open at 12 AM?"
    answer = places.read(first, {}, [])
    history = [{"role": "user", "text": first}, {"role": "model", "text": answer.reply.text}]
    assert _said("And on Monday?", {places.KEY: answer.state(first)}, history).startswith("No, the Central Library is closed at **12:00 AM** on Mondays")


# ---- the placement cell ----
@pytest.mark.parametrize("question", [
    "Where is the placement cell?", "where is placement office located", "Which block is the placement cell in?", "placement cell ekkada undi?",
    "placement cell kahan hai?", "How do I reach the training and placement cell?", "where is CSSP?"])
async def test_the_placement_cell_is_found(question):
    answer = placement_answers.read(question, {})
    assert "1st floor of the SRiX Block" in answer.reply.text and answer.reply.sources


@pytest.mark.parametrize("question", [
    "Where is the placement cell and the hostel office?", "Where are CSE students placed?", "Where can I find placement records?",
    "Who heads the placement cell?", "How do I contact the placement cell?"])
async def test_any_other_placement_question_is_left_alone(question):
    answer = placement_answers.read(question, {})
    assert not answer or "SRiX" not in answer.reply.text


async def test_without_the_line_in_the_handbook_no_place_is_named(monkeypatch):
    monkeypatch.setattr(quick_facts, "_lines", lambda *a: [])
    answer = placement_answers.read("Where is the placement cell?", {})
    assert not answer or "floor" not in answer.reply.text


# ---- the fine for ragging ----
FINE = "₹25,000 to ₹1,00,000"


async def test_the_fine_for_ragging_is_said():
    assert quick_facts.answer("What is the fine for ragging?").text.startswith(f"The fine for ragging is **{FINE}**.")
    general = quick_facts.answer("What happens if someone does ragging?").text
    assert FINE in general and "zero tolerance" in general and not general.startswith("The fine")


async def test_a_student_who_is_ragged_gets_help_and_not_a_price():
    text = quick_facts.answer("my seniors are ragging me, what fine will they get?").text
    assert text.startswith("I'm sorry") and "₹" not in text


@pytest.mark.parametrize("question", [
    "Can I see the CSE tuition fee and the fine for ragging together?", "What is the CSE fee and the ragging fine?",
    "What is the hostel fee with the ragging fine?", "What is the CSE fee with the fine for ragging?"])
async def test_the_fine_is_shown_and_the_fee_still_waits_for_the_number(public_chat, question):
    shown = await Chat().say(question)
    assert FINE in shown.text and "please tell me your name first" in shown.text
    assert set(PRICE.findall(shown.text)) == {"₹25,000", "₹1,00,000"}


async def test_the_whole_chat_answers_without_the_model(public_chat):
    assert "1st floor of the SRiX Block" in (await Chat().say("Where is the placement cell?")).text
    assert (await Chat().say("Is the library open at 7 PM on Sunday?")).text.startswith("No, ")
    both = (await Chat().say("Is the library open at 7 PM on Sunday and what is the hostel fee?")).text
    assert both.startswith("No, ") and "please tell me your name first" in both and not PRICE.search(both)


async def test_the_bus_answer_leaves_a_fine_to_its_own_answer():
    assert standing.read("What is the ragging fine and the bus fee?", {}, [], source="typed") is None
    for question in ("What is the bus fee?", "ok fine, what is the bus fee?"):
        assert standing.read(question, {}, [], source="typed")
