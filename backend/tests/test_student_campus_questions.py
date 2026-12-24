"""Information-only questions must never create a visit or offer an unwanted call."""
import re

import pytest

from app.sru_agent import config, focused_answers
from tests.test_applicant_context import chat  # noqa: F401


@pytest.mark.parametrize("question", [
    "What time do the college buses leave the campus in the evening?",
    "When does the bus depart from campus after classes?",
])
async def test_a_bus_time_is_never_given(chat, question):
    done = await chat(question, phone=False)
    answer = done["answer"]
    assert not re.search(r"\d[:.]\d\d", answer) and "at the time of joining" in answer
    assert answer.endswith("Which location would you be travelling from?")
    assert done["sources"][0]["document_id"] == "fact.campus.transport"
    assert not done["cards"] and chat.model.calls == 0


def test_missing_transport_source_never_promises_a_departure(monkeypatch):
    from app.sru_agent import standing
    assert standing.read("When do buses leave campus?", {}, [], source="typed")
    assert standing.read("When do city buses leave the station?", {}, [], source="typed") is None
    monkeypatch.setattr(standing.fact_service, "get_fact", lambda key: None)
    assert standing.read("When do buses leave campus?", {}, [], source="typed") is None


@pytest.mark.parametrize(("question", "phrase"), [
    ("Can I visit on Sunday? Just information, no booking.", "Sunday"),
    ("What documents should I bring for a campus visit?", "document list"),
    ("Can we visit campus this Saturday?", "Saturday"),
    ("What are the admissions office timings?", "opening hours"),
])
async def test_check_before_travelling(chat, question, phrase):
    reply = await chat(question, phone=False)
    phone = config.ADMISSIONS_PHONE if "office" in question else config.CAMPUS_VISIT_PHONE
    assert phrase in reply["answer"] and phone in reply["answer"]
    assert "callback" not in reply["answer"].lower() and "23:59" not in reply["answer"]
    assert not (await chat.state()).get("pending_action") and chat.model.calls == 0


@pytest.mark.parametrize("question", [
    "Can we visit campus on Sunday and get a callback?",
    "What documents should I upload for admission?",
    "Book my campus visit on Saturday",
])
def test_leave_actions_and_other_documents_to_existing_flows(question):
    assert focused_answers.read(question, [], source="typed") is None


async def test_club_continuation_uses_the_approved_list(chat):
    dance = await chat("Do you have a dance club?")
    assert "Dance Club" in dance["answer"]
    joining = await chat("How can I join a student club?")
    assert "Dance Club" in joining["answer"] and "Student Affairs" in joining["answer"]
    assert "July" not in joining["answer"] and chat.model.calls == 0


def test_library_hours_and_event_dates_use_only_relevant_context():
    def follow(previous, message):
        return focused_answers.read(message, [{"role": "user", "text": previous}], source="typed")

    question = "Is it open on Sundays too?"
    assert "10:00 AM to 4:00 PM" in follow("Please switch back to English. What is the library opening time?", question).text
    assert follow("Is the admissions office open?", question) is None
    answer = follow("Tell me about Sparkrill.", "When is the next fest?")
    assert "Sparkrill" in answer.text and "26 January 2027" in answer.text
    assert follow("Where is SRU?", "When is the next fest?") is None


def test_hostel_questions_keep_their_scope():
    for message in ("హాస్టల్‌లో వైఫై ఉందా?", "हॉस्टल में वाईफाई है?", "Hostel lo wifi undha?"):
        wifi = focused_answers.read(message, [], source="typed")
        assert "24x7 Wi-Fi" in wifi.text and wifi.sources
    meal = focused_answers.read("What meals are served in the hostel?", [], source="typed")
    assert "typical lunch" in meal.text
    veg = focused_answers.read("Is there a separate vegetarian mess?", [], source="typed")
    assert "can’t confirm a separate vegetarian mess" in veg.text
    stay = focused_answers.read("Where can my parents stay when they visit?", [], source="typed")
    assert "map lists a guest house" in stay.text and "can’t confirm overnight" in stay.text


async def test_support_replies_avoid_unverified_access_and_contradictory_disclaimers(chat):
    access = await chat("Which campus blocks have wheelchair access?")
    assert "verified list" in access["answer"] and config.CAMPUS_VISIT_PHONE in access["answer"]
    support = await chat("Do you offer student counselling for exam stress?")
    assert "free, confidential" in support["answer"] and "verify" not in support["answer"]
    assert chat.model.calls == 0 and support["sources"]
