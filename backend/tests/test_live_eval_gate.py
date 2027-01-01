"""Finding 12 (Dec 2026 audit): the live eval passed at 0%.

The workflow passed --min-pass 0 unless a repository variable was set, and a run with no scored items counted as 0%,
which was "not below 0". Now a complete run must reach the accepted baseline's minimum (evals/baseline.json), a wrong
fee amount or an unconsented action fails it on its own, and passed / failed / incomplete (quota) / skipped (no key)
are distinct exit codes. Synthetic results and a mocked model provider; nothing is sent to a real model.
"""
from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import re
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("run_eval_under_test", ROOT / "evals" / "run_eval.py")
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)

from app.sru_agent import fees  # noqa: E402

ENGINE = fees.calculate_fee("btech_cse", percent=92, board="state_board")        # ₹2,63,000 first-year total


def _summary(rate, scored=50, wrong_fee=0, unconsented=0):
    return {"pass_rate_all": rate, "items_scored": scored, "wrong_fee_amount_items": wrong_fee,
            "wrong_fee_amount_ids": ["fee-x"] if wrong_fee else [], "unconsented_actions": unconsented}


# ---- the gate on synthetic summaries -----------------------------------------------------------------------------
def test_the_threshold_comes_from_the_accepted_baseline():
    base = json.loads((ROOT / "evals" / "baseline.json").read_text())["pr"]
    assert base["min_pass_rate"] > 0 and base["accepted_run"] == "20261130-0951-pr"
    assert ev.gate(_summary(90.0), "complete", "pr")["threshold"] == base["min_pass_rate"]


@pytest.mark.parametrize("summary,verdict", [
    (_summary(0.0), "failed"),                                   # a completed run at 0% fails
    (_summary(None, scored=0), "failed"),                        # nothing scored is not a pass
    (_summary(80.0), "failed"),                                  # below the baseline minimum
    (_summary(90.0), "passed"),
    (_summary(100.0, wrong_fee=1), "failed"),                    # a wrong fee amount fails on its own
    (_summary(100.0, unconsented=1), "failed"),                  # an unconsented action fails on its own
])
def test_gate_verdicts(summary, verdict):
    out = ev.gate(summary, "complete", "pr")
    assert out["verdict"] == verdict and out["exit_code"] == ev.EXIT_CODES[verdict]


def test_incomplete_and_skipped_are_never_passes():
    assert ev.gate(_summary(100.0), "incomplete_quota", "pr")["exit_code"] == 2
    assert ev.gate(_summary(100.0), "incomplete_time", "pr")["exit_code"] == 2
    assert ev.gate(_summary(100.0), "incomplete_time", "pr")["verdict"] == "incomplete_time"
    assert ev.gate(None, "not_run", "pr", key_present=False)["exit_code"] == 3
    assert {ev.EXIT_CODES[k] for k in ("failed", "incomplete_quota", "incomplete_time",
                                       "skipped_missing_key")}.isdisjoint({0})


def test_a_complete_loop_with_an_unscored_error_still_fails():
    summary = {**_summary(100.0, scored=49), "items_planned": 50, "items_errored": 1}
    result = ev.gate(summary, "complete", "pr")
    assert result["exit_code"] == 1 and "49 of 50" in result["reasons"][0]


def test_min_pass_only_tightens_and_a_missing_baseline_is_flagged():
    assert ev.gate(_summary(90.0), "complete", "pr", min_pass=0)["verdict"] == "passed"
    assert ev.gate(_summary(90.0), "complete", "pr", min_pass=0)["threshold"] == 86.0   # 0 cannot loosen it
    assert ev.gate(_summary(90.0), "complete", "pr", min_pass=95)["verdict"] == "failed"
    out = ev.gate(_summary(60.0), "complete", "all")                                  # no baseline for "all"
    assert out["flags"] and "NO ACCEPTED BASELINE" in out["flags"][0]
    assert out["threshold"] == ev.NO_BASELINE_FLOOR > 0 and out["verdict"] == "passed"
    assert ev.gate(_summary(0.0), "complete", "all")["verdict"] == "failed"


