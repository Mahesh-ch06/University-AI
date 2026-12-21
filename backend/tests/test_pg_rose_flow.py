"""Regression tests for multi-turn PG scholarship & fee flows (Rose's MCA/M.Tech transcript).

Verifies:
1. Qualifying degree percentage (`degree_percent`) is stored cleanly for PG programmes and reused on
   subsequent PG turns (never confused with UG 10+2 marks, and never forcing PG students to re-enter
   marks already on file).
2. Confirming an offered fee lookup ("Yes" after eligibility) supplies fee tools (`calculate_fee`,
   `get_program_info`), enriches RAG query context, and shows ["Yes", "No"] chips cleanly.
3. Switching from a previously completed PG evaluation (e.g. M.Tech + Only girl child concession) to
   another PG programme (e.g. MCA) updates both `conv_state` and `profile["program_interest"]`, starts
   a fresh `fee_eval` when running a new evaluation, and never lets a stale `profile["program_interest"]`
   overwrite an open `fee_intake` programme when the student types marks ("78%").
4. Safety invariant preserved: UG 10+2 marks on file are NEVER reused as a PG qualifying degree percentage.
"""
from __future__ import annotations

import uuid

import pytest

from tests.fee_stage_cards import fee_card
from google.genai import types

from app.services import app_settings
from app.sru_agent import (
    agent,
    fee_coordinator,
    fee_intake,
    followups,
    handbook_context,
    memory,
    tools,
)


@pytest.fixture(autouse=True)
def evaluate_first_mode():
    app_settings.set_for_tests(fee_questions="evaluate_first")
    yield
    app_settings.set_for_tests(fee_questions="fee_card")


def _text_resp(text: str) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=[types.Part.from_text(text=text)])
            )
        ]
    )


def _fn_call_resp(name: str, args: dict) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(
                    role="model", parts=[types.Part.from_function_call(name=name, args=args)]
                )
            )
        ]
    )


def _declared_tool_names(config) -> list[str]:
    names: list[str] = []
    for t in (getattr(config, "tools", None) or []):
        for decl in (getattr(t, "function_declarations", None) or []):
            if getattr(decl, "name", None):
                names.append(decl.name)
    return names


class ScriptedRecorder:
    """Deterministic Gemini mock that records prompts/tools/contents per call."""

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[dict] = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        prompt = config.system_instruction or ""
        declared = _declared_tool_names(config)
        contents_list = list(contents)
        self.calls.append({"prompt": prompt, "tools": declared, "contents": contents_list})
        return self.handler(prompt, declared, contents_list)


def _last_user_text(contents: list) -> str:
    for item in reversed(contents):
        if getattr(item, "role", None) == "user":
            for p in getattr(item, "parts", None) or []:
                if getattr(p, "text", None):
                    return p.text
    return ""


def _has_function_response(contents: list) -> list[str]:
    names: list[str] = []
    for item in contents:
        for p in getattr(item, "parts", None) or []:
            fr = getattr(p, "function_response", None)
            if fr and getattr(fr, "name", None):
                names.append(fr.name)
    return names


def test_yes_after_mca_eligibility_unlocks_fee_tools_rag_and_chips():
    elig_answer = (
        "Your percentage of 78% meets the minimum requirement of 50% in a qualifying degree "
        "for the MCA programme.\n\n"
        "Would you like to know the annual tuition fee for the MCA programme?"
    )
    chips = followups.suggest(
        "Am I eligible for MCA with 78%?",
        [{"name": "check_eligibility", "status": "ok"}],
        {"program_interest": "mca"},
        answer=elig_answer,
    )
    assert chips == ["Yes", "No"]

    history = [
        {"role": "user", "text": "Am I eligible for MCA with 78%?"},
        {"role": "assistant", "text": elig_answer},
    ]
    selected = tools.select_tools_for_message(
        "Yes",
        {"active_program": "mca", "last_tools": ["check_eligibility"]},
        {"program_interest": "mca", "degree_percent": 78.0},
        history=history,
    )
    assert "calculate_fee" in selected
    assert "get_program_info" in selected

    q = handbook_context._contextual_query("Yes", history, active_topic=None, active_program="mca")
    assert "mca" in q.lower() and "fee" in q.lower()


