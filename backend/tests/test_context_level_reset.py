"""Regression tests for cross-level/topic context resets and confirmed codebase fixes."""
from __future__ import annotations

import pathlib
import uuid

import pytest
from google.genai import types

from app.services import app_settings
from app.sru_agent import (
    agent,
    dialogue,
    fee_intake,
    fee_journey,
    fees,
    followups,
    handbook_context,
    intents,
    memory,
    quick_facts,
    tools,
)


def _text_resp(text: str) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=[types.Part.from_text(text=text)])
            )
        ]
    )


class _PromptRecorder:
    """Mock Gemini client recording full system prompt & tool declarations per turn."""

    def __init__(self, reply: str = "Here are the Postgraduate (PG) programmes at SR University."):
        self.reply = reply
        self.calls: list[dict] = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        declared = [
            decl.name
            for t in (getattr(config, "tools", None) or [])
            for decl in (getattr(t, "function_declarations", None) or [])
            if getattr(decl, "name", None)
        ]
        self.calls.append({
            "prompt": config.system_instruction or "",
            "tools": declared,
            "contents": list(contents),
        })
        return _text_resp(self.reply)


@pytest.fixture
def evaluate_first_mode():
    app_settings.set_for_tests(fee_questions="evaluate_first")
    yield
    app_settings.set_for_tests(fee_questions="fee_card")


@pytest.mark.asyncio
async def test_btech_inter_marks_then_pg_and_continue_to_pg_resets_ug_context(evaluate_first_mode):
    sid = f"ctx-{uuid.uuid4().hex[:8]}"
    conv = f"conv-{uuid.uuid4().hex[:8]}"
    client = _PromptRecorder()

    async def turn(text: str, source: str = "typed"):
        events = [ev async for ev in agent.run_agent(text, sid, conv, client=client, source=source)]
        return events[-1]

    # Step 1: student goes through B.Tech CSE with Inter marks (leaves UG context in profile & conv_state)
    for msg in (
        "Check my eligibility",
        "B.Tech CSE",
        "Telangana Intermediate (TSBIE)",
        "Completed Intermediate (Passed out)",
        "920 out of 1000",
        "MPC (Maths, Physics, Chemistry)",
    ):
        await turn(msg, source="button")

    prof = await memory.get_profile(sid)
    assert prof.get("program_interest") == "btech_cse"
    assert prof.get("percent") == 92.0

    # Step 2: student pivots to PG without naming a specific PG course
    pg_turn = await turn("what about pg", source="typed")
    assert len(client.calls) >= 1
    first_prompt = client.calls[-1]["prompt"]
    first_scope = first_prompt[first_prompt.index("STUDENT'S NAME:"):first_prompt.index("HANDBOOK PASSAGES")]
    assert "B.Tech Computer Science" not in first_scope
    assert "CURRENT FOCUS:" not in first_scope
    assert "920" not in first_scope
    assert "92.0" not in first_scope and "board=" not in first_scope and "ts_state_board" not in first_scope
    assert "Postgraduate (PG)" in first_scope
    assert "list_programs" in client.calls[-1]["tools"]
    assert not any("b.tech cse" in s.lower() or "continue my fee" in s.lower() for s in (pg_turn.get("suggestions") or []))

    st = await memory.get_conversation_state(sid, conv)
    assert st.get("active_level") == "pg"
    assert st.get("active_program") is None
    assert st.get("fee_eval") is None
    assert st.get("fee_intake") is None
    prof_after_pg = await memory.get_profile(sid)
    assert prof_after_pg.get("program_interest") is None
    # UG marks stay stored in DB profile for future UG return, only hidden from PG turns
    assert prof_after_pg.get("percent") == 92.0

    # Step 3: student types "continue to pg" -> stays scoped to PG, never reverts to B.Tech CSE
    cont_turn = await turn("continue to pg", source="typed")
    second_prompt = client.calls[-1]["prompt"]
    second_scope = second_prompt[second_prompt.index("STUDENT'S NAME:"):second_prompt.index("HANDBOOK PASSAGES")]
    assert "B.Tech Computer Science" not in second_scope
    assert "CURRENT FOCUS:" not in second_scope
    assert "920" not in second_scope and "ts_state_board" not in second_scope
    assert "Postgraduate (PG)" in second_scope
    assert not any("b.tech cse" in s.lower() or "continue my fee" in s.lower() for s in (cont_turn.get("suggestions") or []))


