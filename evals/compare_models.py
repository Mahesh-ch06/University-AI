"""Compare the lighter and the standard Gemini model, each with minimal and with low reasoning, on the same questions.

Every question is asked once with each setting, in one run, so that time of day and service load are the same for all.
The reading step (understanding.py) is shared: its plan is kept for the question, so only the model that writes the
answer differs. A setting uses one model and never falls back to another.

Questions: golden questions that the lighter model answers today (LIGHT_GOLDEN) and golden/model_comparison.jsonl, whose
answers need two handbook rules together ("two-") or one rule applied to a given time or mark ("case-"). All are written for this test. Nobody's personal data is in them.

The automatic score finds missing facts only. Each answer is printed as one "ROW {json}" line, so that the answers can
be read without the name of the setting. A run stopped by quota or time is incomplete (exit 2); the order of the
questions and settings keeps the finished part balanced. Use throwaway loopback databases only.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import statistics
import sys
import time
from urllib.parse import urlsplit

from extended_chat import turn_pause, wait_for_capacity
from run_eval import BACKEND, EVALS, ToolRecorder, load_golden, run_item, score

HARDER = EVALS / "golden" / "model_comparison.jsonl"
LIGHT_GOLDEN = (
    "acad-honours acad-credits acad-branch acad-cgpa-pct acad-ograde adm-apply adm-concessions adm-email campus-bus "
    "phd-plagiarism phd-fellowship phd-coursework phd-publication ctx-vc-followup ctx-hostel-followup evt-count "
    "hostel-intime hostel-iron hostel-dining hostel-meals ml-typo-library ml-informal-wifi ml-hi-startups ml-te-intime "
    "ml-te-campus ml-te-meals ml-hi-package lab-farm lab-centres lib-delnet lib-books lib-ieee-remote plc-offers plc-cell "
    "plc-attempts rank-intl rank-faculty rank-icar rank-research unk-best-teacher unk-mech-2024 unk-warden-phone "
    "unk-convocation unk-refund unk-nri-quota").split()
SETTINGS = {"light": ("AGENT_LITE_MODEL", "MINIMAL"), "light+": ("AGENT_LITE_MODEL", "LOW"),
            "standard": ("AGENT_MODEL", "MINIMAL"), "standard+": ("AGENT_MODEL", "LOW")}


def questions() -> list[dict]:
    harder = [json.loads(line) for line in HARDER.read_text(encoding="utf-8").splitlines() if line.strip()]
    return harder + load_golden("all", LIGHT_GOLDEN, None)


def order(index: int, names: list[str]) -> list[str]:
    """Each setting is first, second, ... equally often: the first one also waits for the shared reading step."""
    return names[index % len(names):] + names[:index % len(names)]


def table(rows: list[dict], names: list[str]) -> list[str]:
    """Only questions that every setting answered are counted."""
    by_id: dict[str, dict[str, dict]] = {}
    for row in rows:
        by_id.setdefault(row["id"], {})[row["setting"]] = row
    full = [group for group in by_id.values() if set(group) == set(names) and not any(r["error"] for r in group.values())]
    lines = [f"{len(full)} questions answered with all {len(names)} settings"]
    for name in names:
        mine = [group[name] for group in full]
        if mine:
            lines.append(f"  {name:10} facts right {sum(r['passed'] for r in mine)}/{len(mine)}, whole answer: half within "
                         f"{statistics.median(r['seconds'] for r in mine):.1f} s, reasoning tokens "
                         f"{statistics.mean(r['thinking'] for r in mine):.0f}, words {statistics.mean(r['words'] for r in mine):.0f}")
    return lines


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Compare two Gemini models and two reasoning levels.")
    ap.add_argument("--ids", nargs="*", help="only these questions; \"case-\" stands for all that begin with it")
    ap.add_argument("--settings", nargs="*", choices=list(SETTINGS), default=list(SETTINGS))
    ap.add_argument("--model-pause", type=float, default=6, help="minimum seconds for each model call")
    ap.add_argument("--max-minutes", type=float, default=80)
    return ap.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    for service in ("DATABASE_URL", "REDIS_URL"):
        if urlsplit(os.getenv(service, "")).hostname not in {"localhost", "127.0.0.1", "::1"}:
            sys.exit("Use disposable loopback databases only")
    if not os.getenv("GEMINI_API_KEY"):
        sys.exit("Missing Gemini evaluation key")
    items = [item for item in questions() if not args.ids or item["id"].startswith(tuple(args.ids))]
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    from app import main
    from app.sru_agent import agent, config, llm_loop

    logging.disable(logging.CRITICAL)
    config.AGENT_ANSWER_CACHE_SECONDS = 0       # or the next setting would get the stored answer of the one before
    now: list[str] = [args.settings[0]]
    original_tier, original_reader, plans = llm_loop.select_model_tier, agent._understander, {}

    def tier(*a, **kw):
        _, _, usual = original_tier(*a, **kw)
        name, level = SETTINGS[now[0]]
        return [getattr(config, name)], level, usual

    def reader(client=None):
        call = original_reader(client)
        if call is None:
            return None

        async def shared(instructions, payload):
            if (instructions, payload) not in plans:
                plans[instructions, payload] = await call(instructions, payload)
            return plans[instructions, payload]
        return shared
    llm_loop.select_model_tier, agent._understander = tier, reader
    rec = ToolRecorder()
    rec.install()
    rows, stopped, deadline = [], None, time.monotonic() + args.max_minutes * 60
    started = str(int(time.time()))
    async with main.lifespan(main.app):
        for index, item in enumerate(items):
            for name in order(index, args.settings):
                for attempt in (1, 2):
                    if time.monotonic() >= deadline:
                        stopped = "time limit"
                    elif not await wait_for_capacity(llm_loop._runtime):
                        stopped = "daily quota"
                    if stopped:
                        break
                    now[0] = name
                    result = await run_item(item, f"{started}-{args.settings.index(name)}{attempt}", rec)
                    calls = sum(t["llm_calls"] for t in result["turns"])
                    await asyncio.sleep(turn_pause(calls, 2, args.model_pause))
                    if not result["error"]:
                        break
                    await asyncio.sleep(15)
                if stopped:
                    break
                graded = score(item, result)
                last = result["turns"][-1]
                rows.append(dict(id=item["id"], setting=name, passed=graded["passed"], missing=graded["missing"],
                                 forbidden=graded["forbidden_hits"], error=result["error"], model=last["model"],
                                 calls=calls, seconds=round(last["wall_ms"] / 1000, 1),
                                 first=round((last["first_token_ms"] or 0) / 1000, 1), thinking=last["thinking_tokens"],
                                 words=len(result["answer"].split()), answer=result["answer"]))
                print("ROW " + json.dumps(rows[-1], ensure_ascii=False), flush=True)
            if stopped:
                break
    print(f"\nRESULT {len(rows)}/{len(items) * len(args.settings)} answers" + (f", INCOMPLETE ({stopped})" if stopped else ""))
    print("\n".join(table(rows, args.settings)))
    return 2 if stopped else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run(parse_args())))
