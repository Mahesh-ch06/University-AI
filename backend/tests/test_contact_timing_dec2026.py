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

from .test_names_and_contact_gate_dec2026 import PHONE, _turns, callbacks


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


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [
    "He can get a 30% scholarship.",
    "He can get a **30% tuition scholarship**.",
    "His merit scholarship is **30%**.",
    "The course fee is ₹3,40,000.",
])
async def test_eligibility_after_resuming_does_not_turn_into_fee_intake(extra):
    from .test_v417_model_first import Recorder, _text

    sid, conv = uuid.uuid4().hex, "returning"
    await memory.append_history(sid, "Does my daughter qualify for BBA?", "She has 82% in CBSE.", conv)
    question = "My son scored 92% in Intermediate MPC. Is he eligible for B.Tech CSE?"
    model = Recorder([_text("His 92% meets the 55% eligibility requirement for B.Tech CSE. " + extra)])
    events = [ev async for ev in agent.run_agent(question, sid, conv, client=model, source="typed",
                                                 require_contact_details=True)]
    answer = events[-1]["answer"]
    stream = "".join(ev["delta"] for ev in events if ev["type"] == "token")
    assert "92%" in answer and "55%" in answer and "CSE" in answer and "82%" not in answer
    assert all(word not in stream + answer for word in ("30%", "₹", "mobile number"))
    assert not any(card["type"] == details_forms.CONTACT_CARD for card in events[-1]["cards"])
    assert (await memory.get_history(sid, conv))[-1]["text"] == answer
    state = await memory.get_conversation_state(sid, conv)
    assert not state.get("gate_pending") and not state.get("gate_asked")


@pytest.mark.asyncio
async def test_price_card_cannot_force_a_contact_request_on_an_academic_answer():
    sid = uuid.uuid4().hex
    question = "What is the eligibility for BBA?"
    text = "BBA requires at least 50% in Class 12."
    event = {"answer": text, "cards": [{"type": "fee_breakdown"}]}
    result, form = await agent._fee_locked(event, question, sid, "chat")
    assert result["answer"] == text and result["cards"] == [] and not form


@pytest.mark.asyncio
async def test_explicit_scholarship_eligibility_still_needs_contact():
    question = "Is my son eligible for a scholarship with 92% in Intermediate MPC?"
    sid = uuid.uuid4().hex
    events = [ev async for ev in agent.run_agent(question, sid, "chat", source="typed",
                                                 require_contact_details=True)]
    assert events[-1]["cards"][0]["reason"] == "fee"
    assert "30%" not in events[-1]["answer"]


@pytest.mark.parametrize("text", [
    "B.Tech CSE requires at least **55%** in Intermediate.",
    "The highest package is ₹51 LPA.",
    "With 92%, you can ask about scholarship options.",
])
def test_general_figures_are_not_private_prices(text):
    assert not details_forms.contains_fee_amount(text)


@pytest.mark.asyncio
@pytest.mark.parametrize("question", ["Show my plan", "Is he eligible for B.Tech CSE?"])
async def test_split_price_never_reaches_the_stream_before_the_policy_check(monkeypatch, question):
    sid = uuid.uuid4().hex
    parts = ["The result is ", "**3", "0%", " tuition scholar", "ship**."]

    async def reply(message, session_id, conversation_id, **kwargs):
        agent._FEE_LOCK.get()["on"] = True
        for part in parts:
            yield {"type": "token", "delta": part}
        yield {"type": "done", "answer": "".join(parts), "conversation_id": conversation_id,
               "cards": [], "profile": {"percent": 92, "stream": "MPC"}}

    monkeypatch.setattr(agent, "_run_turn", reply)
    events = [ev async for ev in agent.run_agent(question, sid, "chat", source="typed",
                                                 require_contact_details=True)]
    stream = "".join(ev["delta"] for ev in events if ev["type"] == "token")
    assert "30%" not in stream and "30%" not in events[-1]["answer"]
    if "eligible" in question:
        assert "55%" in events[-1]["answer"] and not events[-1]["cards"]
    else:
        assert events[-1]["cards"][0]["reason"] == "fee"


