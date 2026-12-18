"""Question follow-up goes to the admissions queue only from a confirmed form."""
import uuid

import pytest

from app.services import app_settings, lead_service, copilot_service
from app.sru_agent import agent, details_forms, counsellor_updates as updates, memory, tools
from app.sru_agent.router import AgentRequest
from app.schemas.lead import LeadCreate
from app.models.lead import ProspectiveLead

QUESTION = "Can I taste the hostel food?"
NEXT = "Request a counsellor update"
PHONE = "9876543210"


@pytest.fixture
def requests(monkeypatch):
    rows = []

    async def save(data):
        rows.append(data)
        return {"id": str(uuid.uuid4()), "status": "new"}

    monkeypatch.setattr(tools, "_lead_saver", save)
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="next_steps")
    return rows


async def turn(sid, message=QUESTION, form=None, conv="chat"):
    events = [ev async for ev in agent.run_agent(
        message, sid, conv, source="button" if form else "typed", require_contact_details=True,
        counsellor_update=form)]
    assert events[-1]["type"] == "done"
    return events[-1]


def get_card(done):
    return next(c for c in done["cards"] if c["type"] == updates.CARD)


@pytest.mark.parametrize("name,phone,missing", [
    (None, None, ["name", "phone"]), ("Asha", None, ["phone"]), (None, PHONE, ["name"]),
    ("Asha", PHONE, []),
])
async def test_offer_only_missing_fields_and_save_once(requests, name, phone, missing):
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, name=name, phone=phone)
    result = await turn(sid)
    card = get_card(result)
    assert card["missing"] == missing and PHONE not in str(card)
    assert not requests and not result["tools_used"]
    assert "official sources" not in result["answer"]
    form = {"consent": True, "offer_id": card["offer_id"], "phone_last4": card["phone_last4"]}
    if "name" in missing:
        form["name"] = "Asha"
    if "phone" in missing:
        form["phone"] = PHONE
    saved = await turn(sid, NEXT, form)
    assert "will call" in saved["answer"] and "3210" in saved["answer"]
    assert PHONE not in str(await memory.get_history(sid, "chat"))
    assert saved["tools_used"][0]["is_action"] and not saved["cards"]
    assert requests[0]["metadata"]["request_type"] == "callback"
    assert requests[0]["metadata"]["update_questions"] == [QUESTION]
    assert requests[0]["metadata"]["consent"] is True and requests[0]["phone"] == PHONE
    assert "email" not in requests[0]
    again = await turn(sid, NEXT, form)
    assert "already" in again["answer"] and len(requests) == 1


async def test_another_offer_supersedes_the_first_and_known_info_does_not_prompt(requests):
    sid = uuid.uuid4().hex
    first = get_card(await turn(sid))
    other = get_card(await turn(sid, "Are admissions open for 2026 for MTech?"))
    assert first["offer_id"] != other["offer_id"]
    form = {"offer_id": first["offer_id"], "consent": True, "name": "Asha", "phone": PHONE}
    assert "no longer" in (await turn(sid, NEXT, form))["answer"]
    assert not requests
    for question in ("Google Maps location of SRU", "NIRF rank", "take my number", "B.Tech CSE fee"):
        done = await turn(sid, question)
        assert not any(c.get("type") == updates.CARD for c in done["cards"])
    assert not requests


async def test_unconfirmed_invalid_mismatched_and_failed_saves(requests, monkeypatch):
    sid = uuid.uuid4().hex
    card = get_card(await turn(sid))
    data = {"offer_id": card["offer_id"], "consent": True, "name": "Asha", "phone": PHONE}
    for change in ({"name": "Asha123"}, {"phone": "123"}, {"consent": False}, {"phone_last4": "1111"}):
        assert "will call" not in (await turn(sid, NEXT, {**data, **change}))["answer"]
    assert "will call" not in (await turn(sid, NEXT, data, conv="other"))["answer"]
    assert not requests

    async def offline(_):
        raise RuntimeError("offline")

    monkeypatch.setattr(tools, "_lead_saver", offline)
    retry = await turn(sid, NEXT, data)
    assert "try again" in retry["answer"] and get_card(retry) == card
    assert "will call" not in retry["answer"] and not retry["tools_used"]
    assert not (await memory.get_profile(sid)).get("last_lead_id")


async def test_no_automatic_followup_even_if_contact_is_known(requests):
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, name="Asha", phone=PHONE)
    await turn(sid)
    assert not requests
    assert not (await memory.get_conversation_state(sid, "chat")).get("pending_action")
    assert await updates.offer_for({"answer": updates.MISSING}, "Don't call me about hostel rules", sid, "chat") is None


@pytest.mark.parametrize("text", [
    "This detail is not available in the official sources.",
    "The university records do not contain this information.",
    "The available documents do not mention these hours.",
    "I have escalated this to the department. You will receive an email soon.",
])
def test_grounded_content_survives_source_cleanup(text):
    result = updates.polish("The library is open on weekends. " + text)
    assert "The library is open on weekends." in result and updates.MISSING in result
    assert "email" not in result and "escalated" not in result and "sources" not in result
    assert updates.polish("The source for this fee is the 2027-28 fee card.") == "The source for this fee is the 2027-28 fee card."


def test_callback_merge_keeps_questions_in_staff_queue():
    cid = uuid.uuid4()
    existing = ProspectiveLead(conversation_id=cid, name="Asha", phone=PHONE,
        metadata_={"request_type": "callback", "update_questions": ["Lab hours"]})
    second = LeadCreate(name="Asha", phone=PHONE, source="chat_inquiry", conversation_id=cid,
                        metadata={"request_type": "callback", "update_questions": ["Lab hours", "Course intake"]})
    lead_service._merge_repeat(existing, second, None)
    assert copilot_service._case(existing)["update_questions"] == ["Lab hours", "Course intake"]


