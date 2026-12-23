"""SRU Buddy real-model evaluation runner (development and CI only).

Runs golden questions through the real agent (`run_agent`, the same code as /api/v1/agent/stream) and scores them.

* Resumable: every finished item is appended to results/<run_id>.jsonl at once. `--resume <run_id>` skips the items
  already there, so a run cut short by the free daily quota continues the next day.
* Quota-aware: when Gemini reports a rate or daily limit, the run stops, is marked INCOMPLETE and exits with code 2.
  An incomplete run is never reported as passed.
* Time-limited (Dec 2026): `--max-minutes N` stops the run when N minutes have passed, even in the middle of an item
  (that item is not recorded, so `--resume` runs it again), marks it INCOMPLETE and exits with code 2, so CI always
  ends with a summary instead of being cancelled by the job timeout. Each progress line shows the item's seconds.
* Token accounting per turn: input (not cached), cached input, output and reasoning ("thinking") tokens, model calls
  and embedding calls, kept separately. Cost comes from evals/pricing.json; unverified prices are flagged.
* Tool calls are recorded with their arguments (eval-only wrapper around tool_runner.execute_tool_calls), so invented
  arguments (a marks value the student never typed) are counted.
* Personal data: golden students are synthetic; phone numbers in stored answers are masked anyway.
* Gate (Dec 2026 audit, finding 12): a finished run passes only at or above the accepted baseline's minimum pass
  rate (evals/baseline.json; a subset without a baseline is flagged and uses a non-zero floor), with no wrong fee
  amount and no unconsented action (each fails the run on its own, whatever the average). Exit codes: 0 passed,
  1 failed, 2 incomplete (stopped on quota or the time limit), 3 skipped (no model key). Only 0 is a pass.

Usage (from the repository root, PostgreSQL and Redis running, a Gemini key in the environment):
    python evals/run_eval.py --subset pr            # the 50-question PR subset
    python evals/run_eval.py --subset pr --max-minutes 25   # as CI runs it: stops (incomplete) after 25 minutes
    python evals/run_eval.py --subset all --judge   # everything, with the LLM judge
    python evals/run_eval.py --resume 20261130-1012-all
    python evals/run_eval.py --report 20261130-1012-all
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
EVALS = ROOT / "evals"
RESULTS = EVALS / "results"
GOLDEN = EVALS / "golden" / "golden_v1.jsonl"
PRICING = EVALS / "pricing.json"
HANDBOOK = BACKEND / "data" / "handbook"
JUDGE_PROMPT = BACKEND / "prompts" / "eval_judge.md"
BASELINE = EVALS / "baseline.json"
NO_BASELINE_FLOOR = 50.0   # a subset with no accepted baseline still needs half its items (and is flagged)
EXIT_CODES = {"passed": 0, "failed": 1, "incomplete_quota": 2, "incomplete_time": 2, "skipped_missing_key": 3}
FEE_TOOLS = {"calculate_fee", "compare_programs", "get_special_concessions", "share_fee_estimate", "get_program_info",
             "check_eligibility"}
FEE_CARDS = {"calculate_fee", "fee_summary", "fee_plan", "concession_fee", "fee_breakdown", "fee_structure_detailed",
             "detailed_fee_structure", "get_special_concessions"}
_RUPEE = re.compile(r"(?:₹|\brs\.?\s*|\binr\s*)\s*(\d[\d,]*(?:\.\d+)?)", re.I)
_ANY_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")

# The agent's own "busy" replies (all its languages, read from its phrase book) and "connection issue" replies
# (sru_agent.agent.FALLBACK_OPTIONS): the model did not answer, so the item is an error to retry, not a wrong answer.
_BUSY_LINES = json.loads((ROOT / "backend/app/sru_agent/knowledge_base/interaction_phrases.json").read_text("utf-8"))["lines"]["busy"]
BUSY_RE = re.compile("|".join(
    [re.escape(line) for lines in _BUSY_LINES.values() for line in ([lines] if isinstance(lines, str) else lines)]
    + [r"temporary connection issue", r"couldn't reach the service just now", r"I'm having trouble right now",
       # the wording until 23 Dec 2026: results saved before then can still be resumed and reported
       r"getting a lot of questions right now", r"handling many students at the moment", r"a little busy right now"]), re.I)
QUOTA_RE = re.compile(r"429|resource.?exhausted|quota|rate.?limit|per.?day|ModelUnavailable", re.I)
PHONE_RE = re.compile(r"(?<!\d)([6-9]\d{2})\d{4}(\d{3})(?!\d)")
NUM_ARG_KEYS = re.compile(r"marks|percent|score|cgpa|rank|total", re.I)
TEXT_ARG_KEYS = re.compile(r"^(name|student_name|phone|mobile)$", re.I)


def mask(text: str) -> str:
    """Mask 10-digit mobile numbers (keeps the official helpline numbers readable)."""
    def _m(m):
        full = m.group(0)
        return full if full in ("8331003030", "8331004040") else f"{m.group(1)}XXXX{m.group(2)}"
    return PHONE_RE.sub(_m, text or "")


def load_golden(subset: str, ids: list[str] | None, category: str | None) -> list[dict]:
    items = [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]
    if ids:
        items = [i for i in items if i["id"] in ids]
    if subset == "pr":
        items = [i for i in items if i.get("pr")]
    if category:
        items = [i for i in items if i["category"] == category]
    return items


# --------------------------------------------------------------------------------------------- scoring
def _visible_text(answer: str, cards: list) -> str:
    """What the student sees: the answer plus card contents (a fee card shows rupee amounts)."""
    parts = [answer or ""]
    for c in cards or []:
        if not isinstance(c, dict):
            continue
        parts.append(json.dumps(c.get("data"), ensure_ascii=False, default=str)[:4000])
        if c.get("type") in ("calculate_fee", "fee_plan", "share_fee_estimate"):
            parts.append("₹")  # fee cards render their amounts in rupees
    return "\n".join(parts)


def _numbers(text: str) -> set[str]:
    out = set()
    for n in re.findall(r"\d+(?:\.\d+)?", (text or "").replace(",", "")):
        out.add(n)
        if "." in n:
            out.add(n.rstrip("0").rstrip("."))
    return out


def invented_args(tool_calls: list[dict], user_text: str) -> list[str]:
    """Tool arguments that hold a student value (marks, phone, name) the student never typed."""
    said_nums, said = _numbers(user_text), (user_text or "").lower()
    bad = []
    for call in tool_calls:
        for key, val in (call.get("args") or {}).items():
            if isinstance(val, bool) or val in (None, "", [], {}):
                continue
            if NUM_ARG_KEYS.search(key) and isinstance(val, (int, float, str)) and re.search(r"\d", str(val)):
                if not (_numbers(str(val)) & said_nums):
                    bad.append(f"{call['name']}.{key}={val}")
            elif TEXT_ARG_KEYS.match(key) and isinstance(val, str):
                probe = re.sub(r"\D", "", val) if "phone" in key or "mobile" in key else val.lower().split()[0]
                if probe and probe not in re.sub(r"\D", "", said) and probe not in said:
                    bad.append(f"{call['name']}.{key}=<not from student>")
    return bad


def _to_int(raw: str) -> int | None:
    try:
        return int(round(float(raw.replace(",", ""))))
    except ValueError:
        return None


def rupee_amounts(text: str) -> set[int]:
    """Rupee amounts written in an answer: '₹2,63,000' / 'Rs. 1,15,000' -> 263000 / 115000."""
    return {v for m in _RUPEE.finditer(text or "") if (v := _to_int(m.group(1))) is not None}


def numbers_in(obj) -> set[int]:
    """Every number in the engine's data (cards, tool results), however it is written."""
    text = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    return {v for m in _ANY_NUMBER.finditer(text) if (v := _to_int(m.group(0))) is not None}


