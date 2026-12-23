"""The public welcome tile and typed questions use the same conversation-aware evidence."""
import uuid

import pytest

from app.services import app_settings
from app.sru_agent import agent, fact_service, memory, placements, tools
from app.sru_agent import university_overview as overview
from .test_v417_model_first import Recorder, _text


TILE = next(t["prompt"] for t in app_settings.DEFAULT_WELCOME_TILES if t["id"] == "why_sru")
# The Why-SRU tile itself gets one of SRU's six drafts (why_sru.py, 22 Dec 2026); the overview is still
# generated from verified facts for the other ways of asking, e.g. "Should I choose SRU?".
ASK = "Should I choose SRU?"
OLD = ("Two things worth comparing are **hands-on projects** and **career training**. "
       "SRU offers project work and placement preparation. Which matters most for your decision?")
REFERRAL = "I don't know. Please contact the Admissions Office."


@pytest.fixture(autouse=True)
def widget(monkeypatch):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")
    monkeypatch.setattr(tools, "_knowledge_search", None)


@pytest.mark.parametrize("question", [
    TILE, "Why should I consider SRU?", "Why should I join SRU?", "What makes SRU different?", "How does SRU stand out?",
    "Why SRU?", "Why SR University?", "Why choose SRU for MBA?", "Why SRU for research?",
    "What are the advantages of studying at SRU?", "Give me three reasons to join SRU",
    "What sets SRU apart?", "What's unique about SRU?", "Is SRU worth joining?",
    "Is SRU good for my child's future?", "Will you recommend me to join SRU?",
    "Convince me to choose SRU.", "Tell me about SRU in two lines.",
    "Explain SRU’s achievements in detail.", "As a parent, why should I choose SRU?",
    "Why should my daughter study at SRU?", "Should I choose SRU for CSE?",
    "What can you tell me about SRU?", "Give me an overview of SRU.", "Why SRU for startups?",
])
def test_supported_overviews_keep_provenance(question):
    plan = overview.prepare(question, {}, [])
    assert plan and plan.facts
    assert all(f.fact_id in plan.evidence() for f in plan.facts)
    text, sources = plan.recovery()
    assert text and all(s["document_id"] and s["title"] for s in sources)
    assert not any(w in text.lower() for w in ("apply now", "mobile number", "hostel fees", "top-tier"))


@pytest.mark.parametrize("question", [
    "Can I join SRU?", "I want to join SRU", "How do I apply?", "Why SRU? Call me",
    "Why choose SRU over another college?", "Why SRU and what are the fees?",
    "Is SRU better than IIT?", "Tell me about SRU placements", "Is SRU expensive?",
    "Why choose SRU for MBBS?", "Is SRU safe?", "What is SRU's NAAC grade?",
    "Is SRU good for MBA and what are my chances?", "What else?", "Why SRU scholarship?",
])
def test_specific_queries_keep_their_own_flow(question):
    assert overview.prepare(question, {}, []) is None


def test_only_the_intended_welcome_tile_is_an_overview():
    assert [t["id"] for t in app_settings.DEFAULT_WELCOME_TILES if overview.matches(t["prompt"])] == ["why_sru"]


@pytest.mark.parametrize(("question", "count", "bullets"), [
    ("Why SRU?", 2, False), ("Tell me about SRU in one sentence", 1, False),
    ("Give me 4 reasons to choose SRU", 4, True), ("Explain SRU’s achievements in detail.", 5, True),
])
def test_requested_length_and_structure(question, count, bullets):
    plan = overview.prepare(question, {}, [])
    text, sources = plan.recovery()
    assert len(text.splitlines()) == len(sources) == count
    assert all(line.startswith("- ") == bullets for line in text.splitlines())


def test_parent_programme_priorities_and_scope():
    plan = overview.prepare(TILE, {"active_program": "mba"}, [], parent=True)
    assert "MBA" in plan.direction() and "parent" in plan.direction()
    assert "Finance" in plan.evidence() and "LPA" not in plan.evidence() and "tuition" not in plan.evidence()
    assert "NBA Tier-I" not in plan.recovery()[0]
    cse = overview.prepare("Why choose SRU for CSE?", {"active_program": "mba"}, [])
    assert "CSE" in cse.programme and "₹8" not in cse.evidence() and "Finance" not in cse.evidence()
    assert overview.needs_recovery("SRU reports an average engineering package of ₹8–8.5 LPA.", cse)
    assert overview.prepare(TILE, {}, [{"role": "user", "text": "Can I build a startup?"}]).facts[0].metadata["aspect"] == "innovation"


def test_study_abroad_keeps_the_academic_evidence_only():
    plan = overview.prepare("Why SRU for study abroad?", {}, [])
    assert "2+2" in plan.evidence() and "3+1" in plan.evidence()
    assert "tuition" not in plan.evidence().lower() and "3,40,000" not in plan.evidence()
    assert "Tuition" in fact_service.get_fact("fact.international.iep").statement


def test_no_invention_when_records_expire(monkeypatch):
    monkeypatch.setattr(fact_service, "_is_active", lambda *a, **kw: False)
    assert overview.prepare(TILE, {}, []) is None


@pytest.mark.parametrize("draft", [
    "The average package is ₹6–6.5 LPA across engineering disciplines.",
    "SRU offers a CSE average of ₹8–8.5 LPA.", "The highest package is ₹51 LPA.",
    "SRU has clubs. Apply now and share your mobile number.",
    "The tuition fee for these live projects is ₹3,40,000.",
    "SRU boasts a top-tier campus with 100% placements.", OLD, REFERRAL, "What is your priority?",
])
def test_bad_drafts_are_replaced_by_verified_evidence(draft):
    plan = overview.prepare(TILE, {}, [])
    assert overview.needs_recovery(draft, plan)
    assert "₹8–8.5 LPA" in plan.recovery()[0] and "engineering" in plan.recovery()[0]
    assert fact_service.engineering_average() in placements.average_statement()


