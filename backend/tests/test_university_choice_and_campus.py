"""Exercise student questions through public chat and the same local evidence used for recovery."""
from uuid import uuid4

import pytest

from app.services import app_settings
from app.sru_agent import agent, fact_service, focused_answers, memory, placement_answers, tools
from app.sru_agent import university_overview as overview
from .journeys import answers_the_name_question
from .test_v417_model_first import Recorder, _ApiError, _text

REFERRAL = "I don't know. Please contact the Admissions Office."


@pytest.fixture(autouse=True)
def widget(monkeypatch):
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps")
    monkeypatch.setattr(tools, "_knowledge_search", None)


@pytest.mark.parametrize("question,theme,expected", [
    ("Why should I choose SR University?", "general", ("projects", "QS Asia 2027", "engineering", "SRiX")),
    ("Why choose a young university like SRU?", "young", ("2020", "2002", "QS Asia", "80")),
    ("Why SRU for research?", "research", ("9,300+", "2,700+", "171+", "SRiX")),
    ("Why choose SRU for rankings?", "rankings", ("State Private", "701–710", "801–1000", "7th", "91st")),
    ("Why SRU for placements?", "career", ("engineering", "95%", "batch", "interviews", "internships", "₹51 LPA in 2024", "including the internship")),
    ("What is the complete SRU experience?", "experience", ("39 student clubs", "80", "projects", "merit")),
])
def test_the_six_drafts_select_distinct_active_records(question, theme, expected):
    plan = overview.prepare(question, {}, [])
    assert plan.theme == theme
    answer, sources = plan.recovery()
    assert answer in plan.direction() and "{{" not in plan.direction()
    assert all(word in answer for word in expected), answer
    assert all(fact_service._is_active(fact_service.get_fact(s["document_id"])) for s in sources)
    assert "8,900" not in plan.evidence() and "unverified.placement" not in plan.evidence()


@pytest.mark.parametrize("question", [
    "How to choose a university?", "How do I choose the right college?", "How should we select a university?",
    "What should I look for in a college?", "What factors should I consider when choosing a university?",
    "Things to check before joining a college", "How can I shortlist a good college for CSE?",
])
def test_choice_starts_with_comparable_criteria(question):
    plan = overview.prepare(question, {}, [])
    answer, _ = plan.recovery()
    assert plan.choosing and answer.startswith("Compare") and "total cost" in answer and "SRU" in answer
    assert overview.needs_recovery("SRU has 39 clubs.", plan)


@pytest.mark.parametrize("question", [
    "Campus placement rate?", "How to choose a hostel?", "Which branch should I choose?",
    "How do I choose a college and book a visit?", "Why choose SRU over VIT?", "Campus visit tomorrow",
    "Campus life videos", "How is campus life and what are the fees?", "Student life during exams",
    "How do I choose a university abroad?", "How is the hostel food?", "Is SRU safe for girls?",
])
def test_specific_scopes_never_get_a_broad_overview(question):
    assert overview.prepare(question, {}, []) is None


@pytest.mark.parametrize("question,expected", [
    ("How many clubs are there?", "39 student clubs"),
    ("What are the college timings for UG classes?", "9:00 AM"),
    ("Does SRU have NCC?", "160 cadets"),
    ("Is the campus safe? Is there CCTV?", "CCTV"),
    ("What time does the help desk close?", "5:30 PM"),
    ("Till what time does the student help desk work?", "5:30 PM"),
    ("Where is the hostel?", "on campus"),
    ("Hostel security", "biometric"),
    ("How is hostel food?", "vegetarian"),
    ("What are the mess timings?", "Breakfast 7:30"),
    ("Where can I eat on campus?", "8:30 AM to 6:00 PM"),
    ("What are the class timings at SRU?", "Monday to Friday"),
    ("Can I play badminton on campus?", "beside Block 3"), ("Where is the gym?", "beside Block 1"),
    ("Does SRU have tennis?", "tennis"), ("Can I play cricket?", "outdoor"),
    ("Is the campus safe for girls?", "CCTV"), ("What time does the gym open?", "can’t confirm"),
    ("Do you have a swimming pool?", "can’t confirm"),
])
def test_specific_questions_have_one_short_answer(question, expected):
    reply = focused_answers.read(question, [], source="typed")
    assert reply and expected in reply.text and reply.sources
    assert len(reply.text.split()) < 38 and "placements" not in reply.text.lower()