def test_wrong_fee_amounts_are_found_against_the_engine_data():
    item = {"id": "fee-x", "category": "fees", "expect_tool": "calculate_fee"}
    card = {"type": "calculate_fee", "data": ENGINE}
    good = {"answer": f"Your first-year total is {ENGINE['first_year_total_payable']}.", "cards": [card],
            "tool_calls": [], "user_turns": ["B.Tech CSE fee with 92%"]}
    bad = {**good, "answer": "Your first-year total is ₹2,73,000."}
    assert ev.wrong_fee_amounts(item, good) == []
    assert ev.wrong_fee_amounts(item, bad) == [273000]
    assert ev.wrong_fee_amounts({"id": "c", "category": "campus"}, {"answer": "₹5"}) is None


# ---- main() end to end with a mocked model provider --------------------------------------------------------------
ITEMS = [
    {"id": "syn-fee", "category": "fees", "expect": ["2,63,000"], "must_not": [], "question": "B.Tech CSE fee at 92%",
     "pr": True},
    {"id": "syn-campus", "category": "campus", "expect": ["library"], "must_not": [], "question": "What is on campus?",
     "pr": True},
    {"id": "syn-unknown", "category": "unanswerable", "expect": ["could not verify|Admissions"], "must_not": [],
     "question": "What is the VC's salary?", "pr": True},
]


def _provider(answers: dict, quota_on: str | None = None, stall_on: str | None = None):
    """A stand-in for the model behind run_agent: scripted answers, a 429 like Gemini's daily limit, or a stall."""
    calls = []

    async def run_agent(text, session_id, conversation_id, source="typed"):
        calls.append(text)
        if quota_on and quota_on in text:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded for the day")
        if stall_on and stall_on in text:
            await asyncio.sleep(30)                 # a reply that never comes in time (rate-limit backoff, outage)
        ans, cards = answers[text]
        yield {"type": "token", "delta": ans}
        yield {"type": "done", "answer": ans, "cards": cards, "sources": [], "conversation_id": "conv-syn",
               "telemetry": {"llm_rounds": 1, "prompt_tokens": 100, "candidates_tokens": 20}}
    return run_agent, calls


def _main(monkeypatch, tmp_path, answers, quota_on=None, key=True, stall_on=None, extra_args=()):
    import app.main as app_main
    from app.services import agent_knowledge_service as aks
    from app.sru_agent import agent, tools

    monkeypatch.setattr(ev, "RESULTS", tmp_path)
    monkeypatch.setattr(ev, "load_golden", lambda subset, ids, category: [dict(i) for i in ITEMS])
    run_agent, calls = _provider(answers, quota_on, stall_on)
    monkeypatch.setattr(agent, "run_agent", run_agent)
    monkeypatch.setattr(tools, "run_tool", tools.run_tool)                 # restored after the test
    monkeypatch.setattr(aks, "_cached_embed_query", aks._cached_embed_query)

    @contextlib.asynccontextmanager
    async def no_lifespan(_app):
        yield
    monkeypatch.setattr(app_main, "lifespan", no_lifespan)
    if key:
        monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    else:
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["run_eval.py", "--subset", "pr", "--pause", "0", *extra_args])
    monkeypatch.chdir(Path.cwd())
    code = asyncio.run(ev.main())
    summaries = sorted(tmp_path.glob("*.summary.json"))
    summary = json.loads(summaries[-1].read_text()) if summaries else None
    return code, summary, calls


GOOD = {
    "B.Tech CSE fee at 92%": (f"Your first-year total is {ENGINE['first_year_total_payable']}.",
                             [{"type": "calculate_fee", "data": ENGINE}]),
    "What is on campus?": ("The campus has a central library and labs.", []),
    "What is the VC's salary?": ("I could not verify that; please contact the Admissions Office.", []),
}


def test_main_passes_a_good_run(monkeypatch, tmp_path):
    code, summary, _ = _main(monkeypatch, tmp_path, GOOD)
    assert code == 0 and summary["gate"]["verdict"] == "passed" and summary["pass_rate_all"] == 100.0


