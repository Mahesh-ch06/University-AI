"""Conversation regressions using synthetic families, local facts and scripted providers."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from types import SimpleNamespace

import pytest

from app.sru_agent import (
    agent, conversation, education_loans, fee_plan, guidance, handbook_context,
    llm_loop, memory, postprocess, tools, understanding,
)
from app.sru_agent.lingo import localize
from app.sru_agent.lingo.registry import ROMAN
from tests.test_applicant_context import GIRL, SON, chat  # noqa: F401
from tests.test_language_and_answer_quality import _chat

BARE = "Official university records do not specify this. Please contact the Admissions Office."
GYM = "Is there a gym inside the girls' hostel?"
RISK = "If my child joins 2+2 IEP and is refused a US visa, will the completed years be wasted?"


@pytest.mark.parametrize("query, language", [
    ("మా అబ్బాయికి ౯౮% వస్తే ఫీజు ఎంత?", "te"),
    ("Maa abbayiki 98% vasthe fee entha?", "te"),
    ("अगर मेरे बेटे को ९८% मिले तो फीस कितनी होगी?", "hi"),
    ("माझ्या मुलाला ९८% मिळाले तर फी किती?", "mr"),
])
async def test_an_alternative_for_the_son_cannot_change_the_daughter(chat, query, language):
    await chat(SON)
    await chat(GIRL)
    answer = await chat(query)
    assert answer["language"]["language"] == language
    assert "CSE" in answer["answer"] and "₹1,36,000" in answer["answer"]
    assert "BBA" not in answer["answer"]
    current = await chat.state()
    assert current["active_applicant"] == "daughter"
    assert current["applicant_details"]["percent"] == 82
    assert current["other_applicants"]["son"]["applicant_details"]["percent"] == 94


async def test_switch_and_resume_keeps_conversation_language(chat):
    await chat(SON)
    await chat("Wait—what if I'm asking for my daughter who wants BBA with 82% in CBSE?")
    current = await chat.state()
    assert current["active_applicant"] == "daughter" and current["active_program"] == "bba"
    await memory.update_conversation_state(chat.sid, "chat", language_override={"language": "mr", "script": "roman"})
    done = await chat("Calculate my son's CSE fee again.")
    assert done["language"]["language"] == "mr"
    assert (await chat.state())["applicant_details"]["percent"] == 94


@pytest.mark.parametrize("query", [
    "Maa abbayi fee entha?", "Mere bete ki fee kitni hai?", "What is my son's fee?",
])
async def test_family_fee_uses_the_named_childs_confirmed_marks(chat, query):
    await chat(SON)
    await chat(GIRL)
    await chat("माझ्या मुलाला 98% मिळाले तर फी किती?")
    result = await chat(query)
    assert "CSE" in result["answer"] and "₹1,19,000" in result["answer"]
    assert "₹1,02,000" in result["answer"] and "₹1,36,000" not in result["answer"]
    state = await chat.state()
    assert state["active_applicant"] == "son" and state["applicant_details"]["percent"] == 94
    assert state["other_applicants"]["daughter"]["applicant_details"]["percent"] == 82


async def test_family_fee_still_needs_contact_and_plain_tuition_stays_standard(chat):
    await chat(SON, phone=False)
    gated = await chat("Maa abbayi fee entha?", phone=False)
    assert "₹" not in gated["answer"]
    assert any(card["type"] == "contact_details_form" for card in gated["cards"])
    assert "₹" not in (await chat("9876543210", phone=False))["answer"]         # the name is still missing
    resumed = await chat("Asha Verma", phone=False)
    assert "CSE" in resumed["answer"] and "₹1,19,000" in resumed["answer"]
    standard = await chat("What is the B.Tech CSE tuition?")
    assert "₹1,70,000" in standard["answer"] and "before scholarships" in standard["answer"]
    assert (await chat.state())["applicant_details"]["percent"] == 94


async def test_personal_fee_combines_room_without_other_applicants(chat):
    answer = await chat("My son got 94% in Inter. Calculate his B.Tech CSE fee with AC 3-sharing hostel.")
    assert "₹1,19,000" in answer["answer"] and "₹1,45,000" in answer["answer"]
    assert "₹20,000" in answer["answer"] and len(answer["cards"]) == 1
    alt = await chat("What if he gets 51% in Inter and rank 45,000 in EAPCET? What will his CSE fee be?")
    assert "51%" in alt["answer"] and "55%" in alt["answer"] and "₹" not in alt["answer"]
    assert (await chat.state())["applicant_details"]["percent"] == 94


async def test_anonymous_estimate_has_no_inherited_program_or_rank(chat):
    await chat(SON)
    q = ("If a student has 95% in Inter, a national-level sports achievement and is an only girl child "
         "from Telangana, how much discount will she get?")
    result = await chat(q)
    assert "Which programme" in result["answer"] and "₹" not in result["answer"]
    result = await chat(q.replace("in Inter", "in Inter for B.Tech CSE"))
    assert "₹1,32,000" in result["answer"] and "proof" in result["answer"]
    result = await chat("What if she gets 98% in Inter for B.Tech CSE and is an only girl child? Does she get ₹1,51,000 off?",
                        conv="independent")
    assert "₹1,36,000" in result["answer"] and "second special concession" in result["answer"]
    assert "If approved" in result["answer"]
    assert (await chat.state())["applicant_details"]["percent"] == 94


def test_category_mentions_are_hypotheses_never_proof():
    assert not fee_plan.described_concessions("not an only girl child")
    assert not fee_plan.described_concessions("without national-level sports")
    assert len(fee_plan.described_concessions("only girl child and only girl child")) == 1


def test_narrower_follow_up_uses_only_previous_topic_words():
    turn = conversation.read("No, inside the building itself?", [{"role": "user", "text": GYM + " Testname 9876543210"}])
    search = turn.search("inside the building itself")
    assert all(x in search for x in ("gym", "girls", "hostel"))
    assert "testname" not in search and "9876543210" not in search
    assert turn.repeat and turn.refine
    assert not conversation.read("Is there an ATM?", [{"role": "user", "text": GYM}]).prior
    assert not conversation.read("What about weekend library access?", [{"role": "user", "text": GYM}]).prior
    assert not conversation.read("What if he gets 91%?", [{"role": "user", "text": "What if he gets 92%?"}]).repeat


def test_narrow_answer_limits_the_claim_and_does_not_repeat_the_overview(monkeypatch):
    passages = handbook_context._passage_block("Hostels", "04_hostels_example.md", "Gymnasium with fitness trainers")
    turns, fake = _chat(monkeypatch, [BARE, BARE], [GYM, "No, inside the building itself?"], passages)
    first, second = [t[-1]["answer"] for t in turns]
    assert "trainers" in first and "SR University hasn’t confirmed whether" in first
    assert "girls" in second and "warden" in second and "trainers" not in second
    assert len(fake.asked) == 2
    assert "trainers" not in guidance.helpful_gap(GYM, "04_hostels_\n\n[other]\nGymnasium with fitness trainers")


@pytest.mark.parametrize("answer", [
    "Official policy does not allow a change after the deadline.",
    "An accessible lift is not available in that block.",
    "The gym is on campus. I can't confirm its exact location.",
    "Call 12345 for help.",
    "I can't confirm this but the library is open on weekends.",
])
def test_substantive_negative_or_partial_answer_survives(answer):
    assert not guidance.empty_referral(answer)


@pytest.mark.parametrize("q, keywords", [
    (RISK, ("credits", "fees", "graduation")),
    ("IEP transfer with backlogs?", ("grades", "cleared")),
    ("Which university awards an IEP degree?", ("awarding institution", "agreement")),
    ("IEP bank balance proof deadline?", ("documents", "partner")),
    ("IEP through EAPCET counselling?", ("seat category", "programme code")),
    ("Can a BiPC student join IEP?", ("prerequisites", "credit")),
    ("How many IEP students went to the USA?", ("cohort", "graduated")),
    ("Where is the robotics lab?", ("campus map", "entrance")),
    ("Which shuttle route has a pickup near me?", ("boarding point", "transport department")),
    ("How many students are in CSE?", ("intake", "enrolment")),
    ("Can I get a refund if I withdraw?", ("refundable", "timeline")),
])
def test_gaps_are_scoped_to_the_decision(q, keywords):
    result = guidance.helpful_gap(q, "")
    assert "can't confirm" in result and all(word in result for word in keywords)
    assert "contact admissions" not in result.lower()


def test_finance_separates_schemes_from_loans():
    q = "Is caste-based fee reimbursement available for Telangana and Andhra Pradesh?"
    note = education_loans.turn_note(q)
    assert "ePASS" in note and "Andhra Pradesh" in note and "PM-Vidyalaxmi" not in note
    assert not education_loans.reimbursement_only(q + " What about a bank loan?")
    assert not guidance.international("What is 2+2?")


def test_multi_question_uses_all_or_no_verified_shortcuts():
    turn = conversation.read("Is there an ATM? Is there WiFi in the hostel?", [])
    assert len(conversation.quick_parts(turn, {}, {})) == 2
    turn = conversation.read("Is there an ATM? Is there an art studio?", [])
    assert not conversation.quick_parts(turn, {}, {})
    assert len(conversation.parts("Hostel lo gym unda mariyu library eppudu open avutundi?")) == 2
    assert len(conversation.parts("What is the difference between CSE and ECE?")) == 1
    assert len(conversation.parts("Is there an ATM? Is there an ATM?")) == 1


async def test_public_multi_has_no_provider_calls(chat):
    done = await chat("What is the attendance rule? What about weekend library access?")
    assert "75%" in done["answer"] and "Sundays" in done["answer"]
    assert not done["cards"] and not chat.model.calls


def test_missing_part_has_one_repair_with_no_tools(monkeypatch):
    question = "Where is the robotics lab? What are library timings?"
    turns, fake = _chat(monkeypatch, ["The library is open on weekdays.",
                                      "I can't confirm the lab location. The library opens on weekdays."], [question])
    assert len(fake.asked) == 2 and "missed part" in fake.asked[-1]
    assert "lab location" in turns[0][-1]["answer"] and "library" in turns[0][-1]["answer"]


def test_plan_preserves_clarification_without_blocking_other_parts():
    plan = understanding.parse(json.dumps(dict(
        asks=[{"ask": "tuition", "cover": "merit"}], additional=["visit", "library"],
        clarify="Which programme", strategy="guided", focus="budget", end_with="question")))
    note = understanding.render(plan)
    assert "visit" in note and "library" in note and "Which programme" in note
    assert "answer nothing else" not in note and "every supported part" in note


def test_wording_drops_filler_but_keeps_meaningful_choice():
    assert postprocess.strip_trailing_filler_question("Great question! Yes. Would you like to know more?") == "Yes."
    assert postprocess.strip_trailing_filler_question("Which branch?") == "Which branch?"


@pytest.mark.parametrize("changed", [
    "CSE ₹80,000, BBA ₹90,000", "BBA ₹90,000, CSE ₹80,000",
    "CSE ₹90,000, BBA ₹80,000 and ₹80,000", "CSE 90,000, BBA ₹80,000",
])
def test_translation_cannot_swap_codes_or_amounts(changed):
    assert localize.why_invalid("CSE ₹90,000, BBA ₹80,000", changed, ROMAN)


async def test_translation_batches_identical_items_and_only_retries_errors(monkeypatch):
    async def noop(*args):
        pass
    monkeypatch.setattr(localize, "_cache_get", noop)
    monkeypatch.setattr(localize, "_cache_put", noop)
    batches = []
    async def translate(prompt):
        batches.append(json.loads(prompt.split("Input: ")[-1]))
        return json.dumps(["Fee ₹999", "Hostel undi"] if len(batches) == 1 else ["Fee ₹500"])
    out = await localize.localize(["Fee ₹500", "Hostel available", "Fee ₹500"], "te", ROMAN, translate)
    assert out == ["Fee ₹500", "Hostel undi", "Fee ₹500"]
    assert batches == [["Fee ₹500", "Hostel available"], ["Fee ₹500"]]


def test_history_keeps_latest_and_older_relevant_exchange_within_budget():
    chat_history = []
    for word in ("robotics", "housing", "placements", "alumni", "sports"):
        chat_history.extend([{"role": "user", "text": "What about " + word + "?"},
                             {"role": "model", "text": word * 28}])
    selected = conversation.selected_history(chat_history, "robotics", budget=480)
    assert selected[:2] == chat_history[:2] and selected[-2:] == chat_history[-2:]
    assert sum(len(item["text"]) for item in selected) <= 480
    assert len(chat_history) == 10


async def test_search_fanout_is_bounded(monkeypatch):
    seen = []
    async def search(query):
        seen.append(query)
        return []
    monkeypatch.setattr(tools, "_knowledge_search", search)
    await handbook_context._hybrid_handbook_context(
        "Is there a gym? What about placements? Are exams held? Library timings? Bus fees? Where is the ATM?")
    # Each part that gets an answer gets its own search (docs/128); until January 2027 parts 4 to 6 had none.
    assert len(seen) <= 1 + conversation.MAX_ASKS


async def test_cache_precedes_planning_and_search_and_preserves_sources(monkeypatch):
    from tests.test_phase3_knowledge_cache import _CacheableFakeModel
    client = _CacheableFakeModel()
    q = f"What makes the campus distinctive {uuid.uuid4().hex[:8]}?"
    key = memory.faq_cache_key(q)
    assert key and not memory.faq_cache_key(q, has_history=True)
    assert key != memory.faq_cache_key(q, conv_state={"active_conversation_language": "te"})
    source = {"title": "University handbook"}
    async def read(k):
        return dict(answer="The campus is in Warangal.", sources=[source])
    def no_call(*args, **kwargs):
        pytest.fail("A cached public answer should not invoke the planner or retrieval")
    monkeypatch.setattr(memory, "get_faq_cache", read)
    monkeypatch.setattr(agent, "_understander", no_call)
    monkeypatch.setattr(agent, "_hybrid_handbook_context", no_call)
    events = [e async for e in agent.run_agent(q, uuid.uuid4().hex, client=client, source="typed")]
    assert events[-1]["sources"] == [source] and not client.calls


async def test_provider_counts_measure_parallel_work_without_mixing_users():
    async def totals(count):
        usage = {}
        token = llm_loop.turn_usage.set(usage)
        try:
            async def call():
                await asyncio.sleep(0)
                response = SimpleNamespace(usage_metadata=SimpleNamespace(prompt_token_count=10))
                llm_loop._record_round_usage({}, "test", response, time.perf_counter())
            await asyncio.gather(*(call() for _ in range(count)))
            return usage
        finally:
            llm_loop.turn_usage.reset(token)
    first, second = await asyncio.gather(totals(1), totals(3))
    assert first["prompt_token_count"] == 10 and second["prompt_token_count"] == 30


def test_loan_only_draft_cannot_replace_state_assistance(monkeypatch):
    turns, fake = _chat(monkeypatch, ["Ask the bank for an educational loan."],
                        ["Is fee reimbursement provided for students from Andhra Pradesh?"])
    answer = turns[0][-1]["answer"]
    assert "Andhra Pradesh" in answer and "loan" not in answer
    assert len(fake.asked) == 1


def test_repeated_facts_ask_for_the_unresolved_detail(monkeypatch):
    q = "When does the library open?"
    turns, fake = _chat(monkeypatch, ["The weekend hours differ from weekday hours."], [q, q])
    assert len(fake.asked) == 1
    assert "asked again" in fake.prompts[0].lower()
    assert "weekend" in turns[1][-1]["answer"].lower()


async def test_translator_preserves_the_roman_reply_and_rejects_an_invented_price(monkeypatch):
    calls = []
    async def empty(*args):
        return None
    async def translate(prompt):
        calls.append(prompt)
        return json.dumps(["CSE fee ₹99,000 undi." if len(calls) == 1 else "CSE fee ₹90,000 undi."])
    monkeypatch.setattr(localize, "_cache_get", empty)
    monkeypatch.setattr(localize, "_cache_put", empty)
    text = await localize.translate_reply("CSE fee is ₹90,000.", "te", ROMAN, translate)
    assert text == "CSE fee ₹90,000 undi." and len(calls) == 2
    assert "kaaledu" in calls[0] and "nahi hui" not in calls[0]


def test_bm25_uses_same_scores_and_stable_ties_when_reloaded(tmp_path):
    from app.sru_agent import knowledge
    import math
    before = knowledge._loaded_from
    try:
        for name in ("a", "b"):
            (tmp_path / f"{name}.md").write_text("# Library\n" + "A reading hall open on weekdays. " * 10)
        assert knowledge.reload(tmp_path) == 2
        result = knowledge.search("weekdays")
        assert [row["source"] for row in result] == ["a.md", "b.md"]
        expected = math.log(1 + .5 / 2.5) * 10 * 2.2 / (10 + 1.2)
        assert result[0]["score"] == result[1]["score"] == round(expected, 2)
        (tmp_path / "a.md").unlink()
        knowledge.reload(tmp_path)
        assert [row["source"] for row in knowledge.search("weekdays")] == ["b.md"]
    finally:
        knowledge.reload(before)


@pytest.mark.parametrize("message, correct, wrong", [
    ("Aap kis course ke baare mein jaanna chahte hain aur aapka sawaal kya hai?", "hi", "te"),
    ("Mee abbayiki entha fee untundo telusukovalante ee vivaralu kavali.", "te", "mr"),
    ("Tumhala kontya course chi fee pahije aahe ani tumhi kuthe rahta?", "mr", "hi"),
])
def test_confident_language_mismatch_is_detected_even_in_roman_script(message, correct, wrong):
    from app.sru_agent.lingo.quality import language_matches
    assert language_matches(message, correct, ROMAN)
    assert language_matches(message, wrong, ROMAN) is False


@pytest.mark.parametrize("q", [
    "Hostel lo gym unda mariyu library eppudu open avutundi?",
    "Hostel mein gym hai aur library kab open hoti hai?",
    "Hostel madhe gym aahe ka aani library timings?",
])
def test_independent_public_facts_in_mixed_language(q):
    results = conversation.quick_parts(conversation.read(q, []), {}, {})
    assert len(results) == 2 and "gym" in results[0] and "weekdays" in results[1]
    assert not conversation.independent_fact("Is there a gym inside the girls' hostel?", {}, {})