@pytest.mark.asyncio
async def test_fee_intake_pg_reuses_stored_degree_percent_and_syncs_it():
    # Stored degree_percent on file for PG -> Fee button should NOT re-ask Step 1: Degree Percentage.
    res = fee_intake.decide(
        "Fee and scholarship for my marks",
        {"program_interest": "mca", "degree_percent": 78.0},
        {},
    )
    assert res is not None and res["action"] == "calculate"
    assert res["args"]["program"] == "mca"
    assert res["args"]["percent"] == 78.0

    # Fresh PG intake -> Step 1: Degree Percentage -> "78%" stores & syncs degree_percent.
    ask = fee_intake.decide("MCA fee", {}, {})
    assert ask["action"] == "ask" and ask["state"]["waiting_for"] == "degree_percent"
    done = fee_intake.decide("78%", {}, ask["state"])
    assert done["action"] == "calculate"
    assert done["state"].get("degree_percent") == 78.0
    sid = f"sync-deg-{uuid.uuid4().hex[:8]}"
    ctx = {"profile": {}}

    async def _set_state(**fields):
        return fields

    synced = await fee_coordinator.sync_intake_updates(done["state"], sid, {}, ctx, _set_state)
    assert synced.get("degree_percent") == 78.0


def test_ug_12th_marks_never_reused_as_pg_degree_percentage():
    ug_profile = {
        "program_interest": "btech_cse",
        "board": "state_board",
        "board_key": "ts_state_board",
        "board_label": "Telangana Intermediate (TSBIE)",
        "raw_marks": 850.0,
        "max_marks": 1000.0,
        "percent": 85.0,
        "academic_stage": "completed",
        "stream": "MPC",
    }
    res = fee_intake.decide("MCA fee", ug_profile, {})
    assert res is not None and res["action"] == "ask"
    assert res["state"]["waiting_for"] == "degree_percent"
    assert res["state"]["program"] == "mca"


@pytest.mark.asyncio
async def test_rose_typed_degree_percent_after_stale_mtech_never_reverts_to_mtech():
    sid = f"rose-type-{uuid.uuid4().hex[:8]}"
    conv_id = f"conv-rose-type-{uuid.uuid4().hex[:8]}"

    # Reproduce exact state from 13:32: stale M.Tech profile + completed M.Tech fee_eval,
    # while conversation active_program had just switched to MCA.
    await memory.update_profile(
        sid,
        name="Rose",
        phone="9876545353",
        welcome_actions_shown=True,
        program_interest="mtech",
    )
    await memory.update_conversation_state(
        sid,
        conv_id,
        active_program="mca",
        fee_eval={
            "active": True,
            "program": "mtech",
            "program_label": "M.Tech Computer Science & Engineering",
            "scholarship": "yes",
            "eligible": True,
            "scholarship_percent": 20,
            "special_concession": "Only girl child from Telangana",
            "special_concessions": ["Only girl child from Telangana"],
            "concession_note": "proof ready to submit",
            "hostel": "none",
            "transport": False,
            "final_shown": True,
        },
    )

    def _handle(prompt: str, declared: list[str], contents: list):
        return _text_resp("78% qualifies you for a 20% merit scholarship for MCA (₹1,20,000/yr).")

    client = ScriptedRecorder(_handle)

    # 13:32 button click
    d1 = [
        ev
        async for ev in agent.run_agent(
            "Fee and scholarship for my marks", sid, conv_id, client=client, source="button"
        )
    ][-1]
    assert "MCA" in d1["answer"]
    assert "M.Tech" not in d1["answer"]

    # 13:33 typed "78%"
    d2 = [
        ev async for ev in agent.run_agent("78%", sid, conv_id, client=client, source="typed")
    ][-1]
    assert "MCA" in d2["answer"]
    assert "Semester 1 tuition" in d2["answer"] and "20% scholarship" in d2["answer"]
    assert "~~₹75,000~~ **₹60,000**" in d2["answer"]
    assert "₹1,50,000" not in d2["answer"] and "₹1,20,000" not in d2["answer"]
    assert "M.Tech" not in d2["answer"]
    assert "₹1,00,000" not in d2["answer"]
    assert "Only girl child" not in d2["answer"]
    assert "fee_summary" not in {c.get("type") for c in (d2.get("cards") or [])}

    prof = await memory.get_profile(sid)
    assert prof.get("program_interest") == "mca"
    assert prof.get("degree_percent") == 78.0