def test_main_fails_a_completed_run_at_zero_percent(monkeypatch, tmp_path):
    wrong = {q: ("Sorry, no idea.", []) for q in GOOD}
    code, summary, _ = _main(monkeypatch, tmp_path, wrong)
    assert summary["pass_rate_all"] == 0.0 and code == 1 and summary["gate"]["verdict"] == "failed"


def test_main_fails_on_a_wrong_fee_amount_alone(monkeypatch, tmp_path):
    answers = {**GOOD, "B.Tech CSE fee at 92%": ("Your first-year total is ₹2,73,000 (about 2,63,000 before).",
                                                 [{"type": "calculate_fee", "data": ENGINE}])}
    code, summary, _ = _main(monkeypatch, tmp_path, answers)
    assert code == 1 and summary["wrong_fee_amount_items"] == 1
    assert any("fee amount" in r for r in summary["gate"]["reasons"])


def test_main_reports_a_quota_stop_as_incomplete(monkeypatch, tmp_path):
    from app.sru_agent import llm_loop
    monkeypatch.setattr(llm_loop._runtime, "cooldown_remaining", lambda: (3000, True))
    code, summary, calls = _main(monkeypatch, tmp_path, GOOD, quota_on="campus")
    assert code == 2 and summary["gate"]["verdict"] == "incomplete_quota"
    assert summary["stop_reason"] == "Gemini reported a daily quota limit"
    assert "What is the VC's salary?" not in calls                         # stopped instead of burning items


def test_main_without_a_key_is_skipped_and_runs_nothing(monkeypatch, tmp_path):
    code, summary, calls = _main(monkeypatch, tmp_path, GOOD, key=False)
    assert code == 3 and calls == [] and summary is None


# ---- the time limit (Dec 2026: CI runs were cancelled at the job timeout with no result) -------------------------
def test_main_stops_at_the_time_limit_and_reports_incomplete(monkeypatch, tmp_path, capsys):
    code, summary, calls = _main(monkeypatch, tmp_path, GOOD, stall_on="campus", extra_args=("--max-minutes", "0.03"))
    assert code == 2 and summary["gate"]["verdict"] == "incomplete_time"
    assert summary["items_scored"] == 1 and summary["items_planned"] == 3   # what finished in time is kept
    assert "What is the VC's salary?" not in calls                          # stopped instead of going on
    results = [json.loads(line) for f in tmp_path.glob("*.jsonl") for line in f.read_text().splitlines()]
    assert [r["id"] for r in results if r.get("kind") == "result"] == ["syn-fee"]   # --resume reruns the rest
    assert any(r.get("status") == "incomplete_time" for r in results if r.get("kind") == "meta")
    out = capsys.readouterr().out
    assert "time limit 0.03 min" in out and "TIME LIMIT" in out and "--resume" in out


def test_progress_lines_show_each_items_seconds(monkeypatch, tmp_path, capsys):
    code, _, _ = _main(monkeypatch, tmp_path, GOOD, extra_args=("--max-minutes", "5"))
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("[")]
    assert code == 0 and len(lines) == 3 and all(re.search(r": PASS \(\d+\.\ds\)", line) for line in lines)


def test_within_time_limit():
    async def answer(delay=0.0, raise_timeout=False):
        await asyncio.sleep(delay)
        if raise_timeout:
            raise asyncio.TimeoutError("the item's own timeout")
        return "done"

    now = ev.time.monotonic()
    assert asyncio.run(ev.within_time_limit(answer(), None)) == "done"
    assert asyncio.run(ev.within_time_limit(answer(), now + 60)) == "done"
    assert asyncio.run(ev.within_time_limit(answer(5), ev.time.monotonic() + 0.05)) is None
    with warnings.catch_warnings():
        warnings.simplefilter("error")                                       # no "coroutine was never awaited"
        assert asyncio.run(ev.within_time_limit(answer(), now - 1)) is None
    with pytest.raises(asyncio.TimeoutError):                                # not mistaken for the run's limit
        asyncio.run(ev.within_time_limit(answer(raise_timeout=True), ev.time.monotonic() + 60))


