"""Five department clubs that are not on the official clubs page still run (SR University, 1 January 2027; docs/129)."""
import pytest

from app.sru_agent import campus_life, focused_answers, knowledge


@pytest.mark.parametrize("question, name, department", [
    ("Is there a robotics club?", "Robotics Club", "Mechanical Engineering"),
    ("do you have SAE?", "SAE Collegiate Club", "Mechanical Engineering"),
    ("tell me about electraify club", "ElectrAIfy Club", "Electrical & Electronics Engineering"),
    ("iot club undha", "Byte Optimizers Club", "Electronics & Communication Engineering"),
    ("any club for agriculture students?", "AGRIGYAN", "School of Agriculture"),
])
def test_a_department_club_is_confirmed(question, name, department):
    key = campus_life.topic(question)
    text = campus_life.answer(key, question).text
    assert text.startswith("Yes, SR University has") and f"**{name}**" in text and department in text
    assert "can’t confirm" not in text and "the **AGRIGYAN**" not in text


def test_mechanical_names_both_clubs_and_the_note_does_not_count_them_among_the_39():
    ans = campus_life.answer("clubs", "clubs for mechanical students")
    assert "**SAE Collegiate Club:**" in ans.text and "**Robotics Club:**" in ans.text
    assert "There are also 39 clubs" in ans.text and "among SR University's 39 clubs" not in ans.text + ans.note and "also has 39 clubs" in ans.note


@pytest.mark.parametrize("question", [
    "do you have robotics?", "is there robotics and automation in btech", "Is there a robotics lab?",
    "is there an agriculture course?", "is there agriculture at sru", "is there ece at sru?",
])
def test_a_programme_or_a_lab_is_not_read_as_a_club(question):
    assert campus_life.topic(question) is None
    assert all(c[0] != "department" for c in campus_life.find_clubs(question))


def test_how_to_join_goes_to_the_club_just_named():
    shown = campus_life.answer("clubs", "Is there a robotics club?").text
    reply = focused_answers._club_reply("how can i join it?", "", shown)
    assert "**Robotics Club**" in reply.text and "SAE" not in reply.text


def test_the_total_stays_the_official_one_and_the_lists_name_the_five():
    assert campus_life.CLUBS_TOTAL == 39
    knowledge._ensure_loaded()
    clubs = "\n".join(c["text"] for c in knowledge._chunks if "Department clubs, besides these 39" in c["text"])
    for name in ("SAE Collegiate", "Robotics", "ElectrAIfy", "Byte Optimizers", "AGRIGYAN"):
        assert name in campus_life._CLUBS_TEXT and name in campus_life.clubs_facts() and name in clubs.replace("\n", " ")
    assert "We can’t confirm whether SR University has a **Chess** club yet." in campus_life.answer("clubs", "is there a chess club?").text
