"""Regression tests for the Dec 2026 SRU Buddy end-to-end takeover audit."""
from __future__ import annotations
from starlette.requests import Request as _Req

import pytest

from app.security import BodySizeLimitMiddleware
from app.services import app_settings
from app.sru_agent import details_forms, placement_answers


def test_sparkrill_event_highlight_spelling_and_clean_thumbnail():
    sparkrill = next(e for e in app_settings.DEFAULT_EVENT_HIGHLIGHTS if e["id"] == "sparkrill")
    assert "Sparkrill '27" in sparkrill["when"]
    assert "Sparkill" not in sparkrill["when"]
    assert "Upcoming_Events_7.webp" not in sparkrill["image_url"]
    assert sparkrill["image_url"].startswith("https://i.ytimg.com/vi/kFkaSToBX-A/")


@pytest.mark.parametrize("student_msg", [
    "SR University lo sports and clubs facilities unnaya?",
    "How do I apply for B.Tech CSE?",
    "Can I register for coding clubs on campus?",
    "Where can I read the placement brochure?",
    "No callback please, just tell me about hostels.",
    "I don't want a call, just share eligibility criteria.",
    "Don't contact me, what is the campus address?",
])
def test_non_contact_or_negated_queries_do_not_attach_contact_form(student_msg):
    llm_reply = (
        "Here are the details you asked for. "
        "Please enter your mobile number in the form below for more updates."
    )
    cards = details_forms.forms_for_reply(
        llm_reply,
        [],
        profile={},
        user_message=student_msg,
    )
    assert not any(c.get("type") == details_forms.CONTACT_CARD for c in cards)


@pytest.mark.parametrize("student_msg", [
    "What are the tuition fees for B.Tech CSE?",
    "Please call me back about admissions",
    "Can I book a campus visit this week?",
    "Take my mobile number",
])
def test_explicit_fee_or_contact_queries_still_attach_contact_form(student_msg):
    llm_reply = "Please enter your mobile number in the form below."
    cards = details_forms.forms_for_reply(
        llm_reply,
        [],
        profile={},
        user_message=student_msg,
    )
    assert any(c.get("type") == details_forms.CONTACT_CARD for c in cards)


def test_cse_placement_stats_and_recruiters_returns_full_highlights():
    answer = placement_answers.read(
        "What are the placement stats and top recruiters for B.Tech CSE?",
        {},
    )
    assert answer is not None
    assert answer.program == "btech_cse"
    assert "Microsoft" in answer.reply.text
    assert "1,456 students" in answer.reply.text
    assert "1,506 internships" in answer.reply.text


def test_ece_and_mechanical_placement_stats_preserve_branch_scope():
    ece = placement_answers.read("What are the placement stats for B.Tech ECE?", {})
    assert ece is not None and ece.program == "btech_ece"
    assert "ECE" in ece.reply.text
    mech = placement_answers.read("Mechanical placement highlights", {})
    assert mech is not None and mech.program == "btech_mech"
    assert "Mechanical" in mech.reply.text


def test_contextual_followup_branch_preserves_placement_topic():
    answer = placement_answers.read(
        "ECE branch",
        {"active_topic": "placements", "placement_program": "btech_cse"},
    )
    assert answer is not None
    assert answer.program == "btech_ece"


@pytest.mark.asyncio
async def test_chunked_oversize_body_returns_clean_413():
    async def dummy_app(scope, receive, send):
        while True:
            msg = await receive()
            if not msg.get("more_body", False):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = BodySizeLimitMiddleware(dummy_app, default_limit=10, upload_limit=100)
    chunks = [
        {"type": "http.request", "body": b"123456", "more_body": True},
        {"type": "http.request", "body": b"789012", "more_body": False},
    ]
    idx = 0

    async def receive():
        nonlocal idx
        msg = chunks[idx]
        idx += 1
        return msg

    sent = []

    async def send(msg):
        sent.append(msg)

    await mw({"type": "http", "path": "/api/v1/chat", "headers": []}, receive, send)
    assert sent[0]["status"] == 413


# ---- Campus Placement Eligibility with Backlogs / Arrears Regressions ----
from app.sru_agent import focused_answers, intents, quick_facts


@pytest.mark.parametrize("query", [
    "I am BTech 2nd year I have backlogs. Am I eligible for campus placements?",
    "I am in B.Tech second year with backlogs. Can I attend placements?",
    "Can I get placed with active backlogs?",
    "I have two arrears. Can I sit for campus interviews?",
    "btech 2nd yr backlogs unnay placments ki eligble aa?",
])
def test_placement_backlog_queries_never_hit_10_2_admission_backlogs(query):
    assert quick_facts.answer(query) is None
    reply = focused_answers.read(query, [], source="typed")
    assert reply is not None
    assert "10+2" not in reply.text
    assert "Intermediate" not in reply.text
    assert "no active backlogs" in reply.text.lower()
    assert "How do I apply?" not in reply.chips
    assert "Placement eligibility criteria" in reply.chips


