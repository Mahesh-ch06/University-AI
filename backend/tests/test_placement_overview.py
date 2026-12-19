"""The placement guide and the streamed answer must agree on scope, figures and applicant."""
import json
import uuid
from pathlib import Path

import pytest

from app.services import card_service
from app.sru_agent import agent, campus_guide, memory, placements
from .test_v417_model_first import Recorder, _text


def test_browser_fixture_is_the_real_guide():
    fixture = Path(__file__).resolve().parents[2] / "frontend/e2e/fixtures/placement-guide.json"
    assert campus_guide.read("placements", {}).card == json.loads(fixture.read_text(encoding="utf-8"))


def test_figures_follow_the_active_source_and_do_not_fall_back_to_examples(monkeypatch):
    card = card_service.PLACEMENT_EXCELLENCE_CARD
    monkeypatch.setitem(card, "stats", [{"label": "Recruiters", "value": "test-count"}])
    highlights = placements.highlights("overview")
    assert highlights["recruiters"] == "test-count" and "offers" not in highlights
    assert "test-count" in placements.single_stat("How many recruiters?", None, structured=False)
    monkeypatch.setattr(placements.fact_service, "retrieve", lambda *a, **kw: [])
    assert not campus_guide.read("Placement record", {})


async def ask(message, *, sid=None, source="typed", answer="SRU offers career training."):
    sid = sid or uuid.uuid4().hex
    events = [e async for e in agent.run_agent(message, sid, "placements", source=source,
                                               client=Recorder([_text(answer)]), require_contact_details=True)]
    done = events[-1]
    assert done["type"] == "done"
    assert done["answer"] == "".join(e["delta"] for e in events if e["type"] == "token")
    assert done["answer"] == (await memory.get_history(sid, "placements"))[-1]["text"]
    return done


@pytest.mark.parametrize("source", ["typed", "button"])
async def test_overview_omits_duplicate_numbers_and_remembers_branch(source):
    sid = uuid.uuid4().hex
    await memory.update_conversation_state(sid, "placements", active_program="btech_ece")
    done = await ask("How are placements at SRU?", sid=sid, source=source,
                     answer="SRU reports 1,300+ job offers and 150+ recruiters. Which branch are you considering?")
    card, = done["cards"]
    assert card["view"] == "overview"
    assert card["highlights"]["includes_internships"] and card["highlights"]["offers"] == "1,300+"
    assert len(card["groups"]) == 2 and card["poster"]["image_url"] == "/placements-three-years.png"
    lead, question = done["answer"].split("\n\n")
    assert len(lead.split()) < 45 and not any(s in lead for s in ("1,300", "150+", "LPA"))
    assert "ECE" in question and question.endswith("?") and "branch" not in question
    follow = await ask("How many paid internships?", sid=sid)
    assert "ECE" in follow["answer"] and not follow["cards"]


@pytest.mark.parametrize("question, expected", [
    ("How many recruiters visit campus?", "150+"), ("Total job offers?", "1,300+"),
    ("How many paid internships?", "3,500+"), ("What was the highest package in 2025?", "₹46.38 LPA"),
    ("Highest package?", "₹51 LPA"), ("Recruiter count?", "150+"),
])
async def test_single_stat_has_no_card_and_does_not_use_up_the_poster(question, expected):
    sid = uuid.uuid4().hex
    done = await ask(question, sid=sid)
    assert f"**{expected}" in done["answer"] and done["answer"].endswith("?")
    assert not done["cards"]
    assert "placement_highlights" not in card_service.get_session_shown_cards(f"{sid}:placements")


async def test_scoped_question_is_never_answered_with_university_numbers():
    done = await ask("What is the average package for B.Tech CSE?",
                     answer="I can’t verify a CSE average. Which branch are you interested in?")
    assert "CSE" in done["answer"] and "Which branch" not in done["answer"]
    assert [card["type"] for card in done["cards"]] == ["counsellor_update"]
    assert "LPA" not in done["answer"] and not done["tools_used"]


@pytest.mark.parametrize("question", ["What is the average package?", "Current engineering average package?",
                                      "What is the average salary at SRU?", "Avg CTC?"])
async def test_average_uses_current_engineering_range_without_a_card(question):
    done = await ask(question,
                     answer="SRU’s website lists 6.5 LPA. The engineering presentation reports **6 LPA**.")
    assert not done["cards"]
    assert "**₹8–8.5 LPA**" in done["answer"] and "engineering" in done["answer"]
    assert "6.5 LPA" not in done["answer"] and "6 LPA" not in done["answer"]
    assert placements.PACKAGES in {source["document_id"] for source in done["sources"]}


async def test_average_followup_after_placement_tile():
    sid = uuid.uuid4().hex
    overview = await ask("Tell me about placements at SRU", sid=sid, source="button")
    reply = await ask("And what is the average package?", sid=sid)
    assert overview["cards"][0]["highlights"]["average"] == "₹8–8.5 LPA"
    assert "**₹8–8.5 LPA**" in reply["answer"] and not reply["cards"]


def test_engineering_range_is_read_at_delivery_and_needs_both_bounds(monkeypatch):
    data = placements.fact_service.get_fact(placements.PACKAGES).metadata
    monkeypatch.setitem(data, "average_lpa_max", 9.25)
    assert placements.highlights("overview")["average"] == "₹8–9.25 LPA"
    assert "₹8–9.25 LPA" in placements.single_stat("Average package?", None, structured=False)
    assert any(s["value"] == "₹8–9.25 LPA" for s in card_service.placement_card()["stats"])
    monkeypatch.delitem(data, "average_lpa_min")
    assert "average" not in placements.highlights("overview")
    assert not placements.single_stat("Average package?", None, structured=True)
    assert not any(s["label"] == "Average Package" for s in card_service.placement_card()["stats"])


async def test_years_view_has_no_general_statistics_or_directory():
    done = await ask("Highest package by year")
    card, = done["cards"]
    assert card["view"] == "years" and not card["groups"]
    assert set(card["highlights"]) == {"years", "includes_internships"}
    assert [row["year"] for row in card["highlights"]["years"]] == ["2026", "2025", "2024"]


@pytest.mark.parametrize("question", [
    "Average ECE package?", "Average package in 2025?", "Average hostel fee?", "Average at Amazon?", "Placement rate?", "How many students were placed?",
    "What about 2023 placements?", "How many internships at Microsoft?", "Placement fees?",
    "How many job offers did CSE receive?", "Does SR University guarantee placements?",
])
def test_scoped_questions_do_not_trigger_a_public_statistic(question):
    assert not placements.overview(question)
    assert not placements.single_stat(question, "placements", structured=True)
    assert not campus_guide.read(question, {"active_topic": "placements"})


@pytest.mark.parametrize("message", [
    "Can you give me an overview of placements?", "SRU placement details", "Placements at SR University Warangal",
])
def test_common_overview_requests(message):
    assert campus_guide.read(message, {}).card["view"] == "overview"


def test_a_new_question_after_placements_does_not_inherit_a_placement_followup():
    for message in ("How many hostel rooms are there?", "Average fees?", "Admissions for 2027?"):
        assert not placements.is_placement(message, "placements")
