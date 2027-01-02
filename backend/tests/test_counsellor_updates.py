"""Question follow-up goes to the admissions queue only from a confirmed form."""
import uuid

import pytest

from app.services import app_settings, lead_service, copilot_service
from app.sru_agent import agent, details_forms, counsellor_updates as updates, memory, tools
from app.sru_agent.router import AgentRequest
from app.schemas.lead import LeadCreate
from app.models.lead import ProspectiveLead

QUESTION = "What is the median salary for ECE?"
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


@pytest.mark.parametrize("via_form", ["profile", "opt_in", "typed"])
async def test_renewal_resumes_after_mobile_capture(requests, via_form):
    sid = uuid.uuid4().hex
    question = "What minimum CGPA do I need to keep my scholarship in the second year?"
    gate = await turn(sid, question)
    assert [c["type"] for c in gate["cards"]] == ["contact_details_form"]
    if via_form == "profile":
        await memory.update_profile(sid, name="Asha", phone=PHONE)
    elif via_form == "opt_in":
        from app.sru_agent import router
        await router.update_profile(router.ProfileUpdate(
            session_id=sid, name="Asha", phone=PHONE, lead={"consent": True, "reason": "fee", "pending_question": question}))
    if via_form == "typed":
        assert "minimum CGPA" not in (await turn(sid, PHONE))["answer"]           # the name is still missing
    done = await turn(sid, "Asha Verma" if via_form == "typed" else question)
    assert "minimum CGPA" in done["answer"] and "counsellor can check" in done["answer"]
    assert get_card(done)["missing"] == []
    assert PHONE not in str((done["answer"], done["cards"], done["suggestions"]))
    assert (await memory.get_conversation_state(sid, "chat"))["update_offer"]["question"] == question
    if via_form != "opt_in":
        assert not requests
    else:
        assert len(requests) == 1
        lead = requests[0]
        assert lead["phone"] == PHONE and lead["name"] == "Asha"
        assert lead["metadata"]["consent"] is True
        assert lead["metadata"]["request_type"] in ("fee_enquiry", "conversational_lead")
        assert PHONE not in str(lead["metadata"].get("pending_question"))
        assert not lead["metadata"].get("update_questions")    # no follow-up task without the confirmed form


async def test_new_question_after_mobile_capture_replaces_pending_topic(requests):
    sid = uuid.uuid4().hex
    await turn(sid, "What minimum CGPA do I need to keep my scholarship in the second year?")
    await memory.update_profile(sid, phone=PHONE)
    other = "Can parents stay in the campus guest house?"
    result = await turn(sid, other)
    assert get_card(result)["missing"] == ["name"]
    state = await memory.get_conversation_state(sid, "chat")
    assert not state.get("gate_pending") and state["update_offer"]["question"] == other
    assert not requests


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
    assert "try again" in retry["answer"] and get_card(retry) == {**card, "review": True}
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

    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: streaming)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", fake_stream)
    events = [ev async for ev in agent.run_agent("How do I get university updates?", sid, conv,
              source="typed", require_contact_details=True, client=Recorder([reply]))]
    result = events[-1]
    assert result["type"] == "done" and get_card(result)["missing"] == ["name", "phone"]
    assert "ask Admissions" in result["answer"]
    assert "SR University hasn’t confirmed how you get university updates." in result["answer"]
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
    assert get_card(done) == {**card, "review": True} and "try again" in done["answer"]
    assert not done["tools_used"] and "will call" not in done["answer"]


def test_hostel_question_does_not_assign_a_programme():
    meta = {"request_type": "callback", "update_questions": ["Can I taste the hostel food?"]}
    assert lead_service.resolve_clean_program(None, meta) == "General enquiry"
    assert lead_service.resolve_clean_program("btech_ece", meta) == "B.Tech ECE"


async def test_timeout_keeps_checked_facts_without_releasing_an_unearned_promise(requests, monkeypatch):
    from app.sru_agent import llm_loop

    sid = uuid.uuid4().hex
    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: True)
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
    assert "check the admission portal" in done["answer"] and updates.MISSING not in done["answer"]
    assert "don’t have a confirmed answer to “How do I get university updates” yet" in done["answer"]
    assert done["telemetry"]["fallback_reason"] == "stream_interrupted"
    assert get_card(done)["missing"] == ["name", "phone"]
    visible = "".join(e.get("delta", "") for e in events) + done["answer"]
    assert "official sources" not in visible and "escalated" not in visible
    assert not requests


@pytest.mark.parametrize("text", [
    "No mention of this in the official website.",
    "We are escalating your query. Our admissions counsellor will contact you soon.",
    "We’ll email you when we have the answer.",
    "Your enquiry is being forwarded to the department.",
    "You’ll receive an email once the university responds.",
    "I’m escalating your question.",
    "The official source does not have this.",
    "I will send you an email.",
])
def test_unconfirmed_handoff_and_missing_source_variants(text):
    assert updates.polish(text) == updates.MISSING


