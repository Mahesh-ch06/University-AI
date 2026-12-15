"""Contact timing (owner's rule, Dec 2026, docs/85). Synthetic names and numbers only.

* The first questions are answered without any details; the chat asks the name itself after a couple of answers.
* Only a question about fees, scholarships or concessions needs the mobile number, and no fee detail is given until
  one is on file: the contact gate holds the question, the fee tools refuse, and a fee card that reaches the end of a
  turn is replaced by the request for the number.
"""
from __future__ import annotations

import asyncio
import uuid

import pytest

from app.sru_agent import agent, details_forms, memory, tools

from .test_names_and_contact_gate_dec2026 import PHONE, _turns


@pytest.mark.parametrize("message", [
    "What is the B.Tech fee?", "cse fees entha", "how much for btech cse", "Is there any scholarship?",
    "entha kattali", "kitna paisa lagega", "ఫీజు ఎంత", "hostel fee", "Fee & Scholarship", "Calculate my fee",
    "Do you have concessions for sports students?", "Special Consideration", "what is the tuition per semester",
    "B.Tech CSE ki entha avuthundi", "फीस कितनी है",
])
def test_fee_questions_need_the_mobile_number(message):
    assert details_forms.needs_phone(message)


@pytest.mark.parametrize("message", [
    "Hi", "Tell me about hostels", "placements", "How much is the highest package?", "How much marks needed for cse?",
    "kitne courses hai", "entha mandi students", "what are the clubs", "Explore Campus", "How do I apply?",
])
def test_other_questions_do_not(message):
    assert not details_forms.needs_phone(message)


def test_a_greeting_is_answered_without_asking_the_name_in_text(monkeypatch):
    done, profile, state, _saved, _prompts = _turns(monkeypatch, ["hi"])
    assert "name" not in done[0]["answer"].lower()
    assert not any(c.get("type") == "contact_details_form" for c in done[0].get("cards") or [])
    assert not state.get("awaiting_name")


def test_with_the_name_known_only_the_number_is_asked_and_no_fee_is_shown(monkeypatch):
    done, _profile, state, _saved, _prompts = _turns(monkeypatch, ["my name is Asha Verma", "What is the B.Tech fee?"])
    gated = done[-1]
    form = next(c for c in gated["cards"] if c.get("type") == "contact_details_form")
    assert form == {"type": "contact_details_form", "missing": ["phone"], "reason": "fee"}
    assert "₹" not in gated["answer"] and not any(details_forms.is_fee_card(c) for c in gated["cards"])
    assert state.get("gate_pending") == "What is the B.Tech fee?"


def test_not_now_then_another_question_drops_the_held_fee_question(monkeypatch):
    done, _profile, state, _saved, prompts = _turns(monkeypatch, ["What is the hostel fee?",
                                                                  "Tell me about the library"])
    assert any(c.get("type") == "contact_details_form" for c in done[0]["cards"])
    assert not any(c.get("type") == "contact_details_form" for c in done[1].get("cards") or [])
    assert any("library" in p for p in prompts)                         # answered without the number
    assert not state.get("gate_pending") and not state.get("gate_asked")


def test_a_wrong_number_after_the_fee_question_is_named_and_asked_again(monkeypatch):
    done, profile, state, _saved, _prompts = _turns(monkeypatch, ["fees?", "987654321"])
    assert "9 digits" in done[-1]["answer"] and "phone" not in profile
    assert state.get("gate_pending") == "fees?"


# ---- the fee tools ------------------------------------------------------------------------------------------------
def test_the_fee_tools_refuse_without_a_mobile_number():
    async def go():
        ctx = {"session_id": f"ct-{uuid.uuid4().hex}", "profile": {"name": "Asha Verma"}, "fee_needs_phone": True,
               "message": "cse fee with 92%"}
        out = await tools.run_tool("calculate_fee", {"program": "cse", "percent": 92}, ctx)
        assert out["status"] == "needs_mobile_number" and "₹" not in str(out) and ctx["fee_phone_asked"]
        info = await tools.run_tool("get_program_info", {"program": "cse"}, dict(ctx))
        assert "tuition_per_year" not in info and "mobile number" in info["fee_disclosure"]
        # with the number on file the same call gives the fee
        ctx["profile"] = {"name": "Asha Verma", "phone": PHONE}
        out = await tools.run_tool("calculate_fee", {"program": "cse", "percent": 92}, ctx)
        assert out.get("status") != "needs_mobile_number" and "₹" in str(out)
    asyncio.run(go())


def test_direct_tool_calls_without_the_chat_rule_are_unchanged():
    async def go():
        out = await tools.run_tool("calculate_fee", {"program": "cse", "percent": 92}, {"profile": {}})
        assert out.get("status") != "needs_mobile_number"
    asyncio.run(go())


# ---- the last check on every reply --------------------------------------------------------------------------------
def test_a_fee_card_that_reaches_the_end_of_a_turn_is_replaced_by_the_number_request():
    async def go():
        sid, conv = f"ct-lock-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_profile(sid, name="Asha Verma")
        await memory.append_history(sid, "show my plan", "Your fee is ₹1,00,000.", conv)
        ev = {"type": "done", "answer": "Your fee is ₹1,00,000.", "suggestions": ["Apply now"],
              "cards": [{"type": "fee_summary", "data": {"total": "₹1,00,000"}}, {"type": "placement_highlights"}]}
        ev, form = await agent._fee_locked(ev, "show my plan", sid, conv)
        assert "₹" not in ev["answer"] and "mobile number" in ev["answer"]
        assert [c["type"] for c in ev["cards"]] == ["placement_highlights", "contact_details_form"]
        assert form["reason"] == "fee" and form["missing"] == ["phone"] and ev["suggestions"] == []
        state = await memory.get_conversation_state(sid, conv)
        assert state.get("gate_pending") == "show my plan"
        hist = await memory.get_history(sid, conv)
        assert "₹" not in hist[-1]["text"]
        # a reply without a fee card is left as it is
        same = {"type": "done", "answer": "Hello", "cards": [{"type": "placement_highlights"}]}
        assert await agent._fee_locked(dict(same), "hi", sid, conv) == (same, None)
    asyncio.run(go())


def test_fee_cards_are_told_apart_from_forms():
    assert details_forms.is_fee_card({"type": "fee_summary"}) and details_forms.is_fee_card({"type": "fee_plan"})
    assert details_forms.is_fee_card({"type": "concession_fee"}) and details_forms.is_fee_card({"type": "calculate_fee"})
    assert not details_forms.is_fee_card({"type": "fee_scholarship_form"})
    assert not details_forms.is_fee_card({"type": "contact_details_form"})
    assert not details_forms.is_fee_card({"type": "placement_highlights"}) and not details_forms.is_fee_card(None)
