"""Tests for Welcome Quick-Action Cards and Smart 2+2 Suggestion Chips."""

import pytest
from app.sru_agent import followups
from app.services import card_service


def test_needs_yes_no_detection():
    # Binary / confirmation question patterns -> True
    assert followups.needs_yes_no("Would you like me to calculate your scholarship?") is True
    assert followups.needs_yes_no("Would you like to know about the fee structure?") is True
    assert followups.needs_yes_no("Shall I show you the hostel fee options?") is True
    assert followups.needs_yes_no("Do you want to know about placements at SRU?") is True
    assert followups.needs_yes_no("Can I help you with the admission process?") is True
    assert followups.needs_yes_no("Are you interested in exploring B.Tech CSE?") is True

    # Open-ended questions starting with question words -> False
    assert followups.needs_yes_no("Which program are you interested in?") is False
    assert followups.needs_yes_no("What was your score in Intermediate?") is False
    assert followups.needs_yes_no("How can I help you today?") is False
    assert followups.needs_yes_no("Why choose SR University?") is False
    assert followups.needs_yes_no("Where is the campus located?") is False
    assert followups.needs_yes_no("Who are the top recruiters?") is False

    # Non-questions / statements -> False
    assert followups.needs_yes_no("SR University is ranked #91 by NIRF.") is False
    assert followups.needs_yes_no("") is False
    assert followups.needs_yes_no(None) is False


def test_ensure_fixed_chips_binary_question():
    answer = "The B.Tech CSE tuition is ₹3,40,000/year. Would you like me to calculate your scholarship?"
    chips = followups.ensure_fixed_chips(["Some chip"], answer=answer)
    # v4.9.0: a yes / no question gets just Yes and No (no general chips that repeat under every answer)
    assert chips == ["Yes", "No"]


def test_either_or_question_does_not_get_yes_no():
    answer = "Would you like to explore course options or check your fee estimates next?"
    assert followups.needs_yes_no(answer) is False


def test_ensure_fixed_chips_contextual_and_fixed():
    # v4.10.0: only the contextual chips are shown; nothing generic is added to fill the row.
    ctx = ["AC vs Non-AC room fees", "Mess & dining facilities"]
    chips = followups.ensure_fixed_chips(ctx, answer="Here are the hostel facilities available.")
    assert chips == ctx
    assert followups.FIXED_ADMISSION_CHIP not in chips and followups.FIXED_UNIVERSITY_CHIP not in chips


def test_ensure_fixed_chips_deduplication():
    ctx = ["B.Tech CSE fees", "Scholarship slabs", "B.Tech CSE fees", "Hostel fees", "Apply", "Visit"]
    chips = followups.ensure_fixed_chips(ctx, answer="Here is the CSE fee.")
    assert chips == ["B.Tech CSE fees", "Scholarship slabs", "Hostel fees", "Apply"]   # no repeats, at most 4


def test_no_chips_after_a_completed_request_or_without_a_topic():
    used = [{"name": "request_counsellor_callback", "status": "saved", "is_action": True}]
    assert followups.suggest("please call me", used, answer="Done! A counsellor will call you.") == []
    assert followups.suggest("ok thanks", [], answer="You're welcome!") == []


def test_welcome_actions_card_structure():
    card = card_service.WELCOME_ACTIONS_CARD
    assert card["type"] == "welcome_actions"
    assert len(card["items"]) == 4
    titles = [item["title"] for item in card["items"]]
    assert titles == ["Calculate My Scholarship", "Explore Programmes", "Placements & Careers", "Special Consideration"]
    # Every tile carries a short incentive badge and a prompt the chat understands.
    assert all(item.get("badge") and item.get("prompt") for item in card["items"])
    colors = [item["color"] for item in card["items"]]
    assert colors == ["green", "blue", "purple", "amber"]


def test_post_welcome_chips_do_not_repeat_the_tiles():
    tile_prompts = {item["prompt"].lower() for item in card_service.WELCOME_ACTIONS_CARD["items"]}
    assert len(card_service.POST_WELCOME_CHIPS) == 4
    assert not tile_prompts & {c.lower() for c in card_service.POST_WELCOME_CHIPS}


@pytest.mark.asyncio
async def test_personal_welcome_shown_once_without_repeating_the_tiles():
    """After the contact form, "Hi" gets a personal greeting once. The quick-action tiles are already on
    the opening message, so the greeting does not repeat them; its chips are other topics."""
    from app.sru_agent.agent import run_agent
    from app.sru_agent import memory

    session_id = "test-welcome-card-session-001"
    conv_id = "conv-welcome-001"

    # Seed profile with valid contact details (as if lead form just completed); lower-case as students type it
    await memory.update_profile(session_id, name="rahul sharma", phone="9876543210")

    events_t1 = []
    async for ev in run_agent("Hi", session_id, conv_id, require_contact_details=True):
        events_t1.append(ev)

    done_t1 = next(e for e in events_t1 if e["type"] == "done")
    assert not any(c.get("type") == "welcome_actions" for c in done_t1.get("cards", []))
    assert "**Rahul**" in done_t1.get("answer", "")
    # Dec 2026 (agentic relevance): the greeting's chips are those topics, without an unasked campus-visit push
    chips = done_t1.get("suggestions")
    assert chips and chips == [c for c in card_service.POST_WELCOME_CHIPS if c in chips]
    assert not any(w in c.lower() for c in chips for w in ("visit", "apply", "counsellor"))

    events_t2 = []
    # A tile prompt the code answers by itself (no AI call), so the test needs no API key.
    async for ev in run_agent("Calculate my scholarship", session_id, conv_id, require_contact_details=True):
        events_t2.append(ev)

    done_t2 = next(e for e in events_t2 if e["type"] == "done")
    assert "Welcome to SR University, **Rahul**" not in done_t2.get("answer", "")
    assert not any(c.get("type") == "welcome_actions" for c in done_t2.get("cards", []))
    # Mid-question (programme step, v4.19.1: the study level first): chips answer that question, no general chips
    assert [o["label"] for o in done_t2["cards"][0]["options"]] == ["Undergraduate (UG)", "Postgraduate (PG)"]
    assert not done_t2["suggestions"]
    assert followups.FIXED_ADMISSION_CHIP not in done_t2["suggestions"]
    assert followups.FIXED_UNIVERSITY_CHIP not in done_t2["suggestions"]
    assert any(c.get("type") == "counsellor_choice" for c in done_t2.get("cards", []))