@pytest.mark.parametrize("text, missing", [
    ("The provided context doesn't say which batches qualify.", "which batches qualify"),
    ("The **official sources** do not include the date.", "the date"),
    ("The available information doesn't specify the start date. Please share your email address.", "the start date"),
])
def test_a_missing_source_is_never_mentioned_and_the_detail_is_named(text, missing):
    """24 Dec 2026: a reply says which detail the university has not confirmed, instead of "This information"."""
    assert updates.polish(text) == f"SR University hasn’t confirmed {missing}."
    assert updates.needs_update(updates.polish(text))


def test_keep_supported_detail_and_remove_inline_contact_requests():
    detail = "SRU offers hostel accommodation."
    assert updates.polish(detail[:-1] + ", but the provided documents don't mention weekend timings.") == (
        detail + " SR University hasn’t confirmed weekend timings.")
    gap = "I can't confirm Sunday hours."
    assert updates.polish(gap + " Please provide your email, name and mobile number.") == (
        "SR University hasn’t confirmed Sunday hours.")
    assert updates.needs_update(gap)


@pytest.mark.parametrize("contact", [{}, {"name": "Asha"}, {"phone": PHONE}, {"name": "Asha", "phone": PHONE}])
async def test_direct_callback_needs_no_model_and_waits_for_form(requests, contact):
    from .test_v417_model_first import Recorder

    client = Recorder()
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, **contact)
    events = [e async for e in agent.run_agent("Call me back", sid, "chat", source="typed", client=client,
                                                require_contact_details=True)]
    card = get_card(events[-1])
    assert not requests and not client.requests
    assert card.get("callback_only") and card["missing"] == [k for k in ("name", "phone") if k not in contact]
    assert len([e for e in events if e["type"] == "card"]) == 1
    data = {"name": "Asha", "phone": PHONE}
    result = await turn(sid, NEXT, {"offer_id": card["offer_id"], "consent": True,
                                    "phone_last4": card["phone_last4"], **{k: data[k] for k in card["missing"]}})
    assert "will call you" in result["answer"] and "has an update" not in result["answer"]
    assert len(requests) == 1 and requests[0]["metadata"]["request_type"] == "callback"


async def test_requesting_callback_after_gap_retains_original_question(requests):
    sid = uuid.uuid4().hex
    first = get_card(await turn(sid))
    card = get_card(await turn(sid, "Please call me back"))
    assert card["offer_id"] != first["offer_id"] and not card.get("callback_only") and not requests
    result = await turn(sid, NEXT, {"offer_id": card["offer_id"], "consent": True, "name": "Asha", "phone": PHONE})
    assert "as soon as the university has an update" in result["answer"]
    assert requests[0]["metadata"]["update_questions"] == [QUESTION]


@pytest.mark.parametrize("text", ["Do not call me", "when will you call me?", "Call me Sai", "Call me about fees",
                                  "Call me back tomorrow", "I need to change my callback"])
async def test_callback_shortcut_skips_other_intents(text):
    assert await updates.direct_offer(text, uuid.uuid4().hex, "chat", {}, {}) is None


@pytest.mark.parametrize("receipt", [None, {}, {"status": "new"}, {"status": "rejected", "id": "rejected"}])
async def test_regular_callback_also_requires_real_receipt(requests, monkeypatch, receipt):
    async def save(data):
        return receipt

    monkeypatch.setattr(tools, "_lead_saver", save)
    sid = uuid.uuid4().hex
    result = await tools.tool_request_counsellor_callback(
        {"name": "Asha", "phone": PHONE, "consent": True},
        {"session_id": sid, "profile": {}, "lead_confirmed": True})
    assert result["status"] == "failed"
    assert not (await memory.get_profile(sid)).get("last_lead_id")


@pytest.mark.parametrize("answer", [
    "The scholarship does not cover hostel charges.",
    "The tuition fee does not include transport.",
    "SRU does not provide a guarantee of employment.",
])
def test_confirmed_exclusions_do_not_trigger_followup(answer):
    assert not updates.needs_update(updates.polish(answer))


@pytest.mark.parametrize("question", ["How many seats in CSE?", "How many CSE seats are available?"])
async def test_course_side_question_can_be_sent_without_switching_programme(requests, question):
    from .test_v417_model_first import Recorder, _text

    sid = uuid.uuid4().hex
    await memory.update_profile(sid, phone=PHONE, program_interest="btech_ece")
    await memory.update_conversation_state(sid, "chat", selected_program="btech_ece")
    client = Recorder([_text("The official sources do not contain the requested information. Please send your email.")])
    done = [e async for e in agent.run_agent(question, sid, "chat", source="typed", client=client,
                                             require_contact_details=True)][-1]
    card = get_card(done)
    assert not requests and card["missing"] == ["name"]
    assert "official sources" not in done["answer"] and "email" not in done["answer"]
    await turn(sid, NEXT, {"offer_id": card["offer_id"], "consent": True, "phone_last4": "3210", "name": "Asha"})
    assert requests[0]["metadata"]["update_questions"] == [question]
    assert (await memory.get_profile(sid))["program_interest"] == "btech_ece"
    assert (await memory.get_conversation_state(sid, "chat"))["selected_program"] == "btech_ece"


