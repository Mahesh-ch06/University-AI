"""Policy, evidence and state checks. No real model, notifications or private data."""
import uuid
from urllib.parse import unquote

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.sru_agent import agent, config, details_forms, eligibility, fees, llm_loop, memory, tools, understanding
from app.sru_agent.router import router
from tests.test_v417_model_first import Recorder, RateLimited, _text
from tests.test_applicant_context import chat


@pytest.mark.parametrize("question", [
    "Why is SRU bad?", "Is this college a waste of money?", "Is SRU’s reputation poor?",
    "Worth it?", "Will everyone get 51 LPA?", "Worth the cost?", "Why SRU instead of KITSW?",
    "I'm worried about placements", "Is my daughter safe?", "What if I get 52%?",
    "Can I join with BiPC?", "Fees too expensive", "SRU lo placements nijanga baguntaya?",
    "నాకు ఉద్యోగం వస్తేనే ఫీజు చెల్లించగలను", "Can you guarantee admission?",
])
def test_short_reasoning_questions_are_not_downgraded(question):
    order, _, tier = llm_loop.select_model_tier(question, has_tools=False, speculative_single_round=True,
                                               fallback_models=(config.AGENT_LITE_MODEL, config.AGENT_MODEL))
    assert tier == "standard" and order == [config.AGENT_MODEL, config.AGENT_LITE_MODEL]


def test_long_fact_and_existing_plan():
    question = "Please could you tell me the exact opening time of the main library on campus on Saturdays?"
    assert llm_loop.select_model_tier(question)[2] == "lite"
    for plan in [understanding.Understanding("Advice", strategy="advice"),
                 understanding.Understanding("Two topics", asks=[{}, {}]),
                 understanding.Understanding("Maybe", hypothetical=True)]:
        assert llm_loop.select_model_tier("And me?", plan=plan)[2] == "standard"


def test_qualification_and_unknown_subjects():
    options = eligibility.alternatives(51, interest="I like design")
    assert options[0]["key"] == "bdes"
    assert all(r["minimum"] <= 51 and r["year"] == config.ADMISSION_YEAR for r in options)
    assert not eligibility.alternatives(49.99)
    assert not eligibility.alternatives(51, year="2030-31")
    assert not eligibility.alternatives(89, level="pg", qualification="Intermediate")
    assert not eligibility.alternatives(90, qualification="polytechnic diploma")
    pg = eligibility.alternatives(60, level="pg", qualification="Bachelor's degree")
    assert pg and all(fees.is_pg_program(r["key"]) and r["fit"] == "check" for r in pg)
    assert "ECET" in eligibility.guidance("Can I join after a diploma?", {})
    assert "first class" in eligibility.options_text(qualification="agriculture diploma")
    assert eligibility.assess("bca", 51)["eligible"] is None
    assert eligibility.assess("btech_cse", 92)["eligible"] is None


def test_bipc_only_matching_tracks():
    advice = fees.check_eligibility("btech_iep", stream="BiPC")
    assert advice["eligible"] is False and "MPC" in advice["explanation"]
    assert "Biotechnology" in advice["explanation"] and "Agriculture" in advice["explanation"]
    assert "Applied Chemistry" in advice["explanation"] and "Engineering Physics" not in advice["explanation"]
    assert "ask_student" not in advice


@pytest.mark.parametrize("mode", ["strict", "unrecognised", "value_first", "optional"])
def test_api_contact_contract(mode, monkeypatch):
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", mode)
    app = FastAPI()
    app.include_router(router)
    api = TestClient(app)
    path = "/api/v1/agent/"
    table = api.get(path + "fee-config")
    assert "no-store" in table.headers["cache-control"]
    assert ("slabs" in table.json()["programs"][0]) is False
    assert ("tuition_per_year" in api.get(path + "programs").json()["programs"][0]) is False
    body = {"program": "btech_cse"}
    assert api.post(path + "calculate", json=body).is_success is False
    personalised = {**body, "percent": 92}
    assert api.post(path + "calculate", json=personalised).is_success is False
    assert api.post(path + "calculate", json={**body, "hostel": "ac_4"}).is_success is False
    sid = uuid.uuid4().hex
    assert api.put(path + "profile", json={"session_id": sid, "name": "Asha", "phone": "9876543210"}).is_success
    headers = {"X-Session-Id": sid}
    assert api.post(path + "calculate", headers=headers, json=personalised).json()["scholarship_percent"] == 30
    assert "slabs" in api.get(path + "fee-config", headers=headers).json()["programs"][0]
    assert api.post(path + "calculate", json=personalised).is_success is False


@pytest.mark.parametrize("question", ["Just tell me the B.Tech CSE standard fee.", "CSE fees entha?", "cse feez"])
async def test_public_only_does_not_use_saved_marks(question, monkeypatch, chat):
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "value_first")
    await memory.update_profile(chat.sid, percent=92, board="state_board")
    done = await chat(question, phone=False)
    assert "₹" not in done["answer"] and "30%" not in done["answer"]
    assert done["cards"][0]["missing"] == ["name", "phone"]
    private = await chat("Calculate my CSE fee with 92%", phone=False)
    assert "₹" not in private["answer"] and private["cards"][0]["reason"] == "fee"
    assert not (await chat.state()).get("pending_action")


