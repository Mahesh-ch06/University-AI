"""Admission policy knowledge from the Dec 2026 beta review (testers' handwritten notes and the 1,023-chat export).

Each test is a failure seen in beta, rewritten with synthetic details: no real names, numbers or chats.
"""
from __future__ import annotations

import asyncio
import re
import uuid

import pytest
from google.genai import types

from app.services import app_settings
from app.sru_agent import agent, campus_life, fact_service, fees, memory, quick_facts

POLICY_FACTS = ("fact.admissions.routes_and_entrance", "fact.admissions.management_quota",
                "fact.admissions.lateral_entry", "fact.admissions.refund_on_cancellation", "fact.campus.transport")


# ---- the facts registry --------------------------------------------------------------------------------------------
def test_policy_facts_are_registered_with_source_status_and_open_questions():
    for fid in POLICY_FACTS:
        f = fact_service.get_fact(fid)
        assert f is not None, fid
        assert f.source and f.verification_status in ("verified", "university_reported"), fid
        assert fact_service._is_active(f), fid
        assert "needs_admin_confirmation" in f.metadata, fid      # what the university still has to confirm
    assert fact_service.get_fact("fact.admissions.management_quota").metadata["offered"] is True
    assert fact_service.get_fact("fact.admissions.routes_and_entrance").metadata[
        "entrance_exam_required_for_regular_ug"] is False
    lateral = fact_service.get_fact("fact.admissions.lateral_entry")
    assert lateral.metadata["ecet_required"] is True and lateral.metadata["entry_year"] == 2
    assert fact_service.get_fact("fact.admissions.refund_on_cancellation").metadata["refund_on_cancellation"] is False


def test_policy_fact_amounts_match_the_fee_circular():
    data = fees.load_data()
    assert fact_service.get_fact("fact.campus.transport").metadata["annual_charge"] == data["charges"]["bus"]["amount"]
    lateral = [c for c in data["special_concessions"] if "lateral" in str(c).lower()]
    assert lateral and str(fact_service.get_fact("fact.admissions.lateral_entry").metadata[
        "lateral_concession_per_year"]) in str(lateral[0]).replace(",", "")


# ---- retrieval: the rule asked about, never the university highlights ------------------------------------------------
@pytest.mark.parametrize("question,fact_id", [
    ("is there a management quota", "fact.admissions.management_quota"),
    ("can i get a management seat in cse", "fact.admissions.management_quota"),
    ("is there any entrance test", "fact.admissions.routes_and_entrance"),
    ("do i need to write an entrance exam for btech", "fact.admissions.routes_and_entrance"),
    ("can i get admission without ecet", "fact.admissions.lateral_entry"),
    ("i have a diploma, can i join btech", "fact.admissions.lateral_entry"),
    ("is there a refund if i cancel my admission", "fact.admissions.refund_on_cancellation"),
    ("which bus routes are there", "fact.campus.transport"),
])
def test_a_policy_question_gets_its_own_fact_only(question, fact_id):
    picked = [f.fact_id for f in fact_service.retrieve(question, k=6)]
    assert picked and picked[0] == fact_id, picked
    assert not [p for p in picked if p.startswith(("fact.rankings", "fact.placements"))], picked


@pytest.mark.parametrize("message", ["Haha", "fuck your admission", "Wtf meaning", "ok", "tell me a joke"])
def test_a_message_about_no_topic_gets_no_facts(message):
    # beta: abuse and reactions were given rankings and packages to "answer" with
    assert fact_service.retrieve(message, k=6) == []


@pytest.mark.parametrize("question", ["why choose sru", "tell me about sru", "is sru good"])
def test_a_broad_question_still_gets_the_strongest_facts(question):
    aspects = {f.metadata["aspect"] for f in fact_service.retrieve(question, k=4)}
    assert len(aspects) >= 3


def test_the_broad_set_can_be_asked_for_explicitly():
    assert fact_service.retrieve("what makes this place different", k=4) == []
    assert len(fact_service.retrieve("what makes this place different", k=4, broad=True)) == 4


# ---- fast answers -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("message", ["can i get admission without ecet", "i didnt write ecet, can i join lateral entry",
                                     "no ecet rank, can i get btech 2nd year admission"])