@pytest.mark.parametrize("question, detail", [
    ("Which campus blocks have wheelchair access?", "wheelchair"),
    ("What documents should I bring for a campus visit?", "document list"),
])
async def test_campus_visit_uncertainty_keeps_the_specific_question(requests, question, detail):
    reply = await turn(uuid.uuid4().hex, question)
    assert detail in reply["answer"] and get_card(reply)["missing"] == ["name", "phone"]
    assert not requests


async def test_short_branch_keeps_topic_for_callback(requests):
    sid = uuid.uuid4().hex
    await memory.update_conversation_state(sid, "chat", active_topic="placements")
    done = {"answer": "I can’t verify a separate CSE average."}
    assert await updates.offer_for(done, "CSE", sid, "chat")
    assert done["_gap_topic"] == "Placement averages" and done["_offer_shown"] is True
    card = get_card(await turn(sid, "Call me back"))
    await turn(sid, NEXT, {"offer_id": card["offer_id"], "consent": True, "name": "Asha", "phone": PHONE})
    assert requests[0]["metadata"]["followup_topic"] == "Placement averages"


@pytest.mark.asyncio
@pytest.mark.parametrize("message,offer", [
    ("How can I get a counsellor update if next year's exact orientation date is pending?", True),
    ("How do I request a callback about the hostel menu?", True),
    ("I only want to understand the callback process. What does it involve?", False),
    ("Is a callback mandatory?", False),
    ("How can I get a counsellor update about transport? Don't call me.", False),
])
async def test_process_questions_are_never_consent(requests, message, offer):
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, name="Asha", phone=PHONE)
    result = await turn(sid, message)
    assert not requests and not result["tools_used"]
    assert "optional" in result["answer"] and PHONE not in result["answer"]
    assert bool([c for c in result["cards"] if c["type"] == updates.CARD]) == offer
    if offer:
        state = await memory.get_conversation_state(sid, "chat")
        assert state["update_offer"]["question"] == message
        assert not get_card(result).get("requested")


@pytest.mark.parametrize("text,subject", [
    ("I can't verify the part-time Ph.D. fee.", "the part-time Ph.D. fee"),
    ("I can’t confirm whether visitors can sample a hostel meal.", "whether visitors can sample a hostel meal"),
    ("We cannot confirm how many **CSE students were placed**.", "how many **CSE students were placed**"),
    ("I couldn't verify that amount.", "that amount"),
])
def test_named_gaps_keep_the_subject_without_claiming_a_saved_request(text, subject):
    reply = updates.polish(text + " Keep the receipt.")
    assert reply == f"SR University hasn’t confirmed {subject}. Keep the receipt."
    assert updates.needs_update(reply) and updates.polish(reply) == reply


def test_process_or_payment_failure_does_not_become_a_university_enquiry():
    for line in ("We couldn't confirm your request.", "I can't verify your payment.", "I cannot confirm your OTP."):
        assert updates.polish(line) == line


def test_polished_gap_avoids_repeated_university_name():
    assert updates.polish("We can’t confirm whether SR University offers MBBS for 2027-28 yet.") == (
        "SR University hasn’t confirmed whether it offers MBBS for 2027-28 yet.")


def test_polished_gap_never_claims_a_question_was_sent():
    """Decision D1: no "awaiting confirmation" unless a real request was sent to the university."""
    reply = updates.polish("Sure. I can't confirm the hostel laundry timings.")
    assert reply == "Sure. SR University hasn’t confirmed the hostel laundry timings."
    assert "awaiting" not in reply.lower() and updates.polish(reply) == reply


@pytest.mark.parametrize("question", [
    "What minimum CGPA do I need to keep my scholarship in the second year?",
    "What is the salary of the Vice-Chancellor?",
    "How many students failed the semester exams last year?",
])
async def test_pending_detail_offers_one_optional_request_without_contact_or_source_excuses(requests, question):
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, name="Asha", phone=PHONE)
    result = await turn(sid, question)
    answer = result["answer"]
    assert answer.count("SR University") == 1 and "counsellor can check" in answer
    assert all(phrase not in answer.lower() for phrase in ("official source", "will call", "email", "escalated", ",."))
    assert [card["type"] for card in result["cards"]] == [updates.CARD]
    assert get_card(result)["missing"] == []
    state = await memory.get_conversation_state(sid, "chat")
    assert state["update_offer"]["question"] == question
    assert not requests and not result["tools_used"]