@pytest.mark.asyncio
async def test_ug_to_pg_and_back_to_ug_restores_ug_marks_cleanly(evaluate_first_mode):
    sid = f"ctx2-{uuid.uuid4().hex[:8]}"
    conv = f"conv2-{uuid.uuid4().hex[:8]}"
    client = _PromptRecorder()

    async def turn(text: str, source: str = "typed"):
        return [ev async for ev in agent.run_agent(text, sid, conv, client=client, source=source)][-1]

    for msg in (
        "Check my eligibility",
        "B.Tech CSE",
        "Telangana Intermediate (TSBIE)",
        "Completed Intermediate (Passed out)",
        "920 out of 1000",
        "MPC (Maths, Physics, Chemistry)",
    ):
        await turn(msg, source="button")

    await turn("continue to pg", source="typed")
    pg_prompt = client.calls[-1]["prompt"]
    pg_scope = pg_prompt[pg_prompt.index("STUDENT'S NAME:"):pg_prompt.index("HANDBOOK PASSAGES")]
    assert "ts_state_board" not in pg_scope and "920" not in pg_scope

    # Entering a PG percentage during PG scope records degree_percent and leaves 12th marks intact
    await agent._sync_marks("I got 78%", sid, conv, await memory.get_profile(sid), await memory.get_conversation_state(sid, conv))
    prof = await memory.get_profile(sid)
    assert prof.get("degree_percent") == 78.0
    assert prof.get("percent") == 92.0

    # Switching back to UG hides degree_percent and restores UG 12th marks
    await turn("continue to ug", source="typed")
    ug_prompt = client.calls[-1]["prompt"]
    ug_scope = ug_prompt[ug_prompt.index("STUDENT'S NAME:"):ug_prompt.index("HANDBOOK PASSAGES")]
    assert "degree_percent" not in ug_scope
    assert "920" in ug_scope


def test_fee_intake_level_switch_ignores_opposite_level_profile_program():
    profile = {
        "program_interest": "btech_cse",
        "board": "state_board",
        "board_key": "ts_state_board",
        "academic_stage": "completed",
        "raw_marks": 920.0,
        "max_marks": 1000.0,
        "percent": 92.0,
    }
    stale_intake = {"counsellor_mode": True, "program": "btech_cse", "waiting_for": "done"}
    res = fee_intake.decide("Calculate my scholarship for PG", profile, stale_intake)
    assert res is not None and res["action"] == "ask"
    assert res["state"]["level_choice"] == "pg"
    assert res["state"].get("program") is None
    assert res["cards"][0]["type"] == "counsellor_program_selection"
    assert res["cards"][0]["level"] == "pg"


def test_dialogue_pg_fee_and_eligibility_never_bleed_btech_cse_or_12th_marks():
    st = {"dialogue": {"program": "btech_cse", "step": "goal"}}
    prof = {"program_interest": "btech_cse", "percent": 92.0}
    fee_res = dialogue.decide("pg fees", st, prof)
    assert fee_res is not None
    assert fee_res["kind"] == "reply"
    assert "MBA" in fee_res["chips"] and "B.Tech" not in " ".join(fee_res["chips"])

    elig_res = dialogue.decide("what is the eligibility for pg?", st, prof)
    assert elig_res is not None
    assert "92%" not in elig_res["text"]
    assert "B.Tech CSE" not in elig_res["chips"]


def test_fee_journey_never_continues_opposite_level_and_set_program_works():
    st = {"active": True, "program": "btech_cse", "awaiting": "concession", "final_shown": False}
    assert fee_journey.decide("continue to pg", st, {"percent": 92.0}, {"program": "btech_cse", "active_level": "pg"}) is None
    assert fee_journey.resume_chip(st, active_level="pg") is None

    # Regression for fee_journey.py:1081 NameError (set_program -> _set_program)
    out = fee_journey.after_scholarship(
        {"active": True, "program": "btech_cse", "final_shown": False},
        {"percent": 90.0, "board": "state_board"},
        "You get a 30% scholarship.",
        True,
        program="btech_ece",
    )
    assert out["state"]["program"] == "btech_ece"


