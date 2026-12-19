"""Multilingual evaluation of SRU Buddy's language layer (docs/75). Development only.

    # offline: detection, explicit requests, conversation flows, speed (no model, no key)
    python evals/language/run_language_eval.py offline

    # live: the production model answers the same verified question in every language and script
    GEMINI_API_KEY=... python evals/language/run_language_eval.py live --max-calls 18 [--pairs te-Latn,hi-Deva]
                                                                      [--repeat 3] [--model gemini-3.5-flash-lite]

    # summary tables + the measured support status the app shows (backend/app/sru_agent/lingo/quality.json)
    python evals/language/run_language_eval.py summary --write-status

Live calls are resumable: every answer is appended to results/live_<model>.jsonl and skipped on the next run, so a
free-tier key (20 requests a day per model) can fill the table over several days. Each live case uses the real
system prompt (prompt.build_system_prompt) with the verified hostel fee passage and the reply-language line the app
would build for a student who chose that language and script in the language form. Checks are deterministic:
script compliance, language (where the detector can tell), the verified amount present, and no amount that is not in
the facts. Only measured results change a language's status; an unmeasured language keeps its default (scheduled
languages 'beta', regional ones 'limited'). All inputs are synthetic.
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
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
CATALOG = ROOT / "frontend" / "src" / "i18n" / "catalog"
QUALITY = ROOT / "backend" / "app" / "sru_agent" / "lingo" / "quality.json"
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("REDIS_URL", "")

from app.sru_agent.lingo import detect as ldetect  # noqa: E402
from app.sru_agent.lingo import instruct, normalize, quality, registry, requests  # noqa: E402
from app.sru_agent.lingo.resolve import resolve  # noqa: E402

CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))

# Thresholds for the status the app shows (per language and script, from live cases on the production model)
MIN_CASES_SUPPORTED = 3
THRESHOLDS = {"script": 1.0, "facts": 1.0, "language": 0.9}
LIMIT_BELOW = 0.67


# ---- offline -----------------------------------------------------------------------------------------------------
def _catalog_texts() -> list[tuple[str, str, str]]:
    """(text, language, script) from the generated UI catalogues: sentences of 4+ words only (machine-written)."""
    out = []
    for path in sorted(CATALOG.glob("*.json")):
        code, script = path.stem.split("-")
        if code == "en":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for key, text in data.items():
            if key.startswith("_") or not isinstance(text, str):
                continue
            clean = re.sub(r"\{\w+\}|\*\*|[\U0001F300-\U0001FAFF]", " ", text)
            if len(clean.split()) >= 4:
                out.append((clean, code, script))
    return out


def offline() -> dict:
    per = defaultdict(lambda: {"n": 0, "language_ok": 0, "script_ok": 0, "undetected": 0, "confident_wrong": 0})
    rows = []

    def score(text, lang, script, origin):
        det = ldetect.detect(text)
        key = f"{lang}-{script}" if lang else "neutral"
        p = per[(origin, key)]
        p["n"] += 1
        if lang is None:
            ok = det.language is None
            p["language_ok"] += ok
            p["script_ok"] += ok
            if not ok and det.confident:
                p["confident_wrong"] += 1
            rows.append({"text": text, "expected": None, "got": det.language, "ok": ok})
            return
        lang_ok = det.language == lang
        p["language_ok"] += lang_ok
        p["script_ok"] += det.script == script
        if det.language is None:
            p["undetected"] += 1
        elif not lang_ok and det.confident:
            p["confident_wrong"] += 1
        if origin == "curated":
            rows.append({"text": text, "expected": lang, "got": det.language, "confidence": det.confidence,
                         "ok": lang_ok})

    for c in CASES["detection"]:
        score(c["text"], c.get("language"), c.get("script"), "curated")
    for text, lang, script in _catalog_texts():
        score(text, lang, script, "catalog")

    req_ok, req_rows = 0, []
    for c in CASES["requests"]:
        got = requests.parse(c["text"])
        if c.get("none"):
            ok = got is None
        else:
            ok = got is not None and got.language == c.get("language") and got.script == c.get("script") and \
                got.permanent == bool(c.get("permanent_expected", c.get("permanent", False)))
        req_ok += ok
        req_rows.append({"text": c["text"], "ok": ok, "got": None if got is None else
                         {"language": got.language, "script": got.script, "permanent": got.permanent}})

    flow_ok, flow_turns, flow_rows = 0, 0, []
    for flow in CASES["flows"]:
        profile, state = dict(flow.get("profile") or {}), {}
        for text, expected in flow["turns"]:
            res = resolve(text, profile, state)
            profile.update(res.profile_updates)
            state.update(res.state_updates)
            flow_turns += 1
            flow_ok += res.language == expected
            flow_rows.append({"flow": flow["name"], "text": text, "expected": expected, "got": res.language,
                              "script": res.script, "source": res.source, "ok": res.language == expected})

    # speed of the language layer (detection + resolution + request parsing) per message
    texts = [c["text"] for c in CASES["detection"]] + [c["text"] for c in CASES["requests"]]
    t0 = time.perf_counter()
    loops = 200
    for _ in range(loops):
        for t in texts:
            resolve(t, {"preferred_language": "te"}, {"active_conversation_language": "te"})
    per_message_us = (time.perf_counter() - t0) / (loops * len(texts)) * 1e6

    table = []
    for (origin, key), p in sorted(per.items()):
        table.append({"origin": origin, "pair": key, "n": p["n"],
                      "language_accuracy": round(p["language_ok"] / p["n"], 3),
                      "script_accuracy": round(p["script_ok"] / p["n"], 3),
                      "undetected": p["undetected"], "confident_wrong": p["confident_wrong"]})
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "detection": table,
        "curated_detection_accuracy": round(sum(r["ok"] for r in rows) / max(1, len(rows)), 3),
        "requests_accuracy": round(req_ok / len(CASES["requests"]), 3),
        "flows_accuracy": round(flow_ok / max(1, flow_turns), 3),
        "language_layer_us_per_message": round(per_message_us, 1),
        "curated_rows": rows, "request_rows": req_rows, "flow_rows": flow_rows,
    }
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "offline.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


# ---- live --------------------------------------------------------------------------------------------------------
def _facts() -> str:
    text = (ROOT / "backend/data/handbook/08_admissions_fees_scholarships_and_eligibility.md").read_text(encoding="utf-8")
    start = text.index("## 5. Hostel accommodation")
    end = text.index("\n## ", start + 5)
    return text[start:end].strip()


def _pairs(arg: str) -> list[str]:
    if arg:
        return [p.strip() for p in arg.split(",") if p.strip()]
    out = ["en-Latn"]
    for lang in registry.all_languages():
        if lang.is_english:
            continue
        out += [f"{lang.code}-Latn"] + [f"{lang.code}-{s}" for s in lang.scripts]
    return out


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _check(reply: str, code: str, script: str, facts: str) -> dict:
    expected_status = registry.script_status(code, script)
    target_lang, target_script = (code, script)
    if expected_status == registry.LIMITED:
        target_lang, target_script = "en", "Latn"   # limited: the app asks for English with one sentence about it
    rep = quality.report(reply, target_lang, target_script)
    digits = quality.western_digits(reply)
    amounts_ok = all(a in digits for a in CASES["expected_amounts"])
    invented = quality.facts_preserved(reply, facts)
    lang_ok = rep.get("language_ok")
    # the university's name is a fact too: "SR University" / "SRU" must not become "Sri University" in a script
    native_university = any(w in reply for w in normalize._CONCEPTS["university"])
    name_ok = not native_university or bool(re.search(r"\bSRU?\b|SR University", reply))
    passed = bool(rep["ok"]) and amounts_ok and not invented and lang_ok is not False and name_ok
    return {"target": f"{target_lang}-{target_script}", "script_ok": rep["ok"], "native_share": rep["native_share"],
            "language_ok": lang_ok, "amount_ok": amounts_ok, "invented_amounts": invented, "name_ok": name_ok,
            "pass": passed}


def live(model: str, pairs: list[str], repeat: int, max_calls: int) -> None:
    from google import genai
    from google.genai import types

    from app.sru_agent.prompt import build_system_prompt

    out_path = RESULTS / f"live_{model}.jsonl"
    RESULTS.mkdir(exist_ok=True)
    have = {(r["pair"], r["i"]) for r in _load(out_path)}
    from app.config import require_gemini_key
    client = genai.Client(api_key=require_gemini_key(os.environ.get("GEMINI_API_KEY", "")))
    facts = _facts()
    calls = 0
    for i in range(repeat):
        for pair in pairs:
            if (pair, i) in have:
                continue
            if calls >= max_calls:
                print(f"stopped at --max-calls {max_calls}")
                return
            code, script = pair.split("-")
            question = CASES["ask"].get(pair) or CASES["ask"]["en-Latn"]
            profile = {"preferred_language": code, "preferred_script": script, "auto_language_switch": False}
            res = resolve(question, profile, {})
            system = build_system_prompt(profile={}, handbook_passages=facts, reply_language=res)
            cfg = types.GenerateContentConfig(
                system_instruction=system, temperature=0.2, max_output_tokens=900,
                thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"))
            for attempt in range(3):
                t0 = time.perf_counter()
                try:
                    resp = client.models.generate_content(model=model, contents=question, config=cfg)
                    break
                except Exception as exc:   # free tier: wait as asked; a spent daily quota ends the run
                    msg = str(exc)
                    if "PerDay" in msg:
                        print(f"daily quota for {model} spent after {calls} calls; run again tomorrow to continue")
                        return
                    wait = re.search(r"retry in ([\d.]+)s", msg)
                    if attempt == 2:
                        print(f"{pair}: {type(exc).__name__} {msg[:160]}")
                        resp = None
                        break
                    time.sleep(min(70.0, float(wait.group(1)) + 1 if wait else 15))
            calls += 1
            if resp is None:
                continue
            latency = round((time.perf_counter() - t0) * 1000)
            reply = resp.text or ""
            usage = resp.usage_metadata
            row = {"model": model, "pair": pair, "i": i, "instruction_version": instruct.INSTRUCTION_VERSION,
                   "question": question, "reply": reply,
                   "resolved": res.as_dict(), "latency_ms": latency,
                   "prompt_tokens": getattr(usage, "prompt_token_count", None),
                   "output_tokens": getattr(usage, "candidates_token_count", None),
                   "at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **_check(reply, code, script, facts)}
            with out_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"{pair:9} #{i} {'PASS' if row['pass'] else 'FAIL'} script={row['script_ok']} "
                  f"lang={row['language_ok']} amount={row['amount_ok']} {latency} ms")


def live_localize(model: str, pairs: list[str]) -> None:
    """Fixed (code-written) texts through lingo.localize with the real lite model: validity and latency."""
    from google import genai
    from google.genai import types

    from app.sru_agent.lingo import localize

    english = json.loads((CATALOG / "en-Latn.json").read_text(encoding="utf-8"))
    texts = ["You're welcome. Ask me anything about SR University admissions.",
             "The application fee is ₹1,100 and the last date is 30 June 2027.",
             english["welcome.text"]]
    from app.config import require_gemini_key
    client = genai.Client(api_key=require_gemini_key(os.environ.get("GEMINI_API_KEY", "")))
    out_path = RESULTS / f"localize_{model}.jsonl"
    done = {r["pair"] for r in _load(out_path)}

    async def translate(prompt: str) -> str | None:
        resp = await client.aio.models.generate_content(
            model=model, contents=prompt, config=types.GenerateContentConfig(
                temperature=0.0, max_output_tokens=1200, response_mime_type="application/json",
                thinking_config=types.ThinkingConfig(thinking_level="MINIMAL")))
        return resp.text

    for pair in pairs:
        if pair in done:
            continue
        code, script = pair.split("-")
        localize.clear_cache()
        t0 = time.perf_counter()
        out = asyncio.run(localize.localize(texts, code, script, translate))
        latency = round((time.perf_counter() - t0) * 1000)
        changed = [o != t for o, t in zip(out, texts)]
        row = {"model": model, "pair": pair, "latency_ms": latency, "localised": sum(changed), "of": len(texts),
               "output": out, "script_ok": [quality.script_report(o, script)["ok"] for o in out],
               "amounts_kept": "₹1,100" in out[1] and "30" in out[1] and "2027" in out[1]}
        with out_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"localize {pair}: {sum(changed)}/{len(texts)} localised, {latency} ms")


# ---- summary -----------------------------------------------------------------------------------------------------
def _fact_ok(r: dict) -> bool:
    return r["amount_ok"] and not r["invented_amounts"] and r.get("name_ok", True)


def _status(rows: list[dict]) -> str:
    """limited: the model cannot write the language / script (script or language below LIMIT_BELOW), or, once there
    are enough cases, it changes facts. supported: enough cases and every threshold met. Otherwise beta: a fact slip
    in one or two samples is reported but not enough evidence to send a language to English-only replies."""
    n = len(rows)
    script = sum(r["script_ok"] for r in rows) / n
    facts = sum(_fact_ok(r) for r in rows) / n
    verifiable = [r for r in rows if r["language_ok"] is not None]
    lang = sum(r["language_ok"] for r in verifiable) / len(verifiable) if verifiable else None
    if script < LIMIT_BELOW or (lang is not None and lang < LIMIT_BELOW):
        return registry.LIMITED
    if n >= MIN_CASES_SUPPORTED and facts < 0.9:
        return registry.LIMITED
    if n >= MIN_CASES_SUPPORTED and lang is not None and script >= THRESHOLDS["script"] and \
            facts >= THRESHOLDS["facts"] and lang >= THRESHOLDS["language"]:
        return registry.SUPPORTED
    return registry.BETA


def summary(model: str, write_status: bool) -> dict:
    rows = _load(RESULTS / f"live_{model}.jsonl")
    facts = _facts()
    by_pair: dict[str, list] = defaultdict(list)
    for r in rows:                      # checks are re-run on the saved replies, so a stricter check applies to all
        code, script = r["pair"].split("-")
        r.update(_check(r["reply"], code, script, facts))
        by_pair[r["pair"]].append(r)
    table = []
    for pair, rs in sorted(by_pair.items()):
        verifiable = [r for r in rs if r["language_ok"] is not None]
        table.append({
            "pair": pair, "language": registry.get(pair.split("-")[0]).name, "cases": len(rs),
            "pass_rate": round(sum(r["pass"] for r in rs) / len(rs), 3),
            "script_compliance": round(sum(r["script_ok"] for r in rs) / len(rs), 3),
            "language_correct": round(sum(r["language_ok"] for r in verifiable) / len(verifiable), 3)
            if verifiable else None,
            "fact_accuracy": round(sum(_fact_ok(r) for r in rs) / len(rs), 3),
            "failures": [{"i": r["i"], "script_ok": r["script_ok"], "language_ok": r["language_ok"],
                          "amount_ok": r["amount_ok"], "invented": r["invented_amounts"], "name_ok": r["name_ok"]}
                         for r in rs if not r["pass"]],
            "latency_ms_median": int(statistics.median(r["latency_ms"] for r in rs)),
            "prompt_tokens_median": int(statistics.median(r["prompt_tokens"] or 0 for r in rs)),
            "output_tokens_median": int(statistics.median(r["output_tokens"] or 0 for r in rs)),
            "status": _status(rs) if not pair.startswith("en-") else registry.SUPPORTED,
        })
    out = {"model": model, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "thresholds": {**THRESHOLDS, "limit_below": LIMIT_BELOW, "min_cases_supported": MIN_CASES_SUPPORTED},
           "pairs": table,
           "unmeasured": [p for p in _pairs("") if p not in by_pair]}
    (RESULTS / f"summary_{model}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                                                  encoding="utf-8")
    lines = ["| Language | Script | Cases | Pass | Script | Language | Facts | Median latency | Status |",
             "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for t in table:
        code, script = t["pair"].split("-")
        lines.append(f"| {t['language']} | {registry.script_name(script)} | {t['cases']} | {t['pass_rate']:.0%} | "
                     f"{t['script_compliance']:.0%} | "
                     f"{'n/a' if t['language_correct'] is None else format(t['language_correct'], '.0%')} | "
                     f"{t['fact_accuracy']:.0%} | {t['latency_ms_median']} ms | {t['status']} |")
    (RESULTS / f"summary_{model}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if write_status:
        langs: dict = {}
        for t in table:
            code, script = t["pair"].split("-")
            if code == "en":
                continue
            entry = langs.setdefault(code, {"scripts": {}})
            if script == "Latn":
                entry["status"] = t["status"]
            else:
                entry["scripts"][script] = t["status"]
        doc = {"_about": "Measured by evals/language/run_language_eval.py on the production model. Only measured "
                         "pairs are listed; anything else keeps its default (scheduled: beta, regional: limited).",
               "model": model, "generated_at": out["generated_at"], "thresholds": out["thresholds"],
               "languages": langs,
               "results": {t["pair"]: {"status": t["status"], "cases": t["cases"], "pass_rate": t["pass_rate"]}
                           for t in table if not t["pair"].startswith("en-")}}
        QUALITY.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {QUALITY.relative_to(ROOT)}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["offline", "live", "localize", "summary"])
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    ap.add_argument("--pairs", default="")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--max-calls", type=int, default=18)
    ap.add_argument("--write-status", action="store_true")
    args = ap.parse_args()
    if args.mode == "offline":
        res = offline()
        print(json.dumps({k: v for k, v in res.items() if not k.endswith("_rows") and k != "detection"}, indent=1))
        for t in res["detection"]:
            print(t)
    elif args.mode == "live":
        live(args.model, _pairs(args.pairs), args.repeat, args.max_calls)
    elif args.mode == "localize":
        live_localize(args.model, _pairs(args.pairs or "te-Latn,hi-Deva"))
    else:
        summary(args.model, args.write_status)


if __name__ == "__main__":
    main()