def test_lateral_entry_without_ecet_is_never_confirmed(message):
    got = quick_facts.answer(message)
    assert got is not None
    assert not re.search(r"\byes\b", got.text, re.I)
    assert "ECET" in got.text and "can't confirm" in got.text


def test_lateral_entry_details_come_from_the_fact():
    got = quick_facts.answer("lateral entry eligibility")
    assert got is not None
    text = got.text
    assert "second year" in text and "3 years (6 semesters)" in text and "ECET" in text
    assert fees.inr(15000) in text and "Admissions Office" in text
    assert not text.startswith("Yes")


def test_a_bus_question_is_transport_not_a_tuition_card():
    got = quick_facts.answer("bus fee for my route")
    assert got is not None and not got.cards
    assert fees.transport_fee_notice() in got.text and "₹" not in got.text
    assert "transport@sru.edu.in" in got.text and "at the time of joining" in got.text
    assert "varies by distance" not in got.text


def test_one_contact_detail_asked_gets_that_detail_only():
    from app.sru_agent import config
    email = quick_facts.answer("admissions email id")
    assert email is not None and config.ADMISSIONS_EMAIL in email.text and config.ADMISSIONS_PHONE not in email.text
    phone = quick_facts.answer("what is the admissions phone number")
    assert phone is not None and config.ADMISSIONS_PHONE in phone.text and config.ADMISSIONS_EMAIL not in phone.text
    full = quick_facts.answer("contact details of sru admissions")
    assert full is not None and config.ADMISSIONS_EMAIL in full.text and config.ADMISSIONS_PHONE in full.text


def test_counsellor_hours_come_from_the_admin_settings():
    before = {k: app_settings.get(k) for k in ("office_hours_start", "office_hours_end", "office_days")}
    app_settings.set_for_tests(office_hours_start="10:00", office_hours_end="16:30", office_days=[0, 1, 2, 3, 4])
    try:
        for message in ("counsellor timings", "when are counsellors available"):
            got = quick_facts.answer(message)
            assert got is not None and "10:00–16:30" in got.text and "Mon–Fri" in got.text, message
            assert "24" not in got.text
    finally:
        app_settings.set_for_tests(**before)


def test_sports_in_the_handbook_are_never_called_unlisted():
    for sport in ("volleyball", "kabaddi", "table tennis", "chess"):
        got = campus_life.answer(f"is there {sport} in campus")
        assert got is not None and "isn't among" not in got.text, sport
    got = campus_life.answer("is there a swimming pool")
    assert got is None or "isn't among" in got.text or "swimming" not in got.text.lower() or "confirm" in got.text


def test_the_bus_step_of_the_fee_journey_quotes_the_circular():
    import inspect
    from app.sru_agent import fee_journey
    assert "varies by distance" not in inspect.getsource(fee_journey)


# ---- the model gets the policy fact, not the highlights ---------------------------------------------------------------
class _Model:
    def __init__(self):
        self.prompts = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        self.prompts.append(str(config.system_instruction))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="Here is what I found.")]))])


def _run(monkeypatch, messages):
    app_settings.set_for_tests(ai_answers=True)
    fake = _Model()
    monkeypatch.setattr(agent, "get_client", lambda *a, **k: fake)
    monkeypatch.setattr(agent.config, "GEMINI_API_KEY", "")

    async def go():
        sid, conv = f"policy-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
        await memory.update_profile(sid, name="Asha Verma", phone="9000012345", welcome_actions_shown=True)
        for m in messages:
            [ev async for ev in agent.run_agent(m, sid, conv, source="typed", require_contact_details=True)]
    asyncio.run(go())
    return fake.prompts


@pytest.mark.parametrize("question,fact_id", [
    ("is there a management quota", "fact.admissions.management_quota"),
    ("is there any entrance test", "fact.admissions.routes_and_entrance"),
    ("is there a refund if i cancel my admission", "fact.admissions.refund_on_cancellation"),
])
def test_the_model_answers_a_policy_question_from_its_fact(monkeypatch, question, fact_id):
    prompts = _run(monkeypatch, [question])
    assert prompts, "the model writes this answer"
    facts_block = prompts[-1].split("VERIFIED FACTS FOR THIS QUESTION (use these", 1)
    assert len(facts_block) == 2 and fact_id in facts_block[1]
    assert "[fact.rankings." not in facts_block[1] and "[fact.placements." not in facts_block[1]
