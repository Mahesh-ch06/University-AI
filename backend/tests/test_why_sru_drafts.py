"""SRU's six "Why choose SRU?" drafts (22 Dec 2026) and the sports, canteen and late-night food update.

The drafts are the one fixed answer SRU asked for: one draft per answer, word for word, another one on each new
ask so none repeats until all six are shown. Sports, canteen and late-night food come from verified_facts.json.
"""
import json
import uuid
from pathlib import Path

import pytest

from app.sru_agent import (
    agent,
    campus_facts,
    campus_life,
    focused_answers,
    memory,
    why_sru,
)
from tests.journeys import only_the_tour

TILE = "Why should I choose SR University?"
RENDERED = {why_sru.render(d) for d in why_sru.drafts()}


@pytest.mark.parametrize("question", [
    TILE, "Why choose SRU?", "why should i choose sru", "Why to choose SR University?", "why only sru",
    "Why SRU?", "why sru", "Why should I join SRU?", "Why should we choose SR University for my son?",
    "Why should I choose SRU over other colleges?", "reasons to choose SRU", "why should you choose sr university",
])
def test_why_questions_get_a_draft(question):
    assert why_sru.asks(question)


@pytest.mark.parametrize("question", [
    "why sru for cse fees", "tell me about sru", "is sru good", "why?", "why sru is better than vit",
    "what makes sru special", "why not sru", "Why choose SRU for B.Tech CSE?", "why choose sru or kl university",
    "Should I choose SRU?", "Why SRU for MBA?",
])
def test_other_questions_keep_their_own_route(question):
    assert not why_sru.asks(question)


def test_the_six_drafts_are_stored_word_for_word():
    data = json.loads(why_sru.DATA.read_text())
    assert data["provided_on"] == "2026-12-22" and len(data["drafts"]) == 6
    assert all(len(d["points"]) == 10 and d["title"] and d["intro"] for d in data["drafts"])
    first = why_sru.render(data["drafts"][0])
    assert first.startswith("### Why Choose SR University\n\n") and "\n- QS Asia University Rankings 2027" in first


@pytest.mark.asyncio
async def test_tile_and_typed_asks_rotate_across_conversations():
    """The bag belongs to the student's session, not to one chat (more in tests/test_why_sru_protected.py)."""
    sid = f"why-{uuid.uuid4().hex[:10]}"
    first = [e async for e in agent.run_agent(TILE, sid, source="button")][-1]
    second = [e async for e in agent.run_agent("why only sru", sid, first["conversation_id"])][-1]
    third = [e async for e in agent.run_agent("Why choose SRU?", sid)][-1]           # a new conversation
    answers = [d["answer"] for d in (first, second, third)]
    assert all(a in RENDERED for a in answers) and len(set(answers)) == 3
    assert not (first["sources"] or first["suggestions"]) and first["protected"] == why_sru.KIND
    assert only_the_tour(first["cards"])
    assert first["_provenance"]["document_id"] == why_sru.SOURCE["document_id"]      # kept with the saved message
    assert (await memory.get_profile(sid))[why_sru.PROFILE_KEY]["last"] in range(1, 7)


def test_sports_use_the_block_3_update():
    text = campus_facts.sports_sentence()
    assert text.startswith("The facilities include a wide range of indoor and outdoor sports such as Cricket, "
                           "Football, Basketball, Volleyball, Tennis, Badminton, Kho-Kho, Kabaddi, Throwball, "
                           "Table Tennis, Chess and Carrom.")
    assert "Block 3" in text
    where = focused_answers.read("Where is the gym?", [], source="typed")
    assert where and "beside Block 1" in where.text and "Block 3" not in where.text      # SRU, 23 Dec 2026
    for question in ("Can I play kho kho?", "is there throwball", "Do you have carrom?"):
        reply = focused_answers.read(question, [], source="typed")
        assert reply and reply.text.startswith("Yes, SRU has"), question


def test_no_answer_or_source_keeps_the_old_block_1_location():
    for path in ("01_campus_life_and_facilities.md", "15_events_clubs_and_student_life_nov2026.md"):
        text = (Path(__file__).parents[1] / "data" / "handbook" / path).read_text()
        assert "behind Block-1" not in text and "Block 3" in text
    facts = json.loads((why_sru.DATA.parent / "verified_facts.json").read_text())["facts"]
    sports = next(f for f in facts if f["fact_id"] == "fact.campus.sports")
    assert "Block-1" not in json.dumps(sports) and sports["metadata"]["location"] == "beside Block 3"


def test_canteen_and_midnight_food():
    canteen, late = campus_facts.canteen(), campus_facts.late_night()
    assert "non-vegetarian" in canteen and "Hyderabadi chicken dum biryani" in canteen
    assert "midnight" in late and "doorstep" in late and "SRU canteen" in late
    for question in ("can I get food at midnight in hostel?", "late night food for hostel students",
                     "can hostellers order food at night?"):
        answer = campus_life.answer("food", question)
        assert answer and "midnight" in answer.text and "doorstep" in answer.text, question
    assert "biryani" in campus_life.answer("food", "is non veg available in the canteen?").text
    assert "midnight" in campus_life.answer("hostel_life", "how is hostel life").text


def test_answers_drop_the_details_when_the_fact_expires(monkeypatch):
    monkeypatch.setattr(campus_facts, "_metadata", lambda *a: {})
    assert campus_facts.sports_sentence() == "" and campus_facts.late_night() == ""
    text = campus_life.answer("food", "tell me about food").text
    assert "midnight" not in text and "4,000-seat" in text


def test_hostel_food_questions_give_the_model_the_canteen_and_midnight_facts():
    """"Can I get food at midnight in the hostel?" goes to the hostel guide; it must carry SRU's update, or the model
    says meals are only at fixed times."""
    from app.sru_agent import campus_guide
    guide = campus_guide.for_chat("can I get food at midnight in the hostel?", {}, typed=True, mixed_fees=False)
    assert guide and guide.topic == "hostel"
    assert "SRU canteen and midnight food" in guide.passage and "doorstep" in guide.passage
    rooms = campus_guide.for_chat("what rooms are there in the hostel?", {}, typed=True, mixed_fees=False)
    assert rooms is None or "midnight" not in rooms.passage


def test_non_veg_question_names_the_canteen():
    reply = focused_answers.read("is there non veg food", [], source="typed")
    assert reply and "Hyderabadi chicken dum biryani" in reply.text and campus_facts.FOOD_SOURCE in reply.sources
    separate = focused_answers.read("is there a separate veg mess in the hostel?", [], source="typed")
    assert separate is None or "biryani" not in separate.text