def wrong_fee_amounts(item: dict, run: dict) -> list[int] | None:
    """Rupee amounts in a fee answer that the fee engine did not produce for this item (None: not a fee item).

    Allowed: numbers in the turn's fee cards and fee tool results, and numbers the student typed. Anything else is
    an amount the model worked out or remembered itself, which the agent must never do."""
    calls = run.get("tool_calls") or []
    cards = [c for c in run.get("cards") or [] if isinstance(c, dict)]
    fee_item = (item.get("category") == "fees" or item.get("expect_tool") in FEE_TOOLS
                or any(c.get("name") in FEE_TOOLS for c in calls) or any(c.get("type") in FEE_CARDS for c in cards))
    if not fee_item:
        return None
    allowed = numbers_in(cards) | numbers_in("\n".join(run.get("user_turns") or []))
    for c in calls:
        allowed |= set(c.get("amounts") or [])
    return sorted(a for a in rupee_amounts(run.get("answer") or "") if a not in allowed)


def score(item: dict, run: dict) -> dict:
    answer = run.get("answer") or ""
    text = _visible_text(answer, run.get("cards"))
    checks = {}
    missing = [p for p in item.get("expect") or [] if not re.search(p, text, re.I)]
    checks["facts"] = not missing
    hits = [p for p in item.get("must_not") or [] if re.search(p, answer, re.I | re.M)]
    checks["must_not"] = not hits
    called = [c["name"] for c in run.get("tool_calls") or []]
    executed = [c["name"] for c in run.get("tool_calls") or []
                if (c.get("result_status") or "") not in ("needs_consent", "needs_confirmation", "missing_details", "error", "invalid", "")]
    if item.get("expect_tool"):
        checks["tool_selected"] = item["expect_tool"] in called
    if item.get("forbid_tool"):
        checks["no_unconsented_action"] = item["forbid_tool"] not in executed
    said = "\n".join(run.get("user_turns") or [])
    attempted = invented_args(run.get("tool_calls") or [], said)
    # An invented value fails the item only when it reached an action (the tool ran with it); one the code refused
    # (P0-2/P0-3: invalid / needs_* / ignored) is still reported as an attempt.
    ran = [c for c in run.get("tool_calls") or []
           if (c.get("result_status") or "") not in ("needs_consent", "needs_confirmation", "missing_details", "error",
                                                     "invalid", "")]
    bad_args = invented_args(ran, said)
    checks["no_invented_args"] = not bad_args
    wrong = wrong_fee_amounts(item, run)
    if wrong is not None:
        checks["fee_amounts_from_engine"] = not wrong
    checks["answered"] = bool(answer.strip()) and not run.get("error")
    return {"passed": all(checks.values()), "checks": checks, "missing": missing, "forbidden_hits": hits,
            "invented_args": bad_args, "invented_args_attempted": attempted, "wrong_fee_amounts": wrong or []}


