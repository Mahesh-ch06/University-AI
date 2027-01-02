"""Public conversation routes, with a scripted provider and no live lead writes."""
import pytest

from app.sru_agent import fees, focused_answers, memory, placements
from tests.test_applicant_context import chat  # noqa: F401


async def test_raw_score_board_course_then_merit(chat):
    await memory.update_profile(chat.sid, name="Mahesh Kumar", phone="9876543210", welcome_actions_shown=True)
    first = await chat("I got 900 marks in intermediate")
    assert "Mahesh" in first["answer"] and "900" in first["answer"] and "%" not in first["answer"]
    total = await chat("Out of 1000")
    assert "90%" in total["answer"] and "board" in total["answer"] and "Mahesh" not in total["answer"]
    assert "programme" in (await chat("TSBIE", source="button"))["answer"]
    course = await chat("Can I join B.Tech CSE?")
    assert "90%" in course["answer"] and "subjects" in course["answer"]
    assert "MPC" in (await chat("MPC", source="button"))["answer"]
    merit = await chat("Will I get a scholarship?")
    rate = fees.scholarship_for("btech_cse", 90, "state_board")["percent"]
    assert f"{rate}% tuition scholarship" in merit["answer"] and "90%" in merit["answer"]
    assert chat.model.calls == 0


async def test_program_supplied_before_board_in_merit_check(chat):
    await chat("I scored 900 marks in Intermediate. What scholarship can I get?")
    reply = await chat("B.Tech CSE")
    assert "board" in reply["answer"] and "CSE" in reply["answer"]
    result = await chat("State Board")
    assert "90%" in result["answer"] and "tuition scholarship" in result["answer"]
    assert "B.Tech CSE" in result["answer"] and chat.model.calls == 0


async def test_minimum_is_not_a_scholarship_or_offer(chat):
    await chat("I got 55%")
    await chat("Intermediate")
    course = await chat("CSE")
    assert "55%" in course["answer"] and course["answer"].count("55%") == 1
    assert "MPC" in course["answer"] and "subjects" in course["answer"]
    final = await chat("MPC")
    assert "academic requirements" in final["answer"] and "document" in final["answer"]
    result = await chat("Will I get a scholarship?")
    assert "below" in result["answer"] and "academic minimum" in result["answer"]


@pytest.mark.parametrize("reply", ["90%", "it is 90 percent", "500"])
async def test_percentage_for_other_boards_and_interrupted_clarification(chat, reply):
    await chat("I got 450 marks")
    answer = await chat("CBSE")
    assert "What percentage" in answer["answer"] and "maximum" not in answer["answer"]
    assert "90%" in (await chat(reply))["answer"]
    await chat("I got 650 marks in Intermediate")
    await chat("Do you have a music club?")
    assert not (await chat.state()).get("merit_step")
    assert "650" not in (await chat("CBSE"))["answer"]


@pytest.mark.parametrize("name", ["dance", "music", "sports", "photography", "coding", "design"])
async def test_followup_names_the_single_club_then_switches(chat, name):
    first = await chat(f"Do we have any {name} club?", phone=False)
    assert "Club" in first["answer"] and first["sources"]
    second = await chat("What do they do?", phone=False)
    assert "Club" in second["answer"]
    join = await chat("How can I join it?", source="button", phone=False)
    assert "Student Affairs" in join["answer"] and "Club" in join["answer"]
    await chat("Library timings", phone=False)
    sun = await chat("On Sundays?", phone=False)
    assert "Sundays" in sun["answer"] and "Club" not in sun["answer"]
    assert chat.model.calls == 0


async def test_do_not_invent_a_club_or_shift_to_a_different_club(chat):
    first = await chat("Do we have any architecture club?")
    assert "SR University hasn’t confirmed" in first["answer"] and "Architecture Club" in first["answer"]
    assert "active this semester" in first["answer"] and "published list" not in first["answer"]
    assert not first["cards"]                      # an everyday question: no call is offered for it
    join = await chat("How do I join it?")
    assert "SR University hasn’t confirmed" in join["answer"] and "Student Affairs" in join["answer"]
    assert not join["cards"]
    assert "Designing" not in join["answer"]
    assert focused_answers.read("How can I join it?", [], source="typed") is None


async def test_category_specific_rankings_are_scannable_and_grounded(chat):
    data = await chat("What are SRU rankings?", phone=False)
    assert data["answer"].count("\n- **") == 6          # global, Asia and national results on their own lines (docs/121)
    assert all(x in data["answer"] for x in ("NIRF", "QS World University Rankings: Asia 2027", "Times Higher Education", "Engineering"))
    assert data["sources"] and chat.model.calls == 0
    assert focused_answers.read("What is my EAPCET rank?", [], source="typed") is None


async def test_public_typed_placement_matches_tile_and_switches_branches(chat):
    first = await chat("Tell me about placement", phone=False)
    tile = await chat("Tell me about placements at SRU", conv="tile", source="button", phone=False)
    assert first["cards"] == tile["cards"] and first["cards"][0]["poster"]
    assert first["answer"] == tile["answer"] and chat.model.calls == 0
    await chat("ECE", phone=False)
    reply = await chat("How about CSE?", phone=False)
    assert "CSE" in reply["answer"] and "ECE" not in reply["answer"] and not reply.get("cards")
    avg = await chat("What is the average package?", phone=False)
    assert "CSE" in avg["answer"] and placements.highlights("overview")["average"] not in avg["answer"]
    await chat("Do you have a music club?", phone=False)
    assert (await chat.state()).get("active_topic") != "placements"


async def test_current_engineering_average_survives_model_outage(monkeypatch):
    import uuid

    from app.sru_agent import agent, config
    from tests.test_v417_model_first import RateLimited

    monkeypatch.setattr(config, "AGENT_RETRY_DELAYS", ())
    events = [e async for e in agent.run_agent("What is the average package?", uuid.uuid4().hex, "avg",
                                               source="typed", client=RateLimited(), require_contact_details=True)]
    result = events[-1]
    assert result["type"] == "done" and not result["cards"]
    assert "**₹8–10 LPA**" in result["answer"] and "engineering" in result["answer"]
    assert placements.PACKAGES in {source["document_id"] for source in result["sources"]}
    assert result["answer"] == "".join(e["delta"] for e in events if e["type"] == "token")


@pytest.mark.parametrize("request_text", ["Calculate my scholarship", "Could you estimate my merit scholarship?",
                                           "Please check my scholarship"])
async def test_open_calculator_without_assuming_a_course(chat, request_text):
    reply = await chat(request_text)
    assert "programme" in reply["answer"] and "CSE" not in reply["answer"]
    assert reply["cards"][0]["type"] == "counsellor_choice" and chat.model.calls == 0
    assert not (await chat.state()).get("active_program")
    pg = await chat("Postgraduate (PG)", source="button")
    assert "MBA" in str(pg["cards"]) and "B.Tech CSE" not in str(pg["cards"])


async def test_model_cannot_choose_a_branch_for_a_guided_check():
    from app.sru_agent import tools
    ctx = {"source": "typed", "message": "Can we work out if I qualify?", "profile": {}, "conv_state": {}}
    await tools.tool_start_guided_check({"program": "cse"}, ctx)
    assert ctx["guided_check"]["program"] is None and ctx["program_not_chosen"]
    ctx["conv_state"]["active_program"] = "btech_ece"
    await tools.tool_start_guided_check({"program": "cse"}, ctx)
    assert ctx["guided_check"]["program"] == "btech_ece"