def test_request_requires_boolean_consent():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        AgentRequest(session_id=uuid.uuid4().hex, message=NEXT, source="button",
                     counsellor_update={"consent": "yes", "offer_id": uuid.uuid4().hex})

def test_academic_year_after_covers_is_not_a_rupee_amount():
    assert not details_forms.contains_fee_amount("The fee card covers 2027-28.")
    assert details_forms.contains_fee_amount("The course fee is Rs. 5000.")


@pytest.mark.parametrize("streaming", [False, True])
async def test_model_cannot_promise_unsaved_handoff_or_leak_disclaimers(requests, monkeypatch, streaming):
    from app.sru_agent import llm_loop
    from .test_v417_model_first import Recorder, _text

    sid, conv = uuid.uuid4().hex, "model"
    chunks = ["You can ask Admissions about the process. The official so", "urces do not contain this information. ",
              "We have escalated it. You will receive an email soon."]
    reply = _text("".join(chunks))

    async def fake_stream(self, contents, cfg):
        for chunk in chunks:
            yield "text", chunk
        yield "response", reply

    monkeypatch.setattr(agent, "_can_stream", lambda link, ring=None: streaming)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", fake_stream)
    events = [ev async for ev in agent.run_agent("How do I get university updates?", sid, conv,
              source="typed", require_contact_details=True, client=Recorder([reply]))]
    result = events[-1]
    assert result["type"] == "done" and get_card(result)["missing"] == ["name", "phone"]
    assert "ask Admissions" in result["answer"] and updates.MISSING in result["answer"]
    history = await memory.get_history(sid, conv)
    visible = "".join(e.get("delta", "") for e in events) + result["answer"] + str(history)
    assert not any(term in visible for term in ("official so", "escalated", "email soon"))
    assert not requests


@pytest.mark.parametrize("text", [
    "You will receive an email with a verification code.",
    "A single room is not available.",
    "Please upload the required documents.",
    "We need your board and marks to calculate the fee.",
])
def test_known_limits_and_normal_process_are_not_missing_information(text):
    assert updates.polish(text) == text
    assert not updates.needs_update(text)


@pytest.mark.parametrize("gap", [
    "That date is awaiting confirmation from SR University.",
    "I don’t have the current mess menu.",
    "The university has not yet announced the date.",
    "The official source is not available.",
    "I still can't verify that detail.",
    "You will receive an email.",
])
def test_missing_information_signal(gap):
    answer = updates.polish(gap)
    assert updates.needs_update(answer)
    assert "official source" not in answer and "email" not in answer


async def test_known_topic_switch_retires_an_unanswered_offer(requests):
    sid = uuid.uuid4().hex
    card = get_card(await turn(sid))
    await turn(sid, "Google Maps location of SRU")
    data = {"offer_id": card["offer_id"], "consent": True, "name": "Asha", "phone": PHONE}
    assert "no longer" in (await turn(sid, NEXT, data))["answer"]
    assert not requests


async def test_short_refinement_keeps_masked_question_for_staff(requests):
    sid = uuid.uuid4().hex
    for q in ("Are there performance batches? " + PHONE + " a@example.org", "during placements"):
        card = await updates.offer_for({"answer": updates.MISSING}, q, sid, "chat")
    data = {"offer_id": card["offer_id"], "consent": True, "name": "Asha", "phone": PHONE}
    await turn(sid, NEXT, data)
    question, = requests[0]["metadata"]["update_questions"]
    assert "performance batches" in question and "during placements" in question
    assert PHONE not in question and "example.org" not in question


async def test_unacknowledged_save_is_retryable(requests, monkeypatch):
    async def no_receipt(_):
        return {"status": "new"}

    monkeypatch.setattr(tools, "_lead_saver", no_receipt)
    sid = uuid.uuid4().hex
    card = get_card(await turn(sid))
    data = {"offer_id": card["offer_id"], "consent": True, "name": "Asha", "phone": PHONE}
    done = await turn(sid, NEXT, data)
    assert get_card(done) == card and "try again" in done["answer"]
    assert not done["tools_used"] and "will call" not in done["answer"]


def test_hostel_question_does_not_assign_a_programme():
    meta = {"request_type": "callback", "update_questions": [QUESTION]}
    assert lead_service.resolve_clean_program(None, meta) == "General enquiry"
    assert lead_service.resolve_clean_program("btech_ece", meta) == "B.Tech ECE"


async def test_timeout_keeps_checked_facts_without_releasing_an_unearned_promise(requests, monkeypatch):
    from app.sru_agent import llm_loop

    sid = uuid.uuid4().hex
    monkeypatch.setattr(agent, "_can_stream", lambda link, ring=None: True)
    monkeypatch.setattr(agent, "_use_model", lambda client: True)

    async def interrupted(self, contents, cfg):
        yield "text", "You can check the admission portal for your programme. "
        yield "text", "The official sources do not contain these details. We have escalated it."
        self.link["error_kind"] = "busy"
        raise llm_loop.ModelUnavailable("agent request time budget exhausted")

    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", interrupted)
    events = [e async for e in agent.run_agent("How do I get university updates?", sid, "partial",
              client=object(), source="typed", require_contact_details=True)]
    done = events[-1]
    assert "check the admission portal" in done["answer"] and updates.MISSING in done["answer"]
    assert done["telemetry"]["fallback_reason"] == "stream_interrupted"
    assert get_card(done)["missing"] == ["name", "phone"]
    visible = "".join(e.get("delta", "") for e in events) + done["answer"]
    assert "official sources" not in visible and "escalated" not in visible
    assert not requests