async def test_explicit_standard_lookup_and_correction(monkeypatch):
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "optional")
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, percent=92, board="state_board", name="Asha", phone="9000012345")
    recorder = Recorder([_text("Standard tuition is ₹3,40,000 per year.")])
    done = [e async for e in agent.run_agent("Standard CSE fees", sid, "c", source="typed",
                                             client=recorder, require_contact_details=True)][-1]
    assert "₹1,70,000" in done["answer"] and "₹3,40,000" not in done["answer"]
    assert all(c["type"] != details_forms.CONTACT_CARD for c in done["cards"])
    assert (await memory.get_profile(sid))["percent"] == 92
    assert not recorder.prompts and "₹2,38,000" not in done["answer"]
    assert not details_forms.needs_phone("Placements please, not scholarships.")
    assert details_forms.needs_phone("I need fees, not scholarships.")


@pytest.mark.parametrize("question,required", [
    ("I got 51% in Intermediate. Can I join SRU?", ("51%", "50%", "BBA")),
    ("I studied BiPC. Can I join B.Tech IEP?", ("BiPC", "MPC", "Biotechnology")),
    ("How do I apply for admission?", ("Register", "upload", "offer")),
])
async def test_unavailable_model_uses_verified_evidence(question, required, monkeypatch):
    monkeypatch.setattr(config, "AGENT_RETRY_DELAYS", ())
    result = [e async for e in agent.run_agent(question, uuid.uuid4().hex, "c", client=RateLimited(),
                                               source="typed", require_contact_details=True)][-1]
    assert result["type"] == "done" and all(term in result["answer"] for term in required)
    assert result["answer"].count("?") <= 1 and "₹" not in result["answer"]


async def test_two_clear_sibling_results_in_one_message(chat):
    await chat("My son got 94% in MPC. My daughter wants BBA. She got 58%.")
    state = await chat.state()
    assert state["active_applicant"] == "daughter" and state["applicant_details"]["percent"] == 58
    assert state["active_program"] == "bba"
    await chat("Go back to my son's fee calculation.")
    state = await chat.state()
    assert state["active_applicant"] == "son" and state["applicant_details"]["percent"] == 94
    assert not state.get("active_program")
    await chat("What if he gets 51% instead?")
    assert (await chat.state())["applicant_details"]["percent"] == 94


async def test_whatsapp_uses_the_actual_staged_snapshot(chat):
    await chat("My son got 94% in Inter MPC and wants CSE.")
    await chat("Calculate his fee")
    await chat("My daughter wants BBA. She got 58% in Inter.")
    await chat("Calculate her fee")
    await chat("Go back to my son's fee calculation.")
    await chat("What if he gets 51% instead?")
    blocked = await chat("Share this estimate on WhatsApp")
    assert "wa.me/" not in blocked["answer"]
    await chat("Continue using his original marks.")
    link = await chat("Can you share this estimate on WhatsApp?")
    answer = unquote(link["answer"])
    assert "wa.me/?text=" in answer and "CSE" in answer and "₹2,63,000" in answer
    assert "BBA" not in answer and "sent" not in answer.lower()
    old = await chat("Share this estimate on WhatsApp", reply_context={
        "applicant": "son", "is_latest_estimate": False, "fee_cards": [{"type": "fee_tuition"}]})
    assert "wa.me/" not in old["answer"]


async def test_stale_estimate_cannot_cross_programs():
    ctx = {"conv_state": {"active_program": "bba"}, "profile": {"last_fee": tools._fee_summary(fees.calculate_fee("cse"))}}
    assert "whatsapp_share_url" not in await tools.run_tool("share_fee_estimate", {}, ctx)


async def test_parent_evidence_is_actually_retrieved():
    model = Recorder([_text("Hostels have CCTV and biometric roll call.")])
    answer = [e async for e in agent.run_agent("Is the hostel safe for my daughter?", uuid.uuid4().hex,
                                              "c", client=model, source="typed", require_contact_details=True)][-1]
    assert "CCTV" in answer["answer"]
    assert all(term in model.prompts[0] for term in ("CCTV", "8:30", "ambulance", "biometric"))


async def test_a_refused_number_keeps_the_form_and_new_topics_are_answered(chat):
    await chat("CSE fee", phone=False)
    answer = await chat("I don't want to give my mobile number.", phone=False)
    assert answer["cards"][0]["type"] == "contact_details_form" and "can’t be skipped" in answer["answer"] and "₹" not in answer["answer"]
    assert (await chat.state()).get("gate_pending") == "CSE fee"
    assert "8:00" in (await chat("Library hours?", phone=False))["answer"]


