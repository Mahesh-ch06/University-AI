"""The attendance rule after the university's answer of 2 January 2027 (docs/136): 75%, with at most 10% excused, and
nothing about attendance in an answer to another question."""
import re
from pathlib import Path

import pytest

from app.services import suggestion_service
from app.services.prompt_service import load_prompt
from app.sru_agent import details_forms, focused_answers, followups, next_question, prompt, quick_facts, responses, tools

HANDBOOK = Path(__file__).resolve().parents[1] / "data" / "handbook"
ABOUT_IT = re.compile(r"attendance|condon|\b75\s?%|\b65\s?%", re.I)


@pytest.mark.parametrize("question", [
    "What is the attendance rule?", "minimum attendance?", "How much attendance do I need?", "Is 75% attendance compulsory?",
    "What is the attendance rule for Agriculture?", "attendance entha kavali?",
])
def test_the_rule_is_75_percent_with_at_most_10_percent_excused(question):
    text = quick_facts.answer(question).text
    assert "at least **75% attendance**" in text and "up to **10%**, so **65%** is the lowest" in text
    assert "25%" not in text and "Agriculture" not in text


@pytest.mark.parametrize("question,start", [
    ("Is 80% attendance enough?", "Yes, **80%** is enough"), ("Is 65% attendance enough?", "No, **65%** is not enough"),
    ("Is 60% attendance enough?", "No, **60%** is not enough"),
])
def test_a_students_own_figure_still_gets_yes_or_no(question, start):
    text = quick_facts.answer(question).text
    assert text.startswith(start) and "25%" not in text
    assert ("can only consider **65%** or more" in text) == ("60%" in question)


def test_the_training_before_placements_keeps_its_own_rule():
    assert quick_facts.answer("Is 100% attendance needed for placements?") is None
    assert "90%" in focused_answers.read("What is the minimum CRT attendance?", [], source="typed").text


@pytest.mark.parametrize("question", [
    "What is the exam pattern?", "How are exams held?", "Is there a backlog exam?", "Hostel rules?", "What are the library timings?",
])
def test_other_quick_answers_do_not_bring_it_up(question):
    answer = quick_facts.answer(question)
    assert answer is None or not ABOUT_IT.search(" ".join([answer.text, *answer.chips]))


@pytest.mark.parametrize("question", ["What is the exam pattern?", "How does grading work?", "What is CGPA?", "How many credits do I need?"])
def test_no_question_or_button_offers_it(question):
    assert next_question.choose(question, "Each course is assessed in two parts.", {}) is None
    assert not any(ABOUT_IT.search(chip) for chip in suggestion_service.ACADEMIC_SUGGESTIONS)


def test_the_longer_ready_answers_leave_it_out():
    assert not ABOUT_IT.search(" ".join([responses._ACADEMIC_EVALUATION_TEXT, *responses._ACADEMIC_EVALUATION_CHIPS]))
    assert "attendance" not in Path(followups.__file__).read_text(encoding="utf-8").split('"academics": [')[1].split("]")[0].lower()


def test_the_model_is_told_to_leave_it_out():
    rule = "NO UNASKED ATTENDANCE RULE"
    assert rule in prompt.build_dynamic_suffix(handbook_passages="A minimum of 75% attendance in each course.")
    for other in ("The library is open from 8 AM.", "Hostel: biometric attendance before 9:30 PM.", "", None):
        assert rule not in prompt.build_dynamic_suffix(handbook_passages=other)
    assert "only when the student asks about it" in load_prompt("system")


@pytest.mark.parametrize("text,told", [("A minimum of 75% attendance in each course.", True), ("The library is open from 8 AM.", False)])
async def test_the_rule_also_goes_with_a_search_the_model_makes(monkeypatch, text, told):
    async def found(query):
        return [{"title": "Regulations", "text": text}]
    monkeypatch.setattr(tools, "_knowledge_search", found)
    result = await tools.tool_search_university_info({"query": "academic rules"}, {})
    assert result["status"] == "ok" and ("NO UNASKED ATTENDANCE RULE" in result["note"]) == told


@pytest.mark.parametrize("question,number", [
    ("attendance entha kavali?", False), ("minimum attendance entha?", False), ("kitni attendance chahiye?", False),
    ("How much attendance do I need?", False), ("credits entha kavali?", False), ("CGPA entha undali?", False),
    ("CSE fee entha?", True), ("hostel entha?", True), ("entha avutundi CSE ki?", True), ("attendance and CSE fee entha?", True),
])
def test_how_much_attendance_is_not_a_price_question(question, number):
    assert details_forms.needs_phone(question) is number


def test_every_handbook_page_says_the_same():
    for page in HANDBOOK.glob("*.md"):
        text = page.read_text(encoding="utf-8")
        assert not re.search(r"10%\s*(?:to|–|-)\s*25%", text), page.name
