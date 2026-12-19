"""Before / after cost of the language layer (docs/75). Development only; no model calls unless --count-tokens.

    git worktree add /tmp/base_wt <base-commit>          # the code before adaptive language (e.g. PR 103's head)
    python evals/language/perf_compare.py --base /tmp/base_wt [--count-tokens]

For the same messages it measures, in the code before and after the change:
  * CPU time of the language decision per message (old: language.detect + reply_language + instruction;
    new: lingo.resolve + instruct.instruction);
  * the size of the system prompt the reply model gets (characters, and tokens with --count-tokens, which uses the
    Gemini countTokens endpoint: no generation, no generation quota);
  * model calls added per turn (none on the model path: the language line is part of the same prompt).
Each side runs in its own Python process, so the two versions of the package never mix.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MESSAGES = [
    "Hostel fees entha?", "naaku CSE lo seat kavali, eligibility enti?", "SR University లో హాస్టల్ ఫీజు ఎంత?",
    "Hostel ki fees kitni hai?", "मुझे बीटेक में एडमिशन चाहिए", "Hostel chi fee kiti aahe?",
    "Hostel fee evlo?", "What documents are needed for admission?", "ok", "Telugu lo cheppu",
]

PROBE = r'''
import json, os, sys, time
os.environ.setdefault("REDIS_URL", "")
sys.path.insert(0, "backend")
msgs = json.loads(sys.argv[1])
from app.sru_agent import prompt as P
from app.sru_agent import response_builder as RB
new = os.path.exists("backend/app/sru_agent/lingo/resolve.py")
if new:
    from app.sru_agent.lingo.resolve import resolve
    from app.sru_agent.lingo import instruct
    def decide(m, prev):
        r = resolve(m, {}, prev)
        prev.update(r.state_updates)
        return r, instruct.instruction(r)
else:
    from app.sru_agent import language as L
    def decide(m, prev):
        lang = L.reply_language(m, prev.get("reply_language"))
        prev["reply_language"] = lang
        return lang, L.instruction(lang)
loops = 300
t0 = time.perf_counter()
for _ in range(loops):
    st = {}
    for m in msgs:
        decide(m, st)
us = (time.perf_counter() - t0) / (loops * len(msgs)) * 1e6
st, prompts = {}, []
for m in msgs:
    lang, _line = decide(m, st)
    brief = RB._reply_brief(m, None, conv_state={}, profile={})
    prompts.append(P.build_system_prompt(profile={}, reply_language=lang, reply_brief=brief))
print(json.dumps({"new": new, "us_per_message": round(us, 1), "prompts": prompts}))
'''


def run(tree: Path) -> dict:
    out = subprocess.run([sys.executable, "-c", PROBE, json.dumps(MESSAGES)], cwd=tree, capture_output=True,
                         text=True, check=True, env={**os.environ, "REDIS_URL": ""})
    return json.loads(out.stdout.strip().splitlines()[-1])


def count_tokens(texts: list[str], model: str) -> list[int]:
    from google import genai
    from app.config import require_gemini_key
    client = genai.Client(api_key=require_gemini_key(os.environ.get("GEMINI_API_KEY", "")))
    return [client.models.count_tokens(model=model, contents=t).total_tokens for t in texts]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--count-tokens", action="store_true")
    ap.add_argument("--model", default="gemini-3.5-flash-lite")
    args = ap.parse_args()
    before, after = run(Path(args.base)), run(ROOT)
    rows = []
    tb = count_tokens(before["prompts"], args.model) if args.count_tokens else [None] * len(MESSAGES)
    ta = count_tokens(after["prompts"], args.model) if args.count_tokens else [None] * len(MESSAGES)
    for m, pb, pa, xb, xa in zip(MESSAGES, before["prompts"], after["prompts"], tb, ta):
        rows.append({"message": m, "chars_before": len(pb), "chars_after": len(pa), "tokens_before": xb,
                     "tokens_after": xa})
    res = {"language_decision_us_before": before["us_per_message"],
           "language_decision_us_after": after["us_per_message"],
           "extra_model_calls_per_model_turn": 0,
           "mean_prompt_chars_before": round(sum(r["chars_before"] for r in rows) / len(rows)),
           "mean_prompt_chars_after": round(sum(r["chars_after"] for r in rows) / len(rows)),
           "rows": rows}
    if args.count_tokens:
        res["mean_prompt_tokens_before"] = round(sum(tb) / len(tb))
        res["mean_prompt_tokens_after"] = round(sum(ta) / len(ta))
    out = ROOT / "evals" / "language" / "results" / "perf_compare.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1))
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
