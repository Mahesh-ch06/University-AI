"""Tests the agent loop with a FAKE model, so no API key or internet is needed.
Proves: tools are run, results go back to the model, consent is enforced, leads are saved."""
import pytest
from google.genai import types

from app.sru_agent import memory, tools
from app.sru_agent.agent import run_agent


def _call(tool_name, **args):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part.from_function_call(name=tool_name, args=args)]))])


def _text(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part.from_text(text=text)]))])


class FakeClient:
    """Returns scripted responses and records what the agent sent."""
    def __init__(self, script):
        self.script, self.requests = list(script), []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.requests.append(list(contents))
        return self.script.pop(0)


async def _run(client, message, session):
    return [e async for e in run_agent(message, session, client=client)]


@pytest.mark.asyncio
async def test_fee_question_runs_tool_and_returns_numbers():
    client = FakeClient([_call("calculate_fee", program="cse", percent=92),
                         _text("With 92% you get 30%. Tuition is ₹2,38,000 for 2027-28.")])
    events = await _run(client, "92% cse fee? state board, no entrance exam", "s-fee")
    tool_done = [e for e in events if e["type"] == "tool" and e["status"] == "done"][0]
    assert tool_done["result"]["tuition_first_year_after_scholarship"] == "₹2,38,000"
    # the tool result was sent back to the model on the second request
    sent_back = client.requests[1][-1].parts[0].function_response
    assert sent_back.name == "calculate_fee" and sent_back.response["scholarship_percent"] == 30
    assert events[-1]["type"] == "done" and "₹2,38,000" in events[-1]["answer"]


@pytest.mark.asyncio
async def test_contact_gate_holds_fees_until_a_mobile_number_is_provided():
    # docs/85 (Dec 2026): only a fee question needs the details, and no fee is given before the mobile number
    events = [
        event async for event in run_agent(
            "What are the B.Tech fees?",
            "s-contact-gate",
            require_contact_details=True,
        )
    ]
    assert events[-1]["type"] == "done"
    assert "mobile number" in events[-1]["answer"] and "₹" not in events[-1]["answer"]
    form = [c for c in events[-1]["cards"] if c.get("type") == "contact_details_form"]
    assert form and form[0]["reason"] == "fee"
    assert not any(event["type"] == "error" for event in events)

    events = [
        event async for event in run_agent(
            "Ravi Kumar 9876543210",
            "s-contact-gate",
            require_contact_details=True,
        )
    ]
    assert events[-1]["type"] == "done"
    assert (await memory.get_profile("s-contact-gate"))["phone"] == "9876543210"


@pytest.mark.asyncio
async def test_two_tools_in_a_row_and_memory():
    sid = "s-mem-fresh-test"
    await memory._set(f"sru:history:{sid}", [])
    await memory._set(f"sru:profile:{sid}", {})
    client = FakeClient([_call("remember_student_details", program_interest="cse", percent=85),
                         _call("calculate_fee", program="cse"),
                         _text("Your fee is ready.")])
    events = await _run(client, "i got 85% and want cse", sid)
    assert [t["name"] for t in events[-1]["tools_used"]] == ["remember_student_details", "calculate_fee"]
    fee = [e for e in events if e["type"] == "tool" and e.get("result")][0]["result"]
    assert fee["scholarship_percent"] == 25  # used the remembered 85%
    assert (await memory.get_profile(sid))["percent"] == 85
    assert len(await memory.get_history(sid)) == 2