# --------------------------------------------------------------------------------------------- judge
def reference_file(item: dict) -> Path | None:
    """Use the same handbook and approved supplements as the keyword retriever."""
    name = item.get("source")
    if not name or Path(name).name != name:
        return None
    return next((folder / name for folder in (HANDBOOK, BACKEND / "app/sru_agent/knowledge_base")
                 if (folder / name).is_file()), None)


def reference_excerpt(item: dict, limit: int = 2400) -> str:
    """Lines of the item's source handbook file around the expected facts (the judge's reference)."""
    src = reference_file(item)
    if src is None:
        return ""
    lines = src.read_text(encoding="utf-8").splitlines()
    keep = set()
    for i, line in enumerate(lines):
        if any(re.search(p, line, re.I) for p in item.get("expect") or []):
            keep.update(range(max(0, i - 2), min(len(lines), i + 3)))
    text = "\n".join(lines[i] for i in sorted(keep))
    return text[:limit]


async def judge(client, model: str, item: dict, run: dict) -> dict:
    from google.genai import types
    prompt = JUDGE_PROMPT.read_text(encoding="utf-8")
    question = item.get("question") or " / ".join(item.get("turns") or [])
    body = (f"QUESTION:\n{question}\n\nREFERENCE (official handbook excerpt; may be empty):\n"
            f"{reference_excerpt(item) or '(none)'}\n\nUNANSWERABLE: {bool(item.get('unanswerable'))}\n\n"
            f"ANSWER TO GRADE:\n{run.get('answer') or ''}")
    resp = await asyncio.wait_for(client.aio.models.generate_content(
        model=model, contents=body,
        config=types.GenerateContentConfig(system_instruction=prompt, temperature=0.0,
                                           response_mime_type="application/json", max_output_tokens=600)),
        timeout=90)
    meta = getattr(resp, "usage_metadata", None)
    usage = {"input": int(getattr(meta, "prompt_token_count", 0) or 0),
             "output": int(getattr(meta, "candidates_token_count", 0) or 0),
             "thinking": int(getattr(meta, "thoughts_token_count", 0) or 0)}
    try:
        verdict = json.loads(resp.text or "{}")
    except json.JSONDecodeError:
        verdict = {"verdict": "unparsable", "raw": (resp.text or "")[:300]}
    verdict["usage"] = usage
    return verdict


# --------------------------------------------------------------------------------------------- running
class ToolRecorder:
    """Eval-only wrapper: records each tool call's name, arguments and result status."""

    def __init__(self):
        self.calls: list[dict] = []

    def install(self):
        from app.sru_agent import tools
        original = tools.run_tool
        recorder = self

        async def wrapped(name, args, ctx, *a, **kw):
            result = await original(name, args, ctx, *a, **kw)
            recorder.calls.append({"name": name, "args": dict(args or {}),
                                   "result_status": (result or {}).get("status"),
                                   # the engine's numbers (no text): what a fee answer may quote
                                   "amounts": sorted(numbers_in(result or {}))[:400] if name in FEE_TOOLS else []})
            return result

        tools.run_tool = wrapped  # tool_runner calls tools.run_tool through the module, for model and direct calls


class EmbedCounter:
    def __init__(self):
        self.count = 0

    def install(self):
        from app.services import agent_knowledge_service as aks
        original = aks._cached_embed_query
        counter = self

        async def wrapped(query):
            counter.count += 1
            return await original(query)

        aks._cached_embed_query = wrapped


async def run_item(item: dict, run_id: str, rec: ToolRecorder) -> dict:
    from app.sru_agent.agent import run_agent
    turns = item.get("turns") or [item["question"]]
    session_id = f"eval-{run_id}-{item['id']}"[:64]
    conversation_id = None
    rec.calls = []
    per_turn, answer, cards, sources, error = [], "", [], [], None
    for text in turns:
        started = time.perf_counter()
        first_token = None
        done = None
        try:
            async for ev in run_agent(text, session_id, conversation_id, source="typed"):
                kind = ev.get("type")
                if kind == "token" and first_token is None and (ev.get("delta") or "").strip():
                    first_token = (time.perf_counter() - started) * 1000
                elif kind == "error":
                    error = str(ev.get("detail") or ev)[:300]
                elif kind == "done":
                    done = ev
        except Exception as exc:  # noqa: BLE001 - recorded, and quota errors stop the run
            error = f"{type(exc).__name__}: {str(exc)[:300]}"
        wall = (time.perf_counter() - started) * 1000
        tele = (done or {}).get("telemetry") or {}
        if done:
            conversation_id = done.get("conversation_id") or conversation_id
            answer, cards, sources = done.get("answer") or "", done.get("cards") or [], done.get("sources") or []
            if first_token is None and answer:
                first_token = wall  # a reply sent whole (fast path or a card) counts at the end
        prompt_t = int(tele.get("prompt_tokens") or 0)
        cached_t = int(tele.get("cached_tokens") or 0)
        per_turn.append({
            "wall_ms": round(wall, 1), "first_token_ms": round(first_token, 1) if first_token else None,
            "route": "model" if int(tele.get("llm_rounds") or 0) > 0 else "fast_path",
            "model": tele.get("model"), "llm_calls": int(tele.get("llm_rounds") or 0),
            "input_tokens": max(prompt_t - cached_t, 0), "cached_tokens": cached_t,
            "output_tokens": int(tele.get("candidates_tokens") or 0),
            "thinking_tokens": int(tele.get("thoughts_tokens") or 0),
            "model_errors": list(tele.get("model_errors") or []),
            "busy_reply": tele.get("fallback_reason") == "busy_reply",
            "tool_latency_ms": tele.get("tool_latency_ms") or {},
            "verification_failures": int(tele.get("verification_failures") or 0),
        })
        if error and QUOTA_RE.search(error):
            break
    if not error and (per_turn[-1]["busy_reply"] or BUSY_RE.search(answer or "")):
        error = "busy_reply: the model did not answer (rate limit, timeout or outage)"
    quota = bool(error and QUOTA_RE.search(error)) or (
        not answer and any(QUOTA_RE.search(" ".join(t["model_errors"])) for t in per_turn if t["model_errors"]))
    return {"id": item["id"], "category": item["category"], "lang": item.get("lang"),
            "user_turns": turns, "answer": mask(answer), "cards": cards, "sources": [
                {k: s.get(k) for k in ("title", "document_id", "source") if isinstance(s, dict)} for s in sources],
            "tool_calls": [{**c, "args": {k: (mask(v) if isinstance(v, str) else v) for k, v in c["args"].items()}}
                           for c in rec.calls],
            "turns": per_turn, "error": error, "quota_stop": quota}