def test_cleared_backlogs_placement_eligibility_grounded():
    query = "I cleared all my backlogs. Am I eligible for placements?"
    assert quick_facts.answer(query) is None
    reply = focused_answers.read(query, [], source="typed")
    assert reply is not None
    assert "no active backlogs" in reply.text.lower()
    assert "6.0 CGPA" in reply.text
    assert "10+2" not in reply.text


def test_internship_with_backlogs_does_not_hit_admission_backlogs():
    query = "Can I attend internships with backlogs?"
    assert quick_facts.answer(query) is None
    reply = focused_answers.read(query, [], source="typed")
    assert reply is not None
    assert "internship" in reply.text.lower()
    assert "10+2" not in reply.text


def test_minimum_cgpa_for_campus_placements():
    query = "What is the minimum CGPA required for campus placements?"
    reply = focused_answers.read(query, [], source="typed")
    assert reply is not None
    assert "6.0 CGPA" in reply.text
    assert "7.5" in reply.text


def test_company_specific_microsoft_backlogs_never_invents_policy():
    query = "Does Microsoft allow students with backlogs?"
    assert quick_facts.answer(query) is None
    reply = focused_answers.read(query, [], source="typed")
    assert reply is not None
    assert "Microsoft" in reply.text
    assert "no active backlogs" in reply.text.lower()
    assert "10+2" not in reply.text


def test_intermediate_failed_subjects_still_routes_to_admission_backlogs():
    query = "I failed Intermediate subjects. Can I join SR University?"
    qa = quick_facts.answer(query)
    assert qa is not None
    assert "10+2 / Intermediate" in qa.text


def test_scholarship_with_backlogs_does_not_hit_10_2_admission_backlogs():
    query = "Am I eligible for a scholarship with backlogs?"
    assert quick_facts.answer(query) is None


def test_contextual_eligibility_followup_inside_placements_does_not_snap_to_admission():
    intent = intents.classify_agent_intent("eligibility criteria", state={"active_topic": "placements"})
    assert intent != "ELIGIBILITY_QUERY"


@pytest.mark.parametrize("chip", [
    "Placement eligibility criteria",
    "Minimum CGPA requirements",
    "Placements with cleared backlogs",
])
def test_placement_eligibility_followup_chips_resolve_grounded(chip):
    reply = focused_answers.read(chip, [], source="button")
    assert reply is not None
    assert "6.0 CGPA" in reply.text
    assert "no active backlogs" in reply.text.lower()


def test_why_choose_sru_includes_research_quality_ranking():
    from app.sru_agent import agent
    assert "**THE Research Quality:** 6th in India" in agent._WHY_CHOOSE_SRU_TEXT
    assert "Engineering category: 91st in India" in agent._WHY_CHOOSE_SRU_TEXT


@pytest.mark.parametrize("msg", [
    "please don't call me, just share the brochure",
    "no callback needed, how do I register online?",
    "call cheyyaku, only fees cheppu",
    "can I apply online for B.Tech?",
])
def test_multilingual_and_indirect_contact_negations_do_not_trigger_form(msg):
    from app.sru_agent import details_forms
    forms = details_forms.forms_for_reply("You can apply online at admissions.sru.edu.in.", [], user_message=msg)
    assert forms == []


def test_placement_retrieval_distinguishes_engineering_average_and_departments():
    from app.sru_agent import placement_answers
    for branch_q in [
        "CSE placement statistics",
        "ECE placement highlights",
        "Mechanical engineering placement record",
        "MBA placements",
    ]:
        ans = placement_answers.read(branch_q, {})
        assert ans is not None and ans.reply.text.strip(), f"Empty placement answer for {branch_q}"


# ---- Phase 3 (Section 2.2): Placement Backlog Classification Edge Cases ----
@pytest.mark.parametrize("query,expected_status", [
    ("I need to clear my backlogs.", "active_or_future"),
    ("I haven't cleared my backlogs.", "active_or_future"),
    ("I have not cleared my arrears.", "active_or_future"),
    ("Can I attend placements before I clear my backlogs?", "active_or_future"),
    ("I will clear my backlogs next semester.", "active_or_future"),
    ("I cleared two backlogs but still have one active backlog.", "partial"),
    ("I passed all subjects except one.", "partial"),
    ("I have no active backlogs.", "cleared"),
    ("I cleared all my backlogs.", "cleared"),
    ("Can I get placed if I clear my backlogs?", "hypothetical"),
])
def test_backlog_status_classification_all_ten_cases(query, expected_status):
    assert focused_answers.classify_backlog_status(query) == expected_status