@pytest.mark.asyncio
async def test_callback_needs_consent_then_saves():
    saved = []

    async def fake_saver(lead):
        saved.append(lead)
        return {"id": "abc12345-0000"}

    tools.set_lead_saver(fake_saver)
    try:
        client = FakeClient([_call("request_counsellor_callback", name="Ravi Kumar", phone="9876543210", consent=False),
                             _text("May our team contact you?")])
        events = await _run(client, "call me", "s-lead")
        assert [e for e in events if e["type"] == "tool" and e["status"] == "done"][0]["result_status"] == "needs_consent"
        assert saved == []

        client = FakeClient([_call("request_counsellor_callback", name="Ravi Kumar", phone="+91 98765 43210",
                                   consent=True, preferred_time="evening"),
                             _text("Done. A counsellor will call you.")])
        events = await _run(client, "yes", "s-lead")
        # v4.19 (P0-2): the student never typed a name or number in this chat; the ones the model passed are its own
        # invention, so nothing is saved and the student is asked for them. (Saving with details the student typed
        # is covered in test_v419_tool_arg_grounding.py and, with the confirmation step, test_v419_action_consent.py.)
        done = [e for e in events if e["type"] == "tool" and e["status"] == "done"]
        assert done and done[0]["result_status"] == "invalid"
        assert saved == []
    finally:
        tools.set_lead_saver(None)


@pytest.mark.asyncio
async def test_bad_phone_is_rejected_and_visits_are_never_booked():
    r = await tools.run_tool("request_counsellor_callback", {"name": "A B", "phone": "12345", "consent": True},
                             {"session_id": "s-x", "profile": {}})
    assert r["status"] == "invalid"
    r = await tools.run_tool("book_campus_visit", {"name": "A B", "phone": "9876543210", "consent": True,
                                                   "visit_date": "2020-01-01"}, {"session_id": "s-x", "profile": {}})
    assert r["status"] == "unknown_tool"  # the model cannot book a visit any more
    r = await tools.run_tool("request_campus_visit_callback", {"name": "A B", "phone": "12345", "consent": True},
                             {"session_id": "s-x", "profile": {}})
    assert r["status"] == "invalid"


@pytest.mark.asyncio
async def test_model_error_gives_friendly_message():
    class Broken(FakeClient):
        async def generate_content(self, **kw):
            raise RuntimeError("boom")
    # (not "hello": greetings are now answered without calling the model)
    events = await _run(Broken([]), "tell me about the library", "s-err")
    assert events[-1]["type"] == "error" and "boom" not in events[-1]["detail"]


@pytest.mark.asyncio
async def test_tool_loop_is_capped():
    client = FakeClient([_call("list_programs")] * 4 + [_text("Here are the programs.")])
    events = await _run(client, "courses?", "s-cap")
    assert events[-1]["type"] == "done" and len(events[-1]["tools_used"]) == 4
    assert len(client.requests) == 5


def test_agent_model_aliases_normalize_deprecated_models():
    """Verify deprecated Gemini models are automatically upgraded to gemini-3.5-flash-lite."""
    from app.sru_agent import config
    assert config.MODEL_ALIASES.get("gemini-2.0-flash") == "gemini-3.5-flash-lite"
    assert config.MODEL_ALIASES.get("gemini-2.0-flash-lite") == "gemini-3.5-flash-lite"
    assert config.MODEL_ALIASES.get("gemini-2.5-flash") == "gemini-3.5-flash-lite"
    assert config.MODEL_ALIASES.get("gemini-3.1-flash-lite") == "gemini-3.5-flash-lite"
    assert config.AGENT_MODEL == "gemini-3.5-flash-lite"
    assert config.AGENT_LITE_MODEL == "gemini-3.5-flash-lite"


@pytest.mark.asyncio
async def test_model_fallback_on_404_not_found():
    """Verify that a 404/deprecated model error triggers immediate fallback to an active model."""
    class FallbackClient:
        def __init__(self):
            self.aio = self
            self.models = self
            self.calls = []

        async def generate_content(self, model, contents, config):
            self.calls.append(model)
            if len(self.calls) == 1:
                # Simulate Google GenAI 404 NOT_FOUND error on deprecated model
                raise Exception("404 NOT_FOUND: models/gemini-2.0-flash is no longer available")
            return _text("Fallback model successfully answered!")

    client = FallbackClient()
    events = await _run(client, "tell me about the library", "s-fallback")
    assert len(client.calls) >= 2
    assert events[-1]["type"] == "done"
    assert events[-1]["answer"] == "Fallback model successfully answered!"