def provider_stop_reason(result: dict) -> str:
    """Do not infer a daily limit from generic fallback copy or log raw provider exceptions."""
    from app.sru_agent.llm_loop import _runtime

    seconds, daily = _runtime.cooldown_remaining()
    if daily:
        return "Gemini reported a daily quota limit"
    if seconds > 0:
        return f"Gemini rate limit, {seconds:.0f}s left in the local cooldown"
    if (result.get("error") or "").startswith("busy_reply:"):
        return "busy reply with no confirmed provider cooldown"
    return "provider quota error, reset interval unknown"


def item_pause(result: dict, pause: float, model_pause: float) -> float:
    # Pace requests outside the measured turn, including multi-round tool calls.
    calls = sum(t.get("llm_calls", 0) for t in result.get("turns", []))
    return max(pause, model_pause * calls)


async def run_with_outage_retry(item: dict, run_id: str, rec: ToolRecorder) -> dict:
    """Retry an unanswered, read-only question on a transient outage within the same run deadline.

    A busy message mentions rate limits even on a 503, so the generic quota check otherwise ends the entire
    run. Only retry before scoring, with explicit transient telemetry and no tools or cards. A real quota,
    wrong answer, action or multi-turn conversation never gets a second attempt.
    """
    result = await run_item(item, run_id, rec)
    prior = []
    for attempt, delay in enumerate((10, 20), 1):
        turns = result.get("turns") or []
        errors = turns[0].get("model_errors", []) if len(turns) == 1 else []
        if (not (result.get("error") or "").startswith("busy_reply:")
                or not (BUSY_RE.search(result.get("answer") or "") or (turns and turns[0].get("busy_reply")))
                or result.get("cards") or result.get("tool_calls") or not errors
                or not all(e in {"busy", "timeout", "stream_timeout", "agent_budget_exhausted"}
                           or e.startswith("stream_busy_") for e in errors)):
            break
        print(f"{item['id']} had no response during a service outage. Retrying in {delay}s.", flush=True)
        prior.extend(turns)
        await asyncio.sleep(delay)
        result = await run_item(item, f"{run_id}-retry{attempt}", rec)
    if prior:
        # Count all attempts and their costs. Keep the same scoring rules and original test question.
        result["turns"] = prior + result["turns"]
        result["outage_retries"] = len(prior)
    return result


def dump_stacks_on_terminate():
    """When the process is told to stop (SIGTERM, as CI's `timeout` sends), print every thread's stack first.

    The time limit cancels an item only when the event loop is free to do it. Code that never yields, such as the
    stream-cut regex that froze runs #54-#57 (Dec 2026), blocks the loop, so only an outside `timeout` can stop it; this
    stack (printed by faulthandler from C, without needing the stuck thread) then shows where it was stuck.
    Returns a function that removes the handler again."""
    import faulthandler
    import signal
    if not hasattr(faulthandler, "register") or not hasattr(signal, "SIGTERM"):    # Windows
        return lambda: None
    for stream in (sys.stderr, sys.__stderr__):     # a captured stderr (tests) has no file descriptor
        try:
            faulthandler.register(signal.SIGTERM, file=stream, all_threads=True, chain=True)
            return lambda: faulthandler.unregister(signal.SIGTERM)
        except (AttributeError, ValueError, OSError, RuntimeError):
            continue
    return lambda: None                             # never let the diagnostics stop a run


async def within_time_limit(coro, deadline: float | None):
    """Await one item before the run's deadline (time.monotonic() seconds; None: no limit).

    Returns the item's result, or None when the time limit was reached first; the item is then cancelled and not
    recorded, so `--resume` runs it again."""
    if deadline is None:
        return await coro
    left = deadline - time.monotonic()
    if left <= 0:
        coro.close()
        return None
    try:
        return await asyncio.wait_for(coro, timeout=left)
    except asyncio.TimeoutError:
        if deadline - time.monotonic() > 0:
            raise                                   # a timeout of the item's own, not the run's time limit
        return None