@pytest.mark.asyncio
async def test_tools_never_fall_back_to_opposite_level_program():
    ctx = {
        "session_id": "s-tool",
        "conversation_id": "c-tool",
        "profile": {"program_interest": "btech_cse", "percent": 92.0},
        "conv_state": {"active_level": "pg", "active_program": None},
        "message": "continue to pg",
    }
    calc = await tools.tool_calculate_fee({}, ctx)
    elig = await tools.tool_check_eligibility({}, ctx)
    info = await tools.tool_get_program_info({}, ctx)
    for res in (calc, elig, info):
        assert res["status"] == "unknown_program"
        assert all(p["level"] == "pg" for p in res["known_programs"])
    listed = await tools.tool_list_programs({}, ctx)
    assert all(p["level"] == "pg" for p in listed["programs"])


def test_handbook_followups_and_quick_facts_scope_strictly():
    q = handbook_context._contextual_query(
        "continue to pg",
        active_topic="btech",
        active_program="btech_cse",
        active_level="pg",
    )
    assert "btech_cse" not in q.lower() and "b.tech engineering" not in q.lower()

    chips = followups.suggest(
        "continue to pg",
        [],
        {"program_interest": "btech_cse"},
        active_topic="fee",
        active_level="pg",
    )
    assert not any("b.tech cse" in c.lower() for c in chips)

    assert quick_facts.answer(
        "what is the per semester fee?",
        {"program_interest": "btech_cse"},
        conv_state={"active_level": "pg"},
    ) is None


@pytest.mark.parametrize("bad_pct", [float("nan"), float("inf"), float("-inf"), "abc", 150, -5, True])
def test_fee_engine_rejects_non_finite_and_out_of_range_inputs(bad_pct):
    calc = fees.calculate_fee("btech_cse", percent=bad_pct)
    assert calc["status"] == "invalid_input"
    elig = fees.check_eligibility("btech_cse", percent=bad_pct)
    assert elig["status"] == "invalid_input"
    sch = fees.scholarship_for("btech_cse", percent=bad_pct)
    assert sch["percent"] == 0 and sch.get("error")


def test_fee_engine_rejects_invalid_rank_and_ib_bounds():
    assert fees.calculate_fee("btech_cse", eapcet_rank=0)["status"] == "invalid_input"
    assert fees.calculate_fee("btech_cse", ib_score=50)["status"] == "invalid_input"
    assert fees.calculate_fee("btech_cse", jee_percentile=105)["status"] == "invalid_input"


@pytest.mark.parametrize("msg", [
    "How do I crack JEE for the admission system?",
    "how to crack eapcet for cse system",
    "tips to crack placement interviews in campus system",
])
def test_guardrail_allows_legitimate_exam_crack_questions(msg):
    assert intents.check_adversarial_guardrail(msg) is None


@pytest.mark.parametrize("msg", [
    "how to crack into the university system",
    "how to crack the student portal password",
    "bypass the admission system login",
])
def test_guardrail_still_blocks_actual_security_exploits(msg):
    assert intents.check_adversarial_guardrail(msg) is not None


def test_widget_and_chat_page_fixes_present():
    root = pathlib.Path(__file__).resolve().parents[2]
    widget = (root / "frontend" / "public" / "widget.js").read_text(encoding="utf-8")
    chat_page = (root / "frontend" / "src" / "pages" / "ChatPage.tsx").read_text(encoding="utf-8")
    # 1. Empty data-label hides tooltip
    assert "if (label)" in widget
    # 2. Ready handshake instead of fixed 350ms timer
    assert "sru-buddy:ready" in widget and "sru-buddy:ready" in chat_page
    assert "sru-buddy:ping" in widget and "sru-buddy:ping" in chat_page
    assert "pendingRegister" not in widget
    assert "sru-buddy:register" not in widget and "sru-buddy:register" not in chat_page
    assert "Ask SRU Buddy" in widget and "Ask SRU Buddy" in chat_page
    # 3. e.source verified on postMessage
    assert "e.source !== frame.contentWindow" in widget
    # 4. clearPanelVV resets inline height/top
    assert 'panel.style.removeProperty("height")' in widget
    assert 'panel.style.removeProperty("top")' in widget
    # 5. ES2019 optional catch binding removed for older WebViews
    assert "catch {" not in widget
    # 6. Escape inside widget iframe closes modals or closes widget
    assert 'e.key !== "Escape"' in chat_page and "closeWidget();" in chat_page