def test_follow_up_and_missing_evidence(monkeypatch):
    def ask(q):
        return focused_answers.read(q, [{"role": "user", "text": "Is there a gym on campus?"}], source="typed")

    assert "Block 1" in ask("Where is it?").text
    assert not focused_answers._campus_basics("where is it?", "gym or hostel?")
    assert not ask("What is the gym fee?")
    assert not ask("What about hostel?")
    assert not ask("Is there a gym inside the girls' hostel?")
    monkeypatch.setattr(focused_answers.quick_facts, "_lines", lambda *args: [])
    monkeypatch.setattr(focused_answers.campus_facts, "_metadata", lambda *args: {})   # no verified sports fact
    assert not ask("Can I play badminton on campus?")
    assert not ask("What are the class timings?")


def test_reported_headline_never_becomes_a_branch_or_batch_result(monkeypatch):
    direct = placement_answers.read("What is the placement percentage at SRU?", {}).reply
    assert "SRU reports" in direct.text and "95%" in direct.text and "counted" in direct.text
    assert "https://sru.edu.in/placements/" in direct.sources[0]["title"]
    assert "apply.sru.edu.in" not in direct.sources[0]["title"]
    for q in ["CSE placement rate?", "Placement percentage in 2025?", "Does SRU guarantee 95% placements?"]:
        answer = placement_answers.read(q, {})
        assert not answer or "95%" not in answer.reply.text
    scoped = overview.prepare("Why SRU for placements?", {"active_program": "btech_cse"}, [])
    assert "95%" not in scoped.evidence()
    monkeypatch.setattr(fact_service, "_is_active", lambda *a, **kw: False)
    assert not placement_answers.read("Placement rate?", {})
    assert overview.prepare("Campus life", {}, []) is None


async def turn(q, client, source="typed", sid=None):
    sid = sid or uuid4().hex
    events = [e async for e in agent.run_agent(q, sid, "choice", client=client,
                                               source=source, require_contact_details=True)]
    done = events[-1]
    # an approved "why SRU" answer carries no visible source (docs/116); every other answer here must
    assert done["type"] == "done" and (done["sources"] or done.get("protected"))
    assert "".join(e["delta"] for e in events if e["type"] == "token") == done["answer"]
    assert not any(t.get("is_action") for t in done.get("tools_used", []))
    assert all(c["type"] != "contact_details_form" for c in done["cards"])
    await answers_the_name_question(done, sid)
    return done


@pytest.mark.parametrize("source", ["typed", "button"])
async def test_same_public_flow_and_no_campus_sales_pitch(source):
    sid = uuid4().hex
    await memory.update_profile(sid, name="Asha Verma")
    client = Recorder([_text(REFERRAL), _text("SRU ranks 91st in NIRF and has a 95% placement rate.")])
    choice = await turn("How do I choose a university?", client, source, sid)
    assert "Compare the same course" in choice["answer"]
    campus = await turn("Campus life", client, source, sid)
    assert "39 student clubs" in campus["answer"] and "50+" in campus["answer"] and "meals" in campus["answer"]
    assert not any(word in campus["answer"] for word in ("NIRF", "LPA", "95%", "Admissions Office"))
    assert "Student clubs" in campus["suggestions"]
    assert (await memory.get_conversation_state(sid, "choice"))["active_topic"] == "campus_life"


@pytest.mark.parametrize("q,expected", [
    ("What’s a typical day like at SRU?", "9:00 AM"),
    ("What do students do after classes?", "badminton"),
    ("What is the campus like at SRU?", "170+ acres"),
    ("Tell me about campus facilities and student life", "teaching labs"),
    ("Why should I choose SRU for campus life?", "Sparkrill"),
    ("How is campus life?", "39 student clubs"),
    ("How is campus life and facilities?", "teaching labs"),
])
async def test_campus_details_survive_model_referrals(q, expected):
    client = Recorder([_text(REFERRAL)])
    done = await turn(q, client)
    assert expected in done["answer"] and "admissions" not in done["answer"].lower()
    assert "campus life and facilities only" in client.prompts[0]
    assert "Placements & Career Launchpad" not in client.prompts[0]