async def test_correction_has_placement_evidence_even_at_capacity(monkeypatch):
    monkeypatch.setattr(config, "AGENT_RETRY_DELAYS", ())
    events = [e async for e in agent.run_agent("I asked about placements, not scholarships.", uuid.uuid4().hex,
                                               "c", source="typed", client=RateLimited(), require_contact_details=True)]
    answer = events[-1]
    assert "placement" in answer["answer"].lower() and "LPA" in answer["answer"]
    assert "scholarship" not in answer["answer"].lower() and not answer["cards"]
    assert answer["answer"].startswith("• ") and "as reported by SRU" in answer["answer"]


async def test_gate_blocks_text_and_preserves_placement_figures():
    for answer in ("Your tuition is ₹3,40,000", "You can get a 30% scholarship"):
        ev, form = await agent._fee_locked({"answer": answer}, "What would I pay?", uuid.uuid4().hex, "c")
        assert form and form["reason"] == "fee" and answer not in ev["answer"]
    assert not details_forms.contains_fee_amount("The highest package was ₹51 LPA.\n\nYou scored 51%.")


async def test_no_claim_of_sending_or_fake_share_link(chat):
    done = await chat("Can you share this estimate on WhatsApp?")
    assert "wa.me/" not in done["answer"] and "no estimate" in done["answer"].lower()


def test_diploma_is_not_an_intermediate_result():
    from app.sru_agent import fee_intake
    assert "percent" not in fee_intake.parse_details("I scored 85% in my polytechnic diploma.")


async def test_active_room_choice_survives_a_library_question(chat):
    await chat("My son got 94% in Inter MPC and wants CSE.")
    q = await chat("Show his full fee including AC hostel")
    choice = next(c for c in q["suggestions"] if "3-sharing" in c)
    assert "8:00" in (await chat("When does the library open?"))["answer"]
    await chat(choice, source="button")
    state = await chat.state()
    assert state["applicant_details"]["percent"] == 94 and state["fee_eval"]["hostel"] == "ac_3"


async def test_legacy_value_first_flag_cannot_bypass_mobile(monkeypatch, chat):
    monkeypatch.setattr(config, "FEE_CONTACT_POLICY", "value_first")
    q = await chat("What are the standard fees?", phone=False)
    assert q["cards"][0]["missing"] == ["name", "phone"] and "₹" not in q["answer"]
    assert "₹" not in (await chat("CSE", phone=False))["answer"]


def test_only_explicit_results_are_paired():
    from app.sru_agent import applicants
    for message in ("My son got 94%. My daughter wants BBA. He got 58%.",
                    "My son got 94%. My daughter might get 58%.",
                    "My son got 94%. My daughter got 58% scholarship."):
        assert not applicants.separate_results(message, {})


async def test_hypothetical_wa_and_unknown_application_never_become_actions():
    ctx = {"preview": True, "profile": {}}
    assert (await tools.run_tool("share_fee_estimate", {}, ctx))["status"] == "preview_only"
    assert (await tools.run_tool("request_counsellor_callback", {}, ctx))["status"] == "preview_only"


@pytest.mark.parametrize("question", [
    "What CGPA do I need to sit for placements?",
    "What GPA is required for campus recruitment?",
    "Can I get a placement with a backlog?",
    "Placements ki minimum CGPA entha?",
])
async def test_placement_requirements_keep_general_and_top_recruiter_rules_together(question):
    model = Recorder([_text("Check the recruitment criteria for your drive.")])
    events = [e async for e in agent.run_agent(question, uuid.uuid4().hex, "c", client=model,
                                               source="typed", require_contact_details=True)]
    assert events[-1]["type"] == "done"
    if "cgpa" in question.lower() or "backlog" in question.lower():
        # The focused handbook answer on main deliberately bypasses the model.
        assert not model.prompts
        assert any(s["document_id"] == "05_career_and_placement_policy.md" for s in events[-1]["sources"])
        assert all(term in events[-1]["answer"] for term in
                   ("general placement drives", "6.0", "top recruiters", "7.5", "no active backlogs"))
        return
    prompt = model.prompts[0]
    assert "05_career_and_placement_policy.md" in prompt
    assert all(term in prompt for term in ("general campus placements", "6.0", "Top Recruiters", "7.5", "no active backlogs"))


@pytest.mark.parametrize("question", ["And the average?", "What is the average package?", "Average salary entha?"])
async def test_placement_average_retrieves_current_engineering_policy(question):
    query = agent._contextual_query(question, active_topic="placements")
    context = await agent._hybrid_handbook_context(query)
    assert "23_engineering_average_dec2026.md" in context
    assert "6.5 LPA" not in context and "6 LPA** across graduating" not in context
    assert "₹8–10 LPA" in context and "graduating engineering disciplines" in context


def test_grades_and_averages_on_other_topics_do_not_pull_in_placement_rules():
    for question in ("How do I convert CGPA to percentage?", "What is the average hostel fee?"):
        query = agent._contextual_query(question, active_topic="placements")
        assert "general campus placements" not in query and "graduating engineering disciplines" not in query