@pytest.mark.asyncio
async def test_rose_full_conversation_mtech_to_mca_yes_and_button_fee_summary():
    sid = f"rose-full-{uuid.uuid4().hex[:8]}"
    conv_id = f"conv-rose-full-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Rose", phone="9876545353", welcome_actions_shown=True)

    calc_turns: list[dict] = []

    def _handle(prompt: str, declared: list[str], contents: list):
        fn_resps = _has_function_response(contents)
        last_u = _last_user_text(contents)
        if "Am I eligible for MCA" in last_u:
            if not fn_resps:
                return _fn_call_resp("check_eligibility", {"program": "mca", "percent": 78})
            return _text_resp(
                "Your percentage of 78% meets the minimum requirement of 50% in a qualifying degree "
                "for the MCA programme.\n\n"
                "Would you like to know the annual tuition fee for the MCA programme?"
            )
        if last_u.strip().lower() == "yes":
            assert "calculate_fee" in declared, f"calculate_fee missing from {declared}"
            assert "MCA" in prompt or "mca" in prompt.lower()
            state_prompt = prompt.split("HANDBOOK PASSAGES ALREADY FOUND FOR THIS MESSAGE")[0]
            assert "M.Tech" not in state_prompt
            if not fn_resps:
                # Omit percent on purpose so _student_scores must use stored PG degree_percent=78.0.
                return _fn_call_resp("calculate_fee", {"program": "mca"})
            return _text_resp(
                "The annual MCA tuition after your 20% merit scholarship is ₹1,20,000 (standard ₹1,50,000)."
            )
        calc_turns.append({"prompt": prompt, "user": last_u})
        return _text_resp("Updated.")

    client = ScriptedRecorder(_handle)

    async def _send(msg: str, source: str = "typed") -> dict:
        events = [ev async for ev in agent.run_agent(msg, sid, conv_id, client=client, source=source)]
        return events[-1]

    # Step A: Complete an earlier M.Tech CSE evaluation with "Only girl child from Telangana".
    r0 = await _send("Calculate my scholarship", source="button")
    assert "programme" in r0["answer"].lower()
    r1 = await _send("M.Tech", source="button")
    assert "Degree Percentage" in r1["answer"] or "qualifying degree" in r1["answer"]
    await _send("78%")
    await _send("Only girl child from Telangana")
    await _send("Yes, I have it")
    await _send("No hostel, I'm a day scholar")
    mtech_done = await _send("No, I'll manage")
    mtech_card = fee_card(mtech_done)                     # fee stage 1 (docs/99): the same snapshot
    assert mtech_card is not None
    assert mtech_card["data"]["program_key"] == "mtech"

    # Step B: Typed PG eligibility check for MCA with 78%.
    mca_elig = await _send("Am I eligible for MCA with 78%?", source="typed")
    assert mca_elig.get("suggestions") == ["Yes", "No"]

    # Step C: User replies "Yes" -> must run calculate_fee for MCA with stored 78%, emit calculate_fee card.
    mca_yes = await _send("Yes", source="typed")
    yes_cards = [c for c in (mca_yes.get("cards") or []) if c.get("type") == "calculate_fee"]
    assert yes_cards, f"Expected calculate_fee card on 'Yes', got {mca_yes.get('cards')}"
    fee_data = yes_cards[0]["data"]
    assert fee_data["program_key"] == "mca"
    assert fee_data["scholarship_percent"] == 20
    assert fee_data["tuition_first_year"] == "₹1,50,000"
    assert fee_data["tuition_first_year_after_scholarship"] == "₹1,20,000"

    # Step D: Tap "Fee and scholarship for my marks" button -> must NOT re-ask 78%,
    # must calculate MCA immediately and NOT carry over M.Tech's "Only girl child from Telangana".
    btn = await _send("Fee and scholarship for my marks", source="button")
    assert "Step 1: Degree Percentage" not in btn["answer"]
    assert "What percentage did you score" not in btn["answer"]
    assert "Only girl child" not in btn["answer"]
    assert "M.Tech" not in btn["answer"]
    assert fee_card(btn) is None

    # Step E: Complete the fresh MCA evaluation -> final fee_summary must be MCA ₹1,45,000 (not M.Tech).
    await _send("None of these apply")
    await _send("No hostel, I'm a day scholar")
    mca_done = await _send("No, I'll manage")
    final_card = fee_card(mca_done)
    assert final_card is not None
    summary_data = final_card["data"]
    assert summary_data["program_key"] == "mca"
    assert summary_data["original_tuition"] == "₹1,50,000"
    assert summary_data["payable_confirmed"] == "₹1,45,000"
    assert "Only girl child" not in mca_done["answer"]