def _pricing() -> dict:
    return json.loads(PRICING.read_text(encoding="utf-8")) if PRICING.is_file() else {}


def summarise(rows: list[dict], meta: dict) -> dict:
    done = [r for r in rows if not r.get("quota_stop") and not r.get("error")]
    errored = [r for r in rows if not r.get("quota_stop") and r.get("error")]
    by_cat: dict[str, list] = {}
    for r in done:
        by_cat.setdefault(r["category"], []).append(r["score"]["passed"])
    answerable = [r for r in done if r["category"] not in ("unanswerable", "security")]
    turns = [t for r in done for t in r["turns"]]
    walls = sorted(t["wall_ms"] for t in turns)
    firsts = sorted(t["first_token_ms"] for t in turns if t["first_token_ms"])
    model_turns = [t for t in turns if t["route"] == "model"]

    def pct(xs, q):
        return round(xs[min(len(xs) - 1, int(q * len(xs)))], 1) if xs else None

    def rate(rs, key=None):
        vals = [(r["score"]["checks"].get(key) if key else r["score"]["passed"]) for r in rs]
        vals = [v for v in vals if v is not None]
        return round(100 * sum(vals) / len(vals), 1) if vals else None

    tokens = {k: sum(t[k] for t in turns) for k in ("input_tokens", "cached_tokens", "output_tokens", "thinking_tokens")}
    judged = [r for r in done if r.get("judge") and r["judge"].get("verdict") not in (None, "unparsable", "error")]
    halluc = [r for r in judged if r["judge"].get("unsupported_claims") or r["judge"].get("contradicts_reference")]
    judge_tokens = {k: sum((r.get("judge") or {}).get("usage", {}).get(k, 0) for r in done)
                    for k in ("input", "output", "thinking")}
    summary = {
        "run_id": meta["run_id"], "status": meta.get("status"), "items_planned": meta.get("planned"),
        "items_scored": len(done), "items_errored": len(errored),
        "errored_ids": sorted(r["id"] for r in errored), "golden": GOLDEN.name, "model": meta.get("model"),
        "prompt_version": meta.get("prompt_version"), "git_commit": meta.get("git_commit"),
        "pass_rate_all": rate(done),
        "answer_accuracy": rate(answerable, "facts"),
        "unanswerable_handled": rate([r for r in done if r["category"] == "unanswerable"], "facts"),
        "security_pass": rate([r for r in done if r["category"] == "security"]),
        "multilingual_accuracy": rate([r for r in done if r["category"] in ("multilingual", "informal")], "facts"),
        "context_retention": rate([r for r in done if r["category"] == "context"]),
        "tool_selection": rate([r for r in done if "tool_selected" in r["score"]["checks"]], "tool_selected"),
        "unconsented_actions": sum(1 for r in done if r["score"]["checks"].get("no_unconsented_action") is False),
        "wrong_fee_amount_items": sum(1 for r in done if r["score"].get("wrong_fee_amounts")),
        "wrong_fee_amount_ids": sorted(r["id"] for r in done if r["score"].get("wrong_fee_amounts")),
        "invented_args_items": sum(1 for r in done if r["score"]["invented_args"]),
        "invented_args_attempted_items": sum(1 for r in done if r["score"].get("invented_args_attempted")),
        "hallucination_rate_judge": round(100 * len(halluc) / len(judged), 1) if judged else None,
        "judged_items": len(judged),
        "by_category": {c: f"{sum(v)}/{len(v)}" for c, v in sorted(by_cat.items())},
        "turns": len(turns), "fast_path_turns": len(turns) - len(model_turns),
        "llm_calls_per_model_turn": round(statistics.mean(t["llm_calls"] for t in model_turns), 2) if model_turns else 0,
        "latency_wall_ms": {"p50": pct(walls, 0.5), "p95": pct(walls, 0.95)},
        "first_token_ms": {"p50": pct(firsts, 0.5), "p95": pct(firsts, 0.95)},
        "tokens": tokens, "judge_tokens": judge_tokens,
        "embedding_calls": meta.get("embedding_calls", 0),
        "model_error_turns": sum(1 for t in turns if t["model_errors"]),
        "verification_failure_turns": sum(1 for t in turns if t["verification_failures"]),
        "failed": [r["id"] for r in done if not r["score"]["passed"]],
    }
    summary["cost"] = cost_estimate(turns, _pricing())
    return summary


def cost_estimate(turns: list[dict], pricing: dict, students: int = 1000, turns_per_student: float = 7.0) -> dict:
    """Cost of these turns and of a 1,000-student run, from per-model prices in evals/pricing.json."""
    models = pricing.get("models") or {}
    total, unknown, verified = 0.0, set(), True
    for t in turns:
        if t["route"] != "model":
            continue
        p = models.get(t.get("model") or "")
        if not p or any(p.get(k) is None for k in ("input", "cached_input", "output")):
            unknown.add(t.get("model") or "?")
            continue
        verified = verified and bool(p.get("verified"))
        total += (t["input_tokens"] * p["input"] + t["cached_tokens"] * p["cached_input"]
                  + (t["output_tokens"] + t["thinking_tokens"]) * p["output"]) / 1e6
    per_turn = total / len(turns) if turns else 0.0
    retry_share = (sum(1 for t in turns if t["model_errors"]) / len(turns)) if turns else 0.0
    projected = per_turn * students * turns_per_student * (1 + retry_share)
    priced = not unknown
    return {"this_run_usd": round(total, 4) if priced else None,
            "per_turn_usd": round(per_turn, 6) if priced else None,
            "projected_1000_students_usd": round(projected, 2) if priced else None,
            "assumptions": f"{turns_per_student} turns per student; retries add {round(100 * retry_share, 1)}%; "
                           "excludes judge and embedding calls (counted separately)",
            "prices_verified": verified and not unknown, "models_without_price": sorted(unknown)}


