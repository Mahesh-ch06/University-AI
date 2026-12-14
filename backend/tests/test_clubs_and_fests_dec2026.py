"""Clubs and fests in detail (owner's descriptions of 14 Dec 2026, handbook 19)."""
from pathlib import Path

import pytest

from app.sru_agent import campus_life
from scripts.ingest_handbook_docs import HANDBOOK_DOCS

BACKEND = Path(__file__).resolve().parents[1]
HANDBOOK = BACKEND / "data/handbook/19_clubs_and_fests_details_dec2026.md"


def test_the_handbook_file_is_registered_with_its_source_metadata():
    doc = next(d for d in HANDBOOK_DOCS if d["file"] == HANDBOOK.name)
    assert doc["department"] == "Student Affairs" and doc["effective_date"].year == 2026
    text = HANDBOOK.read_text()
    for name in ("Google Developer Club", "Startup & Innovation Club", "GeeksforGeeks Club", "AI/ML Club",
                 "Coding Club", "Data Science Club", "Cyber Security Club", "Technical Hackathons",
                 "Pragathi Project Expo", "SparkRill", "Navadhara", "Lumina", "Swagatham"):
        assert f"### {name}" in text, name


@pytest.mark.parametrize("message, club, detail", [
    ("tell me about the coding club", "Coding Club", "weekly practice sessions"),
    ("is there a cyber security club?", "Cyber Security Club", "Capture the Flag"),
    ("what does the data science club do", "Data Science Club", "Kaggle-style challenges"),
    ("gfg club", "GeeksforGeeks Club", "technical interviews and placements"),
    ("google developers club", "Google Developers Club", "Android, Flutter, Firebase"),
    ("startup club", "Startup & Innovation Club", "Mentorship from founders"),
    ("ai ml club", "AI & ML Club", "TensorFlow and PyTorch"),
])
def test_a_club_question_gets_the_club_details(message, club, detail):
    assert campus_life.topic(message) == "clubs"
    text = campus_life.answer("clubs", message).text
    assert f"**{club}**" in text and detail in text


def test_a_club_without_details_keeps_its_one_line_description():
    text = campus_life.answer("clubs", "is there a yoga club?").text
    assert "**Yoga Club**" in text and "•" not in text.split("Other")[0]


def test_campus_security_is_still_not_a_club_question():
    assert campus_life.topic("is the campus security good") is None


@pytest.mark.parametrize("message, event_id, detail", [
    ("what is lumina", "lumina", "DJ nights"),
    ("tell me about sparkrill", "sparkrill", "fashion shows"),
    ("what is navadhara", "navadhara", "traditions, heritage and diversity"),
    ("swagatham", "swagatham", "welcome for freshers"),
    ("what is pragathi", "pragathi", "industry guests"),
    ("hackathons at sru", "hackathon", "rapid prototyping"),
])
def test_an_event_question_gets_the_event_details(message, event_id, detail):
    assert campus_life.topic(message) == "event:" + event_id
    text = campus_life.answer("event:" + event_id, message).text
    assert detail in text
    # the admin's own summary still leads the answer
    summary = next(e["summary"] for e in campus_life.events() if e["id"] == event_id)
    assert text.index(summary) < text.index(detail)
