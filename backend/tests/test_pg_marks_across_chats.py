"""Finding 10 (Dec 2026 audit): a PG applicant's degree marks were lost across chats.

The compact copy of a chat's academic details (kept for one-tap reuse in a later chat) had no degree_percent, so an
MCA applicant who gave 78% in chat A was asked again in chat B and "Use my saved details" was never offered. Now the
degree marks are saved and offered (never applied by themselves), kept apart from Class 12 marks, and reused for the
fee estimate; the same-chat flow and a fresh start are unchanged. Synthetic student, no model needed.
"""
from __future__ import annotations

import pytest

from tests.fee_stage_cards import fee_card

from app.services import app_settings
from app.sru_agent import fees, journey
from tests.test_agentic_admission_journey import Student


@pytest.fixture(autouse=True)
def evaluate_first_mode():
    # the production default: a fee question first works out the student's scholarship (as in test_pg_rose_flow)
    app_settings.set_for_tests(fee_questions="evaluate_first")
    yield
    app_settings.set_for_tests(fee_questions="fee_card")

MCA_78 = fees.calculate_fee("mca", percent=78)          # the engine's own figures (20% slab, first-year total)


async def _chat_a(s: Student):
    quote = await s.say("What is the MCA fee?")
    assert quote["cards"][0]["type"] == "calculate_fee"
    ask = await s.say("Calculate my scholarship for MCA")
    assert "percentage in the qualifying degree" in ask["answer"]
    done = await s.say("78%")
    assert f"**{MCA_78['scholarship_percent']}% scholarship**" in done["answer"]
    p = await s.profile()
    assert p.get("degree_percent") == 78.0 and p.get("percent") is None    # degree marks, not 12th marks
    return done


@pytest.mark.asyncio
async def test_degree_marks_from_chat_a_are_reused_in_chat_b_for_the_fee_estimate():
    s = await Student().setup()
    await _chat_a(s)

    s.new_conversation()
    quote = await s.say("What is the MCA fee?")
    assert quote["cards"][0]["type"] == "calculate_fee"
    ask = await s.say("Calculate my scholarship for MCA")
    reuse = "Use my saved details (78% in your degree)"
    assert reuse in ask["suggestions"]                                       # offered with one tap ...
    assert (await s.profile()).get("degree_percent") is None                # ... never applied by itself

    used = await s.say(reuse)
    assert "**78%**" in used["answer"] and f"**{MCA_78['scholarship_percent']}% scholarship**" in used["answer"]
    p = await s.profile()
    assert p.get("degree_percent") == 78.0 and p.get("percent") is None and p.get("raw_marks") is None

    await s.say("None of these apply")
    await s.say("No hostel, I'm a day scholar")
    final = await s.say("No, I'll manage")
    assert any(c.get("type") == "fee_summary" for c in final["cards"])
    schedule = await s.say("View payment schedule")
    assert MCA_78["first_year_total_payable"] in schedule["answer"]          # ₹1,45,000 from the engine
    assert any(c.get("type") == "fee_schedule" for c in schedule.get("cards") or [])


@pytest.mark.asyncio
async def test_degree_and_class_12_marks_stay_separate():
    profile = {"saved_academic": {"board_key": "ts_state_board", "raw_marks": 920, "max_marks": 1000,
                                  "percent": 92.0, "stream": "MPC", "degree_percent": 78.0}}
    assert journey.saved_summary(profile) == "920/1000, Telangana Intermediate (TSBIE), MPC; 78% in your degree"
    assert journey.saved_degree_summary(profile) == "78% in your degree"
    # a UG applicant's saved 12th marks are never offered as a PG degree percentage
    ug_only = {"saved_academic": {"board_key": "ts_state_board", "percent": 92.0}}
    assert journey.saved_degree_summary(ug_only) is None


@pytest.mark.asyncio
async def test_saved_12th_marks_are_not_offered_or_used_as_degree_marks():
    s = await Student().setup()
    await s.say("I want to join SR University")
    await s.say("B.Tech")
    await s.say("CSE")
    await s.say("Check my eligibility")
    await s.say("671")
    await s.say("671 out of 1000")
    await s.say("MPC")
    s.new_conversation()
    quote = await s.say("What is the MCA fee?")
    assert quote["cards"][0]["type"] == "calculate_fee"
    ask = await s.say("Calculate my scholarship for MCA")
    assert not any(c.startswith("Use my saved details") for c in ask["suggestions"])
    assert (await s.profile()).get("degree_percent") is None


@pytest.mark.asyncio
async def test_same_chat_flow_is_unchanged():
    s = await Student().setup()
    done = await _chat_a(s)
    assert done["cards"][0]["type"] == "get_special_concessions" and not done["suggestions"]
    await s.say("None of these apply")
    await s.say("No hostel, I'm a day scholar")
    final = await s.say("No, I'll manage")
    assert fee_card(final)["data"]["payable_confirmed"] == MCA_78["first_year_total_payable"]
    assert not any(c.startswith("Use my saved details") for c in final.get("suggestions") or [])


@pytest.mark.asyncio
async def test_start_afresh_offers_nothing_saved():
    s = await Student().setup()
    await _chat_a(s)
    fresh = await Student().setup()                 # "Start afresh" gives the browser a brand-new session
    ask = await fresh.say("What is the MCA fee?")
    assert not any(c.startswith("Use my saved details") for c in ask["suggestions"])
    assert (await fresh.profile()).get("degree_percent") is None