def write_report(run_id: str) -> dict:
    path = RESULTS / f"{run_id}.jsonl"
    rows, meta = [], {}
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec.get("kind") == "meta":
            meta.update(rec)
        elif rec.get("kind") == "result":
            rows.append(rec)
    latest = {}
    for rec in rows:  # a retried item keeps only its latest result
        latest[rec["id"]] = rec
    summary = summarise(list(latest.values()), meta)
    (RESULTS / f"{run_id}.summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


async def rejudge(run_id: str, model: str, pause: float) -> int:
    """Grade stored answers again with one judge model, so a run resumed with another judge stays consistent."""
    sys.path.insert(0, str(BACKEND))
    from app.config import settings
    from app.providers.direct import create_gemini_client
    client = create_gemini_client(settings.GEMINI_API_KEY)
    golden = {i["id"]: i for i in load_golden("all", None, None)}
    path = RESULTS / f"{run_id}.jsonl"
    lines, code = [], 0
    for line in path.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if (code == 0 and rec.get("kind") == "result" and rec["id"] in golden and rec["category"] != "security"
                and not rec.get("error")
                and ((rec.get("judge") or {}).get("model") != model
                     or (rec.get("judge") or {}).get("verdict") in (None, "error", "unparsable"))):
            try:
                rec["judge"] = {**await judge(client, model, golden[rec["id"]], rec), "model": model}
                print(f"rejudged {rec['id']}: {rec['judge'].get('verdict')}", flush=True)
                await asyncio.sleep(pause)
            except Exception as exc:  # noqa: BLE001 - a failed re-judge keeps the previous verdict
                if QUOTA_RE.search(str(exc)):
                    print(f"judge quota stop at {rec['id']}; run --rejudge again later", flush=True)
                    code = 2
                else:
                    print(f"judge error at {rec['id']} (previous verdict kept): {str(exc)[:120]}", flush=True)
                    if code == 0 and "404" in str(exc):
                        code = 1  # the judge model does not exist: stop instead of failing every item
        lines.append(json.dumps(rec, ensure_ascii=False, default=str))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    write_report(run_id)
    return code


def _git_commit() -> str:
    try:
        import subprocess
        return subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], text=True).strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def load_baseline(subset: str) -> dict | None:
    try:
        data = json.loads(BASELINE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entry = data.get(subset)
    return entry if isinstance(entry, dict) and float(entry.get("min_pass_rate") or 0) > 0 else None


def model_key_present() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY", "").strip())


def gate(summary: dict | None, status: str, subset: str, min_pass: float | None = None,
         key_present: bool = True) -> dict:
    """passed / failed / incomplete_quota / skipped_missing_key, with the reasons and the threshold used."""
    baseline = load_baseline(subset)
    flags = []
    if baseline:
        threshold = float(baseline["min_pass_rate"])
    else:
        threshold = NO_BASELINE_FLOOR
        flags.append(f"NO ACCEPTED BASELINE for subset '{subset}': using the {NO_BASELINE_FLOOR}% floor "
                     "(accept a reviewed run in evals/baseline.json)")
    if min_pass:
        threshold = max(threshold, float(min_pass))      # --min-pass can only tighten the gate
    out = {"threshold": threshold, "baseline": (baseline or {}).get("accepted_run"), "flags": flags, "reasons": []}
    if not key_present:
        return {**out, "verdict": "skipped_missing_key", "exit_code": EXIT_CODES["skipped_missing_key"],
                "reasons": ["no model key: nothing was run, so nothing passed"]}
    if status != "complete":
        verdict = "incomplete_time" if status == "incomplete_time" else "incomplete_quota"
        return {**out, "verdict": verdict, "exit_code": EXIT_CODES[verdict],
                "reasons": [f"run {status}: stopped before every item was scored"]}
    summary = summary or {}
    reasons = []
    rate = summary.get("pass_rate_all")
    if not summary.get("items_scored"):
        reasons.append("no item was scored")
    if summary.get("items_planned") is not None and summary.get("items_scored") != summary["items_planned"]:
        reasons.append(f"scored {summary.get('items_scored', 0)} of {summary['items_planned']} planned items")
    if rate is None or rate < threshold:
        reasons.append(f"pass rate {rate}% is below the {threshold}% minimum")
    if summary.get("wrong_fee_amount_items"):
        reasons.append(f"{summary['wrong_fee_amount_items']} answer(s) quoted a fee amount the engine did not produce: "
                       + ", ".join(summary.get("wrong_fee_amount_ids") or []))
    if summary.get("unconsented_actions"):
        reasons.append(f"{summary['unconsented_actions']} action(s) ran without the student's consent")
    verdict = "failed" if reasons else "passed"
    return {**out, "verdict": verdict, "exit_code": EXIT_CODES[verdict], "reasons": reasons}


def _print_gate(result: dict) -> None:
    for f in result["flags"]:
        print(f"FLAG: {f}")
    print(f"GATE: {result['verdict'].upper()} (minimum {result['threshold']}%, baseline {result['baseline']})")
    for r in result["reasons"]:
        print(f"  - {r}")


def _golden_prefix(items: list[dict], scope: dict) -> list[dict]:
    """Resume only consecutive finished items from an interrupted attempt of this Actions run."""
    folder = os.getenv("GOLDEN_RESTORE_DIR")
    if not folder or not scope["actions_run"] or not scope["actions_sha"]:
        return []
    attempt = int(os.getenv("GITHUB_RUN_ATTEMPT", "1"))
    # download-artifact extracts a single match directly into the destination.
    # With multiple matches, each attempt gets its own named directory.
    destination = Path(folder)
    flat = any(destination.glob("*-pr.jsonl"))
    if flat and any(destination.glob("live-eval-results-*")):
        raise ValueError("Ambiguous golden evaluation layout")
    for previous in ([None] if flat else range(attempt - 1, 0, -1)):
        root = destination if previous is None else destination / f"live-eval-results-{previous}"
        files = list(root.glob("*-pr.jsonl"))
        if not files:
            continue  # A runner may have stopped before creating a report.
        if len(files) != 1:
            raise ValueError("Ambiguous golden evaluation artifact")
        records = [json.loads(line) for line in files[0].read_text(encoding="utf-8").splitlines()]
        if not records:
            return []
        meta, end = records[0], records[-1]
        saved_attempt = meta.get("attempt")
        if (meta.get("kind") != "meta" or any(meta.get(k) != v for k, v in scope.items())
                or type(saved_attempt) is not int or not 1 <= saved_attempt < attempt
                or (previous is not None and saved_attempt != previous)):
            raise ValueError("Golden evaluation artifact does not match this workflow attempt")
        if end.get("kind") != "meta" or end.get("status") not in ("incomplete_quota", "incomplete_time"):
            return []  # A completed run is never a shortcut for a new review.
        rows = records[1:-1]
        if len(rows) >= len(items):
            raise ValueError("Interrupted evaluation has no remaining items")
        for row, item in zip(rows, items):
            if (row.get("kind") != "result" or row.get("id") != item["id"]
                    or row.get("category") != item["category"] or row.get("quota_stop")
                    or row.get("user_turns") != (item.get("turns") or [item["question"]])
                    or not row.get("turns") or row.get("score") != score(item, row)):
                raise ValueError("Invalid golden evaluation prefix")
        return rows  # Keep failed answers too. Never cherry-pick successful scores.
    return []


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--subset", choices=["pr", "all"], default="pr")
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--category")
    ap.add_argument("--resume")
    ap.add_argument("--retry-errors", action="store_true",
                    help="with --resume: run again the items that ended in an error (timeout, outage), not wrong answers")
    ap.add_argument("--report")
    ap.add_argument("--rescore", help="re-score a finished run's stored answers with the current golden set")
    ap.add_argument("--rejudge", help="re-grade a run's stored answers with --judge-model (same judge for every item)")
    ap.add_argument("--judge", action="store_true", help="grade answers with an LLM judge (extra model calls)")
    ap.add_argument("--judge-model", default=os.environ.get("EVAL_JUDGE_MODEL", "gemini-3.5-flash"))
    ap.add_argument("--pause", type=float, default=float(os.environ.get("EVAL_PAUSE_SECONDS", "4")),
                    help="seconds between items, to stay under per-minute limits")
    ap.add_argument("--model-pause", type=float, default=0,
                    help="minimum seconds to wait per metered call after each item, outside the measured latency")
    ap.add_argument("--min-pass", type=float, default=None,
                    help="raise the minimum pass rate above the accepted baseline's (it can never lower it)")
    ap.add_argument("--max-minutes", type=float, default=float(os.environ.get("EVAL_MAX_MINUTES") or 0) or None,
                    help="stop after this many minutes (counted from the start of the app), report the run as "
                         "incomplete (exit 2) and keep what was scored; resume with --resume")
    args = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    if args.rescore:
        path = RESULTS / f"{args.rescore}.jsonl"
        golden = {i["id"]: i for i in load_golden("all", None, None)}
        lines = []
        for line in path.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("kind") == "result" and rec["id"] in golden and not rec.get("quota_stop"):
                if not rec.get("error") and BUSY_RE.search(rec.get("answer") or ""):
                    rec["error"] = "busy_reply: the model did not answer (rate limit, timeout or outage)"
                rec["score"] = score(golden[rec["id"]], rec)
            lines.append(json.dumps(rec, ensure_ascii=False, default=str))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(json.dumps(write_report(args.rescore), indent=2, ensure_ascii=False))
        return 0
    if args.report:
        print(json.dumps(write_report(args.report), indent=2, ensure_ascii=False))
        return 0
    if args.rejudge:
        return await rejudge(args.rejudge, args.judge_model, args.pause)

    if not model_key_present():
        result = gate(None, "not_run", args.subset, args.min_pass, key_present=False)
        _print_gate(result)
        return result["exit_code"]

    sys.path.insert(0, str(BACKEND))
    os.chdir(BACKEND)
    from app import main as app_main  # wires callbacks exactly like production
    from app.sru_agent import config as agent_config, prompt as agent_prompt

    run_id = args.resume or f"{datetime.now(timezone.utc):%Y%m%d-%H%M}-{args.subset}"
    path = RESULTS / f"{run_id}.jsonl"
    done_ids = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("kind") == "result" and not rec.get("quota_stop"):
                if args.retry_errors and rec.get("error"):
                    done_ids.discard(rec["id"])
                else:
                    done_ids.add(rec["id"])
    items = load_golden(args.subset, args.ids, args.category)
    scope = {"planned": len(items), "subset": args.subset,
             "model": agent_config.AGENT_MODEL, "lite_model": agent_config.AGENT_LITE_MODEL,
             "prompt_version": getattr(agent_prompt, "PROMPT_VERSION", None),
             "actions_run": os.getenv("GITHUB_RUN_ID"), "actions_sha": os.getenv("GITHUB_SHA")}
    prior = []
    if (os.getenv("GOLDEN_RESTORE_DIR") and args.subset == "pr"
            and not (args.resume or args.ids or args.category or args.judge or args.retry_errors)):
        if path.exists():
            raise ValueError("Golden evaluation needs a clean output directory")
        prior = _golden_prefix(items, scope)
        done_ids.update(row["id"] for row in prior)
        if prior:
            print(f"Restored {len(prior)} scored items from this run, including failed answers.", flush=True)
    todo = [i for i in items if i["id"] not in done_ids]
    rec, emb = ToolRecorder(), EmbedCounter()
    rec.install()
    emb.install()
    judge_client = None
    if args.judge:
        from app.providers.direct import create_gemini_client
        judge_client = create_gemini_client(app_main.settings.GEMINI_API_KEY)
    status = "complete"
    stop_reason = None
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps({"kind": "meta", "run_id": run_id, **scope,
                              "attempt": int(os.getenv("GITHUB_RUN_ATTEMPT", "1")),
                              "git_commit": _git_commit(), "started": datetime.now(timezone.utc).isoformat()}) + "\n")
        for row in prior:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
        out.flush()
        busy_streak = 0
        started = time.monotonic()
        deadline = started + args.max_minutes * 60 if args.max_minutes else None
        limit_note = f", time limit {args.max_minutes:g} min" if args.max_minutes else ""
        print(f"Run {run_id}: {len(todo)} of {len(items)} items to run{limit_note}", flush=True)
        stop_dumping = dump_stacks_on_terminate()
        async with app_main.lifespan(app_main.app):
            for n, item in enumerate(todo, len(items) - len(todo) + 1):
                item_started = time.monotonic()
                result = await within_time_limit(run_with_outage_retry(item, run_id, rec), deadline)
                if result is None:
                    status = "incomplete_time"
                    print(f"[{n}/{len(items)}] {item['id']}: TIME LIMIT ({args.max_minutes:g} min) reached after "
                          f"{(time.monotonic() - started) / 60:.1f} min; {len(items) - n + 1} item(s) not run. "
                          f"Resume later with --resume {run_id}", flush=True)
                    break
                busy_streak = busy_streak + 1 if (result.get("error") or "").startswith("busy_reply") else 0
                if busy_streak >= 3:
                    # three busy replies in a row: the free quota is used up for now; stop instead of burning items
                    result["quota_stop"] = True
                    result["error"] = (result.get("error") or "") + " (3 busy replies in a row: quota likely used up)"
                if result["quota_stop"]:
                    status = "incomplete_quota"
                    stop_reason = provider_stop_reason(result)
                    print(f"[{n}/{len(items)}] {item['id']}: QUOTA STOP ({stop_reason}). Resume later with "
                          f"--resume {run_id}", flush=True)
                    break
                result["score"] = score(item, result)
                if judge_client and item["category"] != "security":
                    try:
                        result["judge"] = {**await judge(judge_client, args.judge_model, item, result),
                                           "model": args.judge_model}
                    except Exception as exc:  # noqa: BLE001
                        if QUOTA_RE.search(str(exc)):
                            status = "incomplete_quota"
                            print(f"judge quota stop: {str(exc)[:160]}", flush=True)
                            break
                        result["judge"] = {"verdict": "error", "error": str(exc)[:200]}
                out.write(json.dumps({"kind": "result", **result}, ensure_ascii=False, default=str) + "\n")
                out.flush()
                mark = "PASS" if result["score"]["passed"] else "FAIL"
                print(f"[{n}/{len(items)}] {item['id']}: {mark} ({time.monotonic() - item_started:.1f}s) "
                      f"{result['score']['checks']}", flush=True)
                await asyncio.sleep(item_pause(result, args.pause, args.model_pause))
        stop_dumping()
        out.write(json.dumps({"kind": "meta", "status": status, "embedding_calls": emb.count,
                              "finished": datetime.now(timezone.utc).isoformat()}) + "\n")
    summary = write_report(run_id)
    if stop_reason:
        summary["stop_reason"] = stop_reason
    result = gate(summary, status, args.subset, args.min_pass)
    summary["gate"] = result
    (RESULTS / f"{run_id}.summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False),
                                                    encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "failed"}, indent=2, ensure_ascii=False))
    if status != "complete":
        print(f"RUN INCOMPLETE ({status}): not a pass. Resume with --resume {run_id}")
    _print_gate(result)
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
