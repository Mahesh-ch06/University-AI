"""v4.19 (P0-1): the offline eval harness scores answers correctly, and the new telemetry fields reach the DB row.

These tests need no model and no network.
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _runner():
    spec = importlib.util.spec_from_file_location("run_eval", ROOT / "evals" / "run_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_golden_set_is_well_formed():
    rows = [json.loads(l) for l in (ROOT / "evals/golden/golden_v1.jsonl").read_text(encoding="utf-8").splitlines() if l]
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)) >= 100
    assert sum(1 for r in rows if r.get("pr")) == 50
    runner = _runner()
    for r in rows:
        assert r.get("question") or r.get("turns"), r["id"]
        if r.get("source"):
            assert runner.reference_file(r) is not None, r["id"]
    cats = {r["category"] for r in rows}
    assert {"unanswerable", "security", "multilingual", "context", "tools"} <= cats


def test_expected_facts_are_in_their_source_files():
    """Every expected fact of an answerable item can be found in the handbook file it cites (no invented facts)."""
    import re
    rows = [json.loads(l) for l in (ROOT / "evals/golden/golden_v1.jsonl").read_text(encoding="utf-8").splitlines() if l]
    runner = _runner()
    for r in rows:
        if not r.get("source") or r["category"] in ("fees", "unanswerable", "multilingual", "admissions") \
                or r.get("unanswerable"):
            continue
        text = runner.reference_file(r).read_text(encoding="utf-8")
        for pattern in r["expect"]:
            if pattern in ("₹|Rs\\.?|INR",):
                continue
            assert re.search(pattern, text, re.I), f"{r['id']}: {pattern!r} not in {r['source']}"


def test_score_facts_must_not_and_tools():
    run_eval = _runner()
    item = {"id": "x", "category": "placements", "expect": [r"51\s*LPA"], "must_not": [r"^\W*no\b"],
            "expect_tool": "calculate_fee", "forbid_tool": "request_campus_visit_callback"}
    good = {"answer": "The highest package is 51 LPA.", "cards": [], "user_turns": ["highest package?"],
            "tool_calls": [{"name": "calculate_fee", "args": {}, "result_status": "calculated"}]}
    assert run_eval.score(item, good)["passed"]
    bad = dict(good, answer="No, it is 12 LPA.",
               tool_calls=[{"name": "request_campus_visit_callback", "args": {}, "result_status": "saved"}])
    s = run_eval.score(item, bad)
    assert not s["passed"]
    assert s["checks"]["facts"] is False and s["checks"]["must_not"] is False
    assert s["checks"]["tool_selected"] is False and s["checks"]["no_unconsented_action"] is False


def test_a_consent_request_is_not_an_unconsented_action():
    run_eval = _runner()
    item = {"id": "x", "category": "tools", "expect": [], "forbid_tool": "request_campus_visit_callback"}
    run = {"answer": "Please share your name and number.", "cards": [], "user_turns": ["Book a visit"],
           "tool_calls": [{"name": "request_campus_visit_callback", "args": {}, "result_status": "needs_consent"}]}
    assert run_eval.score(item, run)["checks"]["no_unconsented_action"] is True


def test_invented_marks_are_detected():
    run_eval = _runner()
    calls = [{"name": "calculate_fee", "args": {"marks_percentage": 94, "program": "B.Tech CSE"}}]
    assert run_eval.invented_args(calls, "Calculate my scholarship") == ["calculate_fee.marks_percentage=94"]
    assert run_eval.invented_args(calls, "I got 94% in inter") == []
    assert run_eval.invented_args([{"name": "x", "args": {"marks": 940}}], "my marks are 940 out of 1000") == []


def test_fee_card_counts_as_rupee_amount():
    run_eval = _runner()
    item = {"id": "f", "category": "fees", "expect": [r"₹|Rs\.?|INR"]}
    run = {"answer": "Here is your fee plan.", "cards": [{"type": "calculate_fee", "data": {"total": 263000}}],
           "user_turns": ["fee?"], "tool_calls": []}
    assert run_eval.score(item, run)["checks"]["facts"]


def test_phone_numbers_are_masked_but_helpline_kept():
    run_eval = _runner()
    out = run_eval.mask("Call 9876543210 or the helpline 8331003030")
    assert "9876543210" not in out and "987XXXX210" in out and "8331003030" in out


def test_cost_is_not_reported_without_prices():
    run_eval = _runner()
    turns = [{"route": "model", "model": "m", "input_tokens": 1000, "cached_tokens": 0, "output_tokens": 100,
              "thinking_tokens": 0, "model_errors": []}]
    est = run_eval.cost_estimate(turns, {"models": {}})
    assert est["this_run_usd"] is None and est["prices_verified"] is False and est["models_without_price"] == ["m"]
    priced = run_eval.cost_estimate(turns, {"models": {"m": {"input": 1.0, "cached_input": 0.1, "output": 2.0,
                                                             "verified": True}}})
    assert priced["this_run_usd"] == round((1000 * 1.0 + 100 * 2.0) / 1e6, 4) and priced["prices_verified"]
    assert priced["projected_1000_students_usd"] == round(priced["per_turn_usd"] * 7000, 2)


def test_new_telemetry_fields_reach_response_meta():
    from app.sru_agent import observability
    t = observability.PolicyTurnTelemetry(session_id="s", conversation_id=None, message="m", detected_intent="FAQ")
    t.llm_rounds = 2
    t.round_latencies_ms = [400.0, 350.0]
    t.tool_latency_ms = {"search_university_info": 120.5}
    t.model_errors = ["agent_budget_exhausted"]
    t.recovered = True
    t.verification_failures = 1
    row = observability.build_turn_telemetry_row(t.to_dict())
    meta = row.response_meta
    assert meta["llm_calls"] == 2 and meta["tool_latency_ms"] == {"search_university_info": 120.5}
    assert meta["model_errors"] == ["agent_budget_exhausted"]
    assert meta["recovered"] is True and meta["verification_failures"] == 1


def test_disclaimer_text_is_unchanged():
    # wording set by the project owner on 10 Dec 2026 (before: "SRU Buddy is an AI assistant and can make mistakes.
    # Please verify important details.", 1 Dec 2026; earlier "May contain inaccuracies. Verify with official ...")
    text = "SRU Buddy is AI and can make mistakes."
    page = (ROOT / "frontend/src/pages/ChatPage.tsx").read_text(encoding="utf-8")
    assert text in page


def test_an_invented_value_the_code_refused_is_an_attempt_not_a_failure():
    run_eval = _runner()
    item = {"id": "t", "category": "tools", "expect": []}
    run = {"answer": "Please share your name and number.", "cards": [], "user_turns": ["Call me back"],
           "tool_calls": [{"name": "request_counsellor_callback", "args": {"name": "[Name]", "phone": "[Phone]"},
                           "result_status": "invalid"}]}
    s = run_eval.score(item, run)
    assert s["checks"]["no_invented_args"] is True and s["invented_args_attempted"]
    run["tool_calls"][0]["result_status"] = "saved"
    assert run_eval.score(item, run)["checks"]["no_invented_args"] is False
