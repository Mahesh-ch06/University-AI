"""Guarantee questions distinguish assistance from selection and retain the SRiX next step."""

import pytest
from app.sru_agent.intents import classify_agent_intent
from app.sru_agent.agent import run_agent


def test_placement_guarantee_intent_classification():
    """Verify various phrasing variations are recognized as PLACEMENT_GUARANTEE_QUERY."""
    variations = [
        "does sru guarantee placements",
        "Does SR University guarantee placements?",
        "is placement guaranteed",
        "is placement guaranteed at sru",
        "is there 100% placement guarantee",
        "do you guarantee jobs",
        "does sru provide job guarantee",
        "will i get a guaranteed job",
        "will i get guaranteed placement in cse",
        "is 100% placement assured",
        "placement assurance",
        "job assurance",
        "100 percent placement",
        "do you give 100% placement",
        "does sru provide 100% placement?",
        "placement guarantee",
        "job guarantee",
        "will i definitely get a job",
        "can sru guarantee my placement",
        "can you guarantee a job after graduation",
        "are placements guaranteed at sru",
        "I scored 85% in inter, does sru guarantee placement?",
    ]

    for q in variations:
        intent = classify_agent_intent(q)
        assert intent == "PLACEMENT_GUARANTEE_QUERY", f"Failed for query: '{q}', got '{intent}'"


def test_non_guarantee_placement_queries():
    """Verify general placement inquiries do NOT falsely trigger guarantee intent."""
    general_queries = [
        "What are the placements in CSE?",
        "Tell me the average package at SRU",
        "Who are the top recruiters?",
        "What is the highest package in 2025?",
        "Tell me about the hostel fee",
    ]

    for q in general_queries:
        intent = classify_agent_intent(q)
        assert intent != "PLACEMENT_GUARANTEE_QUERY", f"Query '{q}' should not be PLACEMENT_GUARANTEE_QUERY"


@pytest.mark.asyncio
async def test_placement_guarantee_agent_response():
    """Verify the agent emits a constructive 100% assistance response without an unrelated package report."""
    prompt = "does sru guarantee placements"
    events = [e async for e in run_agent(prompt, "test-placement-guar-session")]
    
    done = [e for e in events if e["type"] == "done"][0]
    answer = done["answer"]

    # Must NOT start with a blunt negative "No, SR University does not guarantee placements"
    assert not answer.strip().startswith("No, SR University does not guarantee placements")
    assert not answer.strip().startswith("No, placements are not guaranteed")

    # Must prominently state 100% placement assistance & comprehensive support
    assert "100% placement assistance" in answer or "100% Placement Assistance" in answer

    # Must state that outcomes depend on student performance / interview
    assert "individual student" in answer.lower() or "student" in answer.lower()
    assert "interview" in answer.lower()

    assert answer.endswith("?")
    assert "LPA" not in answer and not done["cards"]
    assert any("Startup Incubator (SRiX)" in s for s in done["suggestions"])
    assert any("Top recruiters" in s for s in done["suggestions"])