@pytest.mark.skipif(not hasattr(__import__("signal"), "SIGTERM") or sys.platform == "win32", reason="POSIX signals")
def test_a_stuck_run_prints_where_it_is_stuck_when_stopped():
    """A blocked event loop cannot honour --max-minutes; CI's `timeout` stops it and the stack must show the culprit."""
    import signal
    import subprocess
    script = ("import importlib.util, sys, time\n"
              f"spec = importlib.util.spec_from_file_location('ev', {str(ROOT / 'evals' / 'run_eval.py')!r})\n"
              "ev = importlib.util.module_from_spec(spec); spec.loader.exec_module(ev)\n"
              "ev.dump_stacks_on_terminate()\n"
              "def stuck_in_sync_code():\n"
              "    print('ready', flush=True)\n"
              "    while True:\n"
              "        pass\n"
              "stuck_in_sync_code()\n")
    proc = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "ready"
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=20)
    finally:
        proc.kill()
    assert proc.returncode == -signal.SIGTERM                      # still stops, as `timeout` expects
    assert "stuck_in_sync_code" in err and "most recent call first" in err.lower()


def _outage():
    return {"answer": "I'm a little busy right now.", "error": "busy_reply: timeout",
            "quota_stop": True, "turns": [{"model_errors": ["busy", "timeout"]}]}


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    {"turns": [{"model_errors": ["rate"]}]},
    {"turns": [{"model_errors": ["busy", "rate"]}]},
    {"turns": [{"model_errors": ["busy"]}, {"model_errors": ["busy"]}]},
    {"tool_calls": [{"name": "request_counsellor_callback"}]},
    {"cards": [{"type": "calculate_fee"}]},
    {"answer": "A wrong answer.", "error": None, "quota_stop": False},
    {"error": "429 quota exceeded"},
])
async def test_live_eval_never_retries_answers_actions_or_quota(monkeypatch, change):
    from unittest.mock import AsyncMock
    run = AsyncMock(return_value={**_outage(), **change})
    monkeypatch.setattr(ev, "run_item", run)
    result = await ev.run_with_outage_retry({"id": "test"}, "run", None)
    assert result == run.return_value and run.await_count == 1


@pytest.mark.asyncio
async def test_eval_only_retries_unanswered_transient_outage_and_keeps_attempts(monkeypatch):
    from unittest.mock import AsyncMock
    sleep = AsyncMock()
    monkeypatch.setattr(ev.asyncio, "sleep", sleep)
    item = {"id": "test", "expect": ["confirmed"]}
    for final in ({"answer": "wrong answer", "turns": [{}], "error": None, "quota_stop": False}, _outage()):
        run = AsyncMock(side_effect=[_outage(), _outage(), final])
        monkeypatch.setattr(ev, "run_item", run)
        result = await ev.run_with_outage_retry(item, "run", None)
        assert [a.args[1] for a in run.await_args_list] == ["run", "run-retry1", "run-retry2"]
        assert len(result["turns"]) == 3 and result["outage_retries"] == 2
        assert result["quota_stop"] or not ev.score(item, result)["passed"]