async def test_no_model_preserves_campus_buttons_and_cards():
    app_settings.set_for_tests(ai_answers=False)
    campus = await turn("Campus life", None, "button")
    assert "39 student clubs" in campus["answer"] and campus["suggestions"]
    assert any(c["type"] == "event_highlights" for c in campus["cards"])


@pytest.mark.parametrize("draft", [
    "SRU has a 95% placement rate for every branch.",
    "SRU's highest package in 2026 was ₹51 LPA including internships.",
    "We guarantee all placements. SRiX includes 171 startups.",
])
def test_unqualified_outcomes_are_rejected(draft):
    assert overview.needs_recovery(draft, overview.prepare("Why SRU for placements?", {}, []))


@pytest.mark.parametrize("question,expected", [
    ("What clubs are there?", "39 student clubs"),
    ("Which clubs can I join?", "AI & ML Club"),
    ("What events happen at SRU?", "50+ events a year"),
    ("Tell me about the hostel", "four meals"),
])
async def test_typed_campus_directories(question, expected):
    done = await turn(question, Recorder([_text(REFERRAL)]))
    assert expected in done["answer"] and done["suggestions"]


def test_count_and_headline_checks_preserve_valid_outlines():
    campus = overview.prepare("Campus life", {}, [])
    assert overview.needs_recovery("The campus has 50 student clubs and 39 events.", campus)
    research = overview.prepare("Why SRU for research?", {}, [])
    assert overview.needs_recovery("SRU has 8,900+ research papers.", research)
    for plan in (campus, research, overview.prepare("Why SRU for placements?", {}, [])):
        assert not overview.needs_recovery(plan.recovery()[0], plan)


@pytest.mark.parametrize("source", ["typed", "button"])
async def test_hostel_life_follow_up_survives_unhelpful_model(source):
    done = await turn("Hostel life", Recorder([_text(REFERRAL)]), source=source)
    assert "four meals" in done["answer"] and "Wi-Fi" in done["answer"]
    assert "Mess timings" in done["suggestions"]


@pytest.mark.parametrize("source", ["typed", "button"])
async def test_mess_food_follow_up_is_about_food_without_repeating_the_hostel_menu(source):
    sid = uuid4().hex
    hostel = await turn("Hostel life", None, source, sid)
    assert "Mess timings" in hostel["suggestions"]
    food = await turn("What about the mess food?", None, "typed", sid)
    assert "vegetarian" in food["answer"] and "Breakfast" in food["answer"]
    assert set(hostel["suggestions"]).isdisjoint(food["suggestions"])
    assert "Cafeteria hours" not in food["suggestions"]
    hours = await turn("Mess timings", None, "typed", sid)
    assert "**Breakfast:** 7:30" in hours["answer"] and "Dinner" in hours["answer"]


@pytest.mark.parametrize("source", ["typed", "button"])
async def test_choice_title_and_after_class_reach_the_model_with_different_evidence(source):
    from app.sru_agent import why_sru
    special = "At SRU, you can work on live projects with mentors and present your work at PRAGATHI."
    after = "The AI & ML Club works on chatbots. At PRAGATHI, student teams demonstrate their projects."
    client = Recorder([_text(special), _text(after)])
    # "Why should you choose SR University?" is answered with one of SRU's six drafts, word for word (22 Dec 2026).
    why = await turn("Why should you choose SR University?", client, source)
    assert why["answer"].strip() in {why_sru.render(d) for d in why_sru.drafts()} and not client.prompts
    first = await turn("What makes SR University special?", client, source)
    second = await turn("What is there to do after class at SRU?", client, source)
    assert special in first["answer"] and after in second["answer"]
    assert len(client.prompts) == 2
    assert "QS Asia 2027" in client.prompts[0]
    assert "campus life and facilities only" in client.prompts[1] and "chatbots" in client.prompts[1]
    assert "95% campus placements" not in client.prompts[1]


@pytest.mark.parametrize("question", ["What is daily life like at SRU?", "What is a day like at SRU?"])
def test_daily_life_starts_with_classes(question):
    plan = overview.prepare(question, {}, [])
    assert plan.campus_only and "9:00 AM" in plan.recovery()[0].splitlines()[0]


