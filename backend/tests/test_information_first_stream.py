"""Regressions through the widget's HTTP/SSE entry point, using isolated sessions."""
import json
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.sru_agent import agent, fact_service, memory, router, semantic_router, tools
from tests.test_agent_loop import FakeClient, _call, _text

app = FastAPI()
app.include_router(router.router)
CAMPUS = ("I'm new to SR University and curious to explore the campus. "
          "Can you tell me about the campus facilities, student life, c")


@pytest.fixture(autouse=True)
def isolate_stream_hooks(monkeypatch):
    # Other HTTP suites can register database hooks globally on this router.
    monkeypatch.setattr(router, "_conversation_resolver", None)
    monkeypatch.setattr(router, "_on_turn_complete", None)


async def session():
    sid, cid = str(uuid4()), str(uuid4())
    await memory.update_profile(sid, name="Test Student", phone="9000000001")
    return sid, cid


async def send(ids, message, source="typed"):
    sid, cid = ids
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/v1/agent/stream", json={
            "session_id": sid, "conversation_id": cid, "message": message, "source": source})
    response.raise_for_status()
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    assert events[0]["type"] == "start" and events[-1]["type"] == "done"
    return events[-1]


@pytest.mark.asyncio
@pytest.mark.parametrize(("message", "subjects"), [
    (CAMPUS, ["Campus facilities", "Student life"]),
    ("Could you describe hostels and placements?", ["Hostels", "Placements"]),
    ("Tell me about admissions, fees and scholarships.", ["Admissions", "Fees", "Scholarships"]),
    ("What's the faculty like?", ["Faculty"]),
    ("I want to learn about campus housing and career support.", ["Hostels", "Placements"]),
    ("Describe student clubs, tuition fees and teaching staff", ["Student life", "Fees", "Faculty"]),
])
async def test_answer_each_broad_subject_from_its_source(message, subjects):
    ids = await session()
    result = await send(ids, message)
    assert [s["title"] for s in result["sources"]] == subjects
    for source in result["sources"]:
        fact = fact_service.get_fact(source["document_id"])
        assert fact.statement in result["answer"]
        assert source["page_url"] == fact.source
        assert source["page_url"].startswith(("https://sru.edu.in/", "https://admission.sru.edu.in/"))
        assert fact.metadata["followup"] in result["suggestions"]
    assert not result["tools_used"]
    assert not (await memory.get_conversation_state(*ids)).get("pending_action")
    if message == CAMPUS:
        assert "cut off" in result["answer"] and "virtual tour" not in result["answer"].lower()


@pytest.mark.asyncio
async def test_side_question_during_form_keeps_the_next_step():
    ids = await session()
    intake = {"waiting_for": "form", "program": "btech_cse", "counsellor_mode": True}
    await memory.update_conversation_state(*ids, fee_intake=intake)
    result = await send(ids, CAMPUS)
    state = await memory.get_conversation_state(*ids)
    assert state["fee_intake"] == intake and not state.get("pending_action")
    assert "central library" in result["answer"] and "clubs" in result["answer"]
    assert agent.fee_journey.RESUME in result["suggestions"]


@pytest.mark.asyncio
async def test_mixed_request_delays_callback_until_student_selects_it(monkeypatch):
    from unittest.mock import AsyncMock
    save = AsyncMock(return_value={"id": str(uuid4())})
    monkeypatch.setattr(tools, "_lead_saver", save)
    ids = await session()
    info = await send(ids, "Tell me about placements and then call me")
    assert "Career Guidance Cell" in info["answer"]
    assert info["suggestions"][0].lower() == "call me"
    save.assert_not_awaited()
    await send(ids, info["suggestions"][0], "button")
    save.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("message", ["How does a visit callback work?", "Someone mentioned a campus visit.",
                                     "Someone mentioned a callback.",
                                     "What if a counsellor calls about hostel fees?"])