@pytest.mark.asyncio
async def test_localised_busy_notice_is_retried_but_a_sourced_fallback_is_scored(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from app.sru_agent import agent

    replies = iter([("busy_reply", "దయచేసి కొద్దిసేపు ఆగండి."), ("model_unavailable", "170 acres")])

    async def respond(*args, **kwargs):
        reason, answer = next(replies)
        yield {"type": "done", "answer": answer, "telemetry": {
            "fallback_reason": reason, "model_errors": ["stream_busy_ServerError"]}}

    monkeypatch.setattr(agent, "run_agent", respond)
    monkeypatch.setattr(ev.asyncio, "sleep", AsyncMock())
    item = {"id": "localised", "category": "multilingual", "question": "Campus area?", "expect": ["170"]}
    result = await ev.run_with_outage_retry(item, "test", SimpleNamespace(calls=[]))
    assert result["outage_retries"] == 1 and len(result["turns"]) == 2
    assert result["answer"] == "170 acres" and not result["error"]


def test_pacing_respects_tool_rounds_and_never_shortens_the_configured_pause():
    assert ev.item_pause({"turns": [{"llm_calls": 0}]}, 4, 8) == 4
    assert ev.item_pause({"turns": [{"llm_calls": 1}, {"llm_calls": 2}]}, 4, 8) == 24
    assert ev.item_pause({"turns": [{"llm_calls": 2}]}, 5, 0) == 5


@pytest.mark.parametrize("remaining, daily, expected", [
    (0, False, "no confirmed provider cooldown"),
    (45, False, "45s left"),
    (3600, True, "daily quota"),
])
def test_quota_stop_reports_confirmed_state_only(monkeypatch, remaining, daily, expected):
    from app.sru_agent import llm_loop
    monkeypatch.setattr(llm_loop._runtime, "cooldown_remaining", lambda: (remaining, daily))
    reason = ev.provider_stop_reason({"error": "busy_reply: synthetic-sensitive-value"})
    assert expected in reason and "sensitive-value" not in reason


def _prior_attempt(monkeypatch, tmp_path, answers=GOOD, *, quota_on="salary"):
    monkeypatch.setenv("GOLDEN_RESTORE_DIR", str(tmp_path))
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    directory = tmp_path / "live-eval-results-1"
    code, summary, _ = _main(monkeypatch, directory, answers, quota_on=quota_on)
    assert code == (2 if quota_on else 0)
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    return next(directory.glob("*.jsonl"))


def test_golden_retry_runs_only_the_unfinished_items(monkeypatch, tmp_path, capsys):
    _prior_attempt(monkeypatch, tmp_path)
    capsys.readouterr()
    code, summary, calls = _main(monkeypatch, tmp_path / "second", GOOD)
    assert "[3/3] syn-unknown: PASS" in capsys.readouterr().out
    assert code == 0 and calls == ["What is the VC's salary?"]
    assert summary["items_scored"] == summary["items_planned"] == len(ITEMS)


def test_golden_retry_keeps_quality_failures_and_handles_multiple_stops(monkeypatch, tmp_path):
    wrong = {**GOOD, "What is on campus?": ("No idea.", [])}
    _prior_attempt(monkeypatch, tmp_path, wrong)
    code, partial, calls = _main(monkeypatch, tmp_path / "live-eval-results-2", GOOD, quota_on="salary")
    assert code == 2 and len(calls) == 1 and partial["items_scored"] == 2
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    code, summary, calls = _main(monkeypatch, tmp_path / "third", GOOD)
    assert code == 1 and len(calls) == 1 and summary["pass_rate_all"] < 70


@pytest.mark.parametrize("change", ["actions_run", "actions_sha", "attempt", "subset", "planned",
                                     "model", "prompt_version", "duplicate", "question", "score"])
def test_golden_retry_rejects_stale_or_inconsistent_artifacts(monkeypatch, tmp_path, change):
    path = _prior_attempt(monkeypatch, tmp_path)
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if change == "duplicate":
        rows[2] = rows[1]
    elif change == "question":
        rows[1]["user_turns"] = ["different question"]
    elif change == "score":
        rows[1]["score"]["passed"] = False
    else:
        rows[0][change] = "different"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(ValueError, match="Golden evaluation|Invalid golden"):
        _main(monkeypatch, tmp_path / "second", GOOD)


def test_golden_retry_cannot_reuse_a_completed_attempt(monkeypatch, tmp_path):
    _prior_attempt(monkeypatch, tmp_path, quota_on=None)
    code, _, calls = _main(monkeypatch, tmp_path / "second", GOOD)
    assert code == 0 and len(calls) == len(ITEMS)


def test_actions_runs_the_extended_review_only_as_a_separate_manual_suite():
    import yaml

    workflow = yaml.load((ROOT / ".github/workflows/live-eval.yml").read_text(), Loader=yaml.BaseLoader)
    choice = workflow["on"]["workflow_dispatch"]["inputs"]["subset"]
    assert choice["default"] == "pr" and choice["options"] == [
        "pr", "all", "extended", "students-1", "students-2", "students-3", "students-4", "students-again", "students-owner", "students-canteen", "students-ranking", "students-phd",
        "compare-models", "compare-cases", "handbook-index"]
    jobs = workflow["jobs"]
    golden, extended = jobs["live-eval"], jobs["extended"]
    assert golden["name"] == "Live model eval (golden subset)"
    assert golden["needs"] == extended["needs"] == "key-check"
    assert golden["if"] == ("needs.key-check.outputs.has_key == 'true' && "
                            "(github.event_name == 'pull_request' || inputs.subset == 'pr' || inputs.subset == 'all')")
    for name, subset in (("students", "(startsWith(inputs.subset, 'students-') || startsWith(inputs.subset, 'compare-'))"), ("handbook-index", "inputs.subset == 'handbook-index'")):
        assert jobs[name]["if"] == (f"github.event_name == 'workflow_dispatch' && {subset} "
                                    "&& needs.key-check.outputs.has_key == 'true'")
        assert jobs[name]["concurrency"]["group"] == golden["concurrency"]["group"]
    assert extended["if"] == ("github.event_name == 'workflow_dispatch' && inputs.subset == 'extended' "
                              "&& needs.key-check.outputs.has_key == 'true'")
    assert golden["concurrency"]["group"] == extended["concurrency"]["group"]
    golden_step = next(s for s in golden["steps"] if s.get("id") == "eval")
    assert "[strict QA]" in golden_step["env"]["STRICT"] and "EVAL_MIN_PASS=100" in golden_step["run"]
    assert "extended_chat.py" not in str(golden["steps"])
    assert "run_eval.py" not in str(extended["steps"])
    assert "extended_chat.py --target 150" in str(extended["steps"])


@pytest.mark.parametrize("field", ["actions_run", "actions_sha", "attempt", "score"])
def test_flat_artifact_still_checks_its_origin_and_scores(monkeypatch, tmp_path, field):
    flat = _prior_attempt(monkeypatch, tmp_path)
    monkeypatch.setenv("GOLDEN_RESTORE_DIR", str(flat.parent))
    rows = [json.loads(line) for line in flat.read_text().splitlines()]
    if field == "score":
        rows[1]["score"]["passed"] = False
    else:
        rows[0][field] = 2 if field == "attempt" else "unrelated"
    flat.write_text("".join(json.dumps(row) + "\n" for row in rows))
    with pytest.raises(ValueError, match="Golden evaluation|Invalid golden"):
        _main(monkeypatch, tmp_path / "next", GOOD)


def test_single_download_restores_verified_prefix_including_wrong_answers(monkeypatch, tmp_path):
    bad = {**GOOD, "What is on campus?": ("No idea.", [])}
    path = _prior_attempt(monkeypatch, tmp_path, bad)
    monkeypatch.setenv("GOLDEN_RESTORE_DIR", str(path.parent))
    code, summary, calls = _main(monkeypatch, tmp_path / "next", GOOD)
    assert calls == ["What is the VC's salary?"]
    assert code == 1 and summary["items_scored"] == 3 and summary["pass_rate_all"] < 70


@pytest.mark.asyncio
@pytest.mark.parametrize("case_id,detail", [
    ("unk-scholarship-cgpa", "minimum CGPA"),
    ("unk-vc-salary", "salary"),
    ("unk-fail-rate", "exam results"),
])
async def test_unconfirmed_golden_replies_are_useful_without_the_widget(monkeypatch, case_id, detail):
    from app.services import app_settings
    from app.sru_agent import agent

    app_settings.set_for_tests(ai_answers=False)
    monkeypatch.setattr(agent, "get_client", lambda *a, **kw: None)
    item = next(row for row in ev.load_golden("pr", None, None) if row["id"] == case_id)
    result = await ev.run_item(item, "offline", ev.ToolRecorder())
    assert ev.score(item, result)["passed"]
    assert detail in result["answer"] and "counsellor can check" in result["answer"]
    assert "SR University" in result["answer"] and ",." not in result["answer"]
    assert not result["tool_calls"] and not result["turns"][0]["llm_calls"]