@pytest.mark.parametrize("message", ["What is the hostel fee?", "B.Tech CSE tuition", "Any scholarships?"])
@pytest.mark.parametrize("opt_in", [False, True])
def test_a_fee_needs_the_number_and_the_name(monkeypatch, message, opt_in):
    """SRU, 2 Jan 2027: no fee until both are given. The number alone opens the form again for the name."""
    replies, profile, state, saved, _ = _turns(monkeypatch, [message, PHONE, "Asha Verma"], opt_in=opt_in)
    form = next(c for c in replies[0]["cards"] if c.get("type") == "contact_details_form")
    assert form["reason"] == "fee" and form["missing"] == ["name", "phone"]
    assert "please tell me your name first" in replies[0]["answer"] and "₹" not in replies[0]["answer"]
    form = next(c for c in replies[1]["cards"] if c.get("type") == "contact_details_form")
    assert form["missing"] == ["name"] and "₹" not in str((replies[1]["answer"], replies[1]["cards"]))
    assert profile.get("phone") == PHONE and profile.get("name") == "Asha Verma"
    assert not state.get("gate_pending") and not callbacks(saved)
    expected = [("fee_enquiry", None)] if opt_in else []
    assert [(lead["metadata"]["request_type"], lead["name"]) for lead in saved] == expected
    assert not any(c.get("type") == "contact_details_form" for c in replies[-1].get("cards", []))


def test_fee_retry_and_callback_have_distinct_requirements():
    assert "your name first, then your 10-digit mobile number" in details_forms.fee_phone_text({}, bad_digits=8)
    assert "name" not in details_forms.fee_phone_text({"name": "Asha"}, bad_digits=8).lower()
    assert details_forms.contact_form_card({}, reason="callback")["missing"] == ["name", "phone"]


@pytest.mark.parametrize("message", [
    "take my number", "Please take my phone number", "Can you save my mobile no?",
    "Can I give you my number?", "I want to share my contact number", "note down my number pls",
])
def test_offering_a_number_opens_only_the_profile_form(monkeypatch, message):
    done, profile, state, saved, prompts = _turns(monkeypatch, [message])
    assert done[0]["cards"] == [{"type": "contact_details_form", "reason": "profile_phone", "missing": ["phone"]}]
    assert "10-digit" in done[0]["answer"] and "script" not in done[0]["answer"]
    assert not prompts and not saved and not profile.get("name") and not profile.get("phone")
    assert not state.get("pending_action") and not state.get("gate_pending")


@pytest.mark.parametrize("message", [
    "Don't take my number", "Why do you take my number?", "Take my number and call me",
    "What is the admissions phone number?", "take my number for fees", "take my roll number",
    "Please take my number 9876543210", "what is my number?",
])
def test_other_questions_are_not_offers_to_save_a_number(message):
    assert not details_forms.offers_phone(message)


async def test_offer_with_a_saved_number_never_repeats_it_or_requests_a_call():
    from .test_v417_model_first import Recorder
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, phone=PHONE)
    model = Recorder()
    result = [e async for e in agent.run_agent("take my number", sid, "profile", source="typed", client=model)]
    assert "already saved" in result[-1]["answer"] and PHONE not in result[-1]["answer"]
    assert not result[-1]["cards"] and not result[-1]["tools_used"] and not model.requests
    change = [e async for e in agent.run_agent("change my number", sid, "profile", source="typed", client=model)]
    assert change[-1]["cards"] == [details_forms.contact_form_card(reason="profile_phone")]
    assert not model.requests and (await memory.get_profile(sid))["phone"] == PHONE


@pytest.mark.parametrize("streaming", [False, True])
async def test_invented_form_code_is_not_streamed_or_saved(monkeypatch, streaming):
    from app.sru_agent import llm_loop
    from .test_v417_model_first import Recorder, _text
    sid, conv = uuid.uuid4().hex, "no-code"
    chunks = ["To share your phone number for updates, please fill in the form below.\n\n<scr",
              "ipt>\nwindow.parent.post", "Message({type:'OPEN_FORM',formType:'COUNSELLOR_CALLBACK'}, '*');",
              "\n</script>"]
    reply = _text("".join(chunks))

    async def fake_stream(self, contents, cfg):
        for chunk in chunks:
            yield "text", chunk
        yield "response", reply

    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: streaming)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", fake_stream)
    events = [ev async for ev in agent.run_agent("How do I get university updates?", sid, conv,
                                                source="typed", client=Recorder([reply]))]
    assert events[-1]["type"] == "done" and "take my number" in events[-1]["answer"]
    history = await memory.get_history(sid, conv)
    assert events[-1]["answer"] in str(history)
    for marker in ("<scr", "window.parent", "postMessage", "OPEN_FORM", "COUNSELLOR_CALLBACK"):
        assert marker not in str(events) + str(history)
    assert not any(c.get("type") == "contact_details_form" for c in events[-1]["cards"])