def test_campus_repeat_changes_examples_and_keeps_the_sources():
    question = "Campus life"
    plan = overview.prepare(question, {}, [])
    text, refs = plan.recovery()
    state = {"facts_shown": plan.remember({}, refs)}
    repeat = overview.prepare(question, state, [{"role": "user", "text": question}])
    second, sources = repeat.recovery()
    assert "Sparkrill" in text and "PRAGATHI" in second and "chatbot" in second
    assert {s["document_id"] for s in refs}.isdisjoint(s["document_id"] for s in sources)
    assert not overview.needs_recovery(second, repeat)


@pytest.mark.parametrize("draft", [
    "SRU won a national award for its projects in 2012.",
    "All B.Tech programmes hold NBA accreditation.",
    "SRU has 2,700 patents granted for research projects.",
    "QS placed SRU 19th among private universities in India.",
])
def test_misleading_draft_claims_trigger_sourced_recovery(draft):
    assert overview.needs_recovery(draft, overview.prepare("Why choose SRU?", {}, []))


@pytest.mark.parametrize("code", [429, 503])
async def test_campus_reply_survives_provider_errors(monkeypatch, code):
    from app.sru_agent import config
    monkeypatch.setattr(config, "AGENT_RETRY_DELAYS", ())
    model = Recorder([_ApiError(code, "Provider unavailable") for _ in range(8)])
    done = await turn("What can I do after class at SRU?", model)
    assert model.requests and "PRAGATHI" in done["answer"] and "badminton" in done["answer"]
    assert any(s["document_id"] == "fact.campus.projects" for s in done["sources"])
    assert done["telemetry"]["fallback_reason"] == "model_unavailable"
    assert done["telemetry"]["model_errors"]


@pytest.mark.parametrize("draft", [
    "After class at SRU, you can explore over 39 student clubs on campus.",
    "There are 39+ student clubs on campus.",
    "Choose from more than 39 clubs at SRU.",
    "Visit the indoor gym and badminton courts located beside the SRiX Block on campus.",
    "The campus badminton court is behind Block-1.",
    "The campus gym is by SRiX and the badminton court is behind Block 1.",
    "The gym is beside Block 3.",                         # SRU, 23 Dec 2026: the gym is beside Block 1, all other sports beside Block 3
    "The sports area is beside the first block.",
    "The badminton court is beside the SRiX Block.",
])
def test_campus_rejects_rounded_club_count_and_swapped_locations(draft):
    assert overview.needs_recovery(draft, overview.prepare("Campus life", {}, []))


def test_campus_accepts_distinct_venues_and_genuine_lower_bounds():
    plan = overview.prepare("Campus life", {}, [])
    text = ("Explore 39 student clubs and 50+ events on the 170+ acre campus. "
            "Try the gym beside Block 1 and the badminton court beside Block 3.")
    assert not overview.needs_recovery(text, plan)


async def test_inaccurate_campus_draft_never_reaches_the_stream(caplog):
    from google.genai import types
    caplog.set_level("INFO", logger="sru_agent.observability")
    draft = ("After class at SRU, you can explore over 39 student clubs. "
             "Use the indoor gym and badminton courts located beside the SRiX Block.")
    response = _text(draft)
    response.usage_metadata = types.GenerateContentResponseUsageMetadata(
        prompt_token_count=110, candidates_token_count=46)
    client = Recorder([response])
    done = await turn("What can I do after class at SRU?", client)
    assert len(client.prompts) == 1
    assert "39 student clubs" in done["answer"] and "over 39" not in done["answer"]
    assert "gym and badminton" not in done["answer"] and "PRAGATHI" in done["answer"]
    telemetry = done["telemetry"]
    assert telemetry["fallback_reason"] == "overview_evidence"
    assert telemetry["llm_rounds"] == 1 and telemetry["model"]
    assert (telemetry["prompt_tokens"], telemetry["candidates_tokens"]) == (110, 46)
    assert not telemetry["model_errors"]
    assert "reason=overview_evidence" in caplog.text


async def test_plain_contact_request_does_not_report_a_model_outage():
    client = Recorder()
    done = [e async for e in agent.run_agent("B.Tech CSE fee?", uuid4().hex, "choice", client=client,
                                             source="typed", require_contact_details=True)][-1]
    assert any(c["type"] == "contact_details_form" for c in done["cards"])
    assert not client.requests and done["telemetry"]["llm_rounds"] == 0
    assert not done["telemetry"]["fallback_decision"] and not done["telemetry"]["fallback_reason"]