async def turn(question, model, *, sid=None, source="typed"):
    sid = sid or uuid.uuid4().hex
    events = [e async for e in agent.run_agent(question, sid, "overview", client=model, source=source,
                                                require_contact_details=True)]
    done = events[-1]
    assert done["type"] == "done"
    assert "".join(e["delta"] for e in events if e["type"] == "token") == done["answer"]
    assert (await memory.get_history(sid, "overview"))[-1]["text"] == done["answer"]
    assert not any(t.get("is_action") for t in done.get("tools_used", []))
    return done


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["button", "typed"])
async def test_tile_and_free_text_use_fresh_grounded_generation(monkeypatch, source):
    def forbidden(*args, **kwargs):
        pytest.fail("A shared answer must not replace a personalised reply")

    monkeypatch.setattr(memory, "get_faq_cache", forbidden)
    monkeypatch.setattr(agent, "_lookup_exemplar_block", forbidden)
    answer = "To test a product idea at SRU, you can use the maker spaces at SRiX for prototyping."
    client = Recorder([_text(answer)])
    client.enable_faq_cache = True
    done = await turn(ASK, client, source=source)
    assert len(client.prompts) == 1 and answer in done["answer"]
    prompt = client.prompts[0]
    assert "WHY SRU / UNIVERSITY OVERVIEW" in prompt and "₹8–8.5 LPA" in prompt
    assert "Placements & Career Launchpad" not in prompt
    assert 2 <= len(done["suggestions"]) <= 4 and "Hostel fees" not in done["suggestions"]
    assert "SRiX facilities" in done["suggestions"]
    assert any("srix_incubator" in s["document_id"] for s in done["sources"])


@pytest.mark.asyncio
async def test_repeats_replace_the_old_reply_and_advance_through_different_evidence():
    sid = uuid.uuid4().hex
    await memory.update_profile(sid, name="Asha Verma")
    client = Recorder([_text(OLD), _text(REFERRAL), _text("What matters most to you?")])
    done = [await turn(q, client, sid=sid) for q in [ASK, ASK, "What else?"]]
    assert len({d["answer"] for d in done}) == 3
    assert all(d["sources"] and "Hostel fees" not in d["suggestions"] for d in done)
    assert all("comparing" not in d["answer"] and "Admissions Office" not in d["answer"] for d in done)
    assert "₹8–8.5 LPA" in done[0]["answer"]
    assert set(s["document_id"] for s in done[0]["sources"]).isdisjoint(s["document_id"] for s in done[1]["sources"])
    state = await memory.get_conversation_state(sid, "overview")
    assert len(state["facts_shown"]) >= 6


@pytest.mark.asyncio
@pytest.mark.parametrize(("question", "expected"), [
    ("Why SRU for engineering?", "engineering"), ("Why SRU for research?", "research"),
    ("Why should I choose SRU for CSE?", "CSE"), ("Why SRU for MBA?", "MBA"),
    ("Is SRU good for my son's future?", "interviews"),
    ("Why SRU for placements?", "₹8–8.5 LPA"), ("Why SRU for startups?", "SRiX"),
])
async def test_referral_and_stale_salary_never_reach_the_widget(question, expected):
    client = Recorder([_text("The average engineering package is ₹6–6.5 LPA.")])
    done = await turn(question, client)
    assert expected in done["answer"] and "₹6" not in done["answer"]
    assert "admission.sru.edu.in" not in done["answer"] and "Hostel fees" not in done["suggestions"]
    assert not any(c["type"] in {"contact_details_form", "counsellor_update", "contact_links"} for c in done["cards"])


@pytest.mark.asyncio
@pytest.mark.parametrize(("action", "expected"), [
    ("Rankings & achievements", "QS"), ("Research & innovation", "SRiX"), ("Accreditation", "NBA"),
])
async def test_topic_buttons_work_during_a_referral(action, expected):
    done = await turn(action, Recorder([_text(REFERRAL)]), source="button")
    assert expected in done["answer"] and done["sources"]
    assert "LPA" not in done["answer"] and "Admissions Office" not in done["answer"]


@pytest.mark.asyncio
async def test_incorrect_cited_number_reverts_to_traceable_facts():
    model = Recorder([_text("SRiX hosts 999 startups. [fact.infrastructure.srix_incubator]")])
    done = await turn(ASK, model)
    assert "999" not in done["answer"] and "[fact." not in done["answer"]
    assert "SRiX" in done["answer"] and done["sources"]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["button", "typed"])
async def test_disabled_generation_uses_the_same_evidence(source):
    app_settings.set_for_tests(ai_answers=False)
    done = await turn(ASK, None, source=source)
    assert "₹8–8.5 LPA" in done["answer"] and done["sources"] and "Hostel fees" not in done["suggestions"]


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["button", "typed"])
async def test_why_sru_tile_gives_one_owner_draft_without_the_model(source):
    from app.sru_agent import why_sru
    client = Recorder([_text("never used")])
    sid = uuid.uuid4().hex
    first = await turn(TILE, client, sid=sid, source=source)
    second = await turn("Why should I join SRU?", client, sid=sid)
    drafts = {why_sru.render(d) for d in why_sru.drafts()}
    assert first["answer"].strip() in drafts and second["answer"].strip() in drafts
    assert first["answer"] != second["answer"] and not client.prompts
    assert first["protected"] == why_sru.KIND and first["_provenance"]["title"] == why_sru.SOURCE["title"]