def test_partial_and_negated_backlogs_never_claim_already_cleared():
    for q in [
        "I cleared two backlogs but still have one active backlog. Am I eligible for placements?",
        "I haven't cleared my backlogs. Can I sit for placements?",
        "Can I attend placements before I clear my backlogs?",
    ]:
        reply = focused_answers.read(q, [], source="typed")
        assert reply is not None
        assert "you meet SR University’s backlog requirement" not in reply.text
        assert "no active backlogs" in reply.text.lower()


def test_hypothetical_backlog_clear_gives_conditional_answer():
    reply = focused_answers.read("Can I get placed if I clear my backlogs?", [], source="typed")
    assert reply is not None
    assert "once you clear all active backlogs" in reply.text.lower()


def test_bare_recruiter_name_without_backlog_does_not_hijack_research_query():
    reply = focused_answers.read("Does Microsoft sponsor research labs at SRU?", [], source="typed")
    assert reply is None


# ---- Phase 3 (Section 2.3): Contact Intent & Consent Edge Cases ----
@pytest.mark.parametrize("msg", [
    "What is a callback?",
    "Is a callback mandatory?",
    "I don't want a callback.",
    "Can you explain the callback process?",
    "Don't call me.",
    "I don't need a counsellor.",
    "Can I apply without providing my number?",
])
def test_callback_info_and_refusals_never_trigger_contact_form(msg):
    from app.sru_agent import details_forms
    forms = details_forms.forms_for_reply("Please share your mobile number.", [], user_message=msg)
    assert forms == []


def test_explicit_refusal_strips_preexisting_contact_and_counsellor_cards():
    from app.sru_agent import details_forms
    existing = [{"type": "contact_details_form", "missing": ["phone"]}, {"type": "counsellor_update", "missing": ["phone"]}]
    forms = details_forms.forms_for_reply("Please share your mobile number.", existing, user_message="I don't want a callback.")
    assert forms == []


@pytest.mark.parametrize("msg", [
    "Call me back.",
    "Please arrange a callback.",
    "I changed my mind, please call me.",
])
def test_explicit_callback_requests_allow_contact_form(msg):
    from app.sru_agent import details_forms
    forms = details_forms.forms_for_reply("Please share your mobile number.", [], user_message=msg)
    assert any(c.get("type") == "contact_details_form" for c in forms)


# ---- Phase 3 (Section 2.1): Real ASGI Stack BodySizeLimitMiddleware Integration Tests ----
@pytest.mark.asyncio
async def test_body_size_limit_middleware_exact_limit_plus_one_and_upload_path():
    from fastapi import FastAPI
    from app.security import BodySizeLimitMiddleware

    inner = FastAPI()

    @inner.post("/api/v1/chat")
    async def chat_ep(req: _Req):
        data = await req.json()
        return {"ok": True, "len": len(data.get("v", ""))}

    @inner.post("/api/v1/admin/upload")
    async def upload_ep(req: _Req):
        raw = await req.body()
        return {"ok": True, "size": len(raw)}

    wrapped = BodySizeLimitMiddleware(inner, default_limit=64, upload_limit=256, upload_paths=("/api/v1/admin/upload",))

    async def send_chunked(path: str, chunks: list[bytes]):
        idx = 0
        sent = []

        async def receive():
            nonlocal idx
            if idx < len(chunks):
                b = chunks[idx]
                idx += 1
                return {"type": "http.request", "body": b, "more_body": idx < len(chunks)}
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(msg):
            sent.append(msg)

        scope = {"type": "http", "method": "POST", "path": path, "headers": [(b"content-type", b"application/json")], "query_string": b""}
        await wrapped(scope, receive, send)
        start = next(m for m in sent if m["type"] == "http.response.start")
        return start["status"]

    exact_payload = b'{"v":"' + b"a" * 56 + b'"}'  # 64 bytes exact
    assert len(exact_payload) == 64
    assert await send_chunked("/api/v1/chat", [exact_payload[:32], exact_payload[32:]]) == 200

    over_by_one = b'{"v":"' + b"a" * 57 + b'"}'  # 65 bytes = limit + 1
    assert len(over_by_one) == 65
    assert await send_chunked("/api/v1/chat", [over_by_one[:32], over_by_one[32:]]) == 413

    # Upload path allows 200 bytes (> 64 default, <= 256 upload)
    assert await send_chunked("/api/v1/admin/upload", [b"x" * 100, b"y" * 100]) == 200
    assert await send_chunked("/api/v1/admin/upload", [b"x" * 150, b"y" * 150]) == 413