async def test_incidental_actions_cannot_execute_even_if_model_requests_them(monkeypatch, message):
    ids = await session()
    from unittest.mock import AsyncMock
    save = AsyncMock()
    monkeypatch.setattr(tools, "_lead_saver", save)
    model = FakeClient([_call("request_campus_visit_callback", consent=True),
                        _text("You can ask admissions about visit arrangements.")])
    monkeypatch.setattr(agent, "get_client", lambda: model)
    result = await send(ids, message)
    assert any(t["status"] == "not_requested" for t in result["tools_used"])
    save.assert_not_awaited()
    assert not (await memory.get_conversation_state(*ids)).get("pending_action")


@pytest.mark.asyncio
async def test_incomplete_question_and_explicit_visit_have_distinct_outcomes():
    ids = await session()
    clarification = await send(ids, "Can you explain")
    assert "?" in clarification["answer"] and not clarification["tools_used"]
    tour = await send(ids, "campus tour", "button")
    assert "Virtual Tour" in tour["answer"] and "In-Person Visit" in tour["answer"]
    visit = await send(ids, "schedule campus visit", "button")
    assert "admissions team" in visit["answer"].lower() and "confirm" in visit["answer"].lower()


@pytest.mark.asyncio
async def test_mixed_specific_question_retrieves_each_part_and_allows_fee_lookup(monkeypatch):
    ids = await session()
    message = "What is B.Tech CSE tuition? Who teaches in the CSE department?"
    queries = []
    async def search(query):
        queries.append(query.lower())
        return []
    monkeypatch.setattr(tools, "_knowledge_search", search)
    model = FakeClient([_text("Which year of tuition and which subject in CSE are you interested in?")])
    monkeypatch.setattr(agent, "get_client", lambda: model)
    result = await send(ids, message)
    assert result["answer"] and len(model.requests) == 1
    assert any("tuition" in q and "teaches" not in q for q in queries)
    assert any("teaches" in q and "tuition" not in q for q in queries)
    assert "calculate_fee" in tools.select_tools_for_message(message, read_only=True)


def test_noun_list_with_qualifiers_retains_both_retrieval_targets():
    parts = semantic_router.decompose_multi_questions("Tell me about hostel rules and scholarship requirements")
    assert parts == ["hostel rules", "scholarship requirements"]


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["Check my eligibility for B.Tech CSE", "Calculate my scholarship for B.Tech CSE"])
async def test_requested_personal_check_can_open_its_board_step(monkeypatch, action):
    ids = await session()
    model = FakeClient([_call("start_guided_check", program="B.Tech CSE")])
    monkeypatch.setattr(agent, "get_client", lambda: model)
    result = await send(ids, action)
    assert "board" in result["answer"].lower()
    assert (await memory.get_conversation_state(*ids))["fee_intake"]["waiting_for"] == "board"


@pytest.mark.asyncio
async def test_specific_information_and_visit_offers_the_action_with_default_chip_settings(monkeypatch):
    from app.services import app_settings
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="questions_only")
    model = FakeClient([_text("The university lists indoor and outdoor sports facilities.")])
    monkeypatch.setattr(agent, "get_client", lambda: model)
    ids = await session()
    done = await send(ids, "Which sports can I play between lectures? Then book a campus visit.")
    assert "sports facilities" in done["answer"]
    assert any("book a campus visit" in chip.lower() for chip in done["suggestions"])
    assert not (await memory.get_conversation_state(*ids)).get("pending_action")


def test_tour_phrase_inside_question_is_not_a_tour_selection():
    from app.sru_agent.intents import classify_agent_intent
    for question in ("Can I see the campus facilities list?", "Before I take a tour, what are hostel rules?"):
        assert classify_agent_intent(question) != "CAMPUS_TOUR_DISPATCH"
    assert classify_agent_intent("I'd like to see the campus!") == "CAMPUS_TOUR_DISPATCH"
