"""The question a short reply belongs to (app/sru_agent/open_question.py, docs/116)."""
import pytest

from app.sru_agent import open_question as oq


@pytest.mark.parametrize("text", ["CSE", "B.Tech Mechanical", "mba please", "what about ECE?"])
def test_a_course_and_nothing_else(text):
    assert oq.course_only(text)


@pytest.mark.parametrize("text", ["CSE placements", "What is the CSE fee?", "I got 925 in MPC", "I am asking for my daughter", "hostel"])
def test_a_message_with_a_question_of_its_own_is_left_alone(text):
    assert not oq.course_only(text)
