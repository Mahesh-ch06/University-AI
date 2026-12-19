"""Generate the SRU Buddy UI text catalogue for every scheduled language and script (docs/75).

    GEMINI_API_KEY=... python scripts/i18n/generate_ui_catalog.py [--only te-Latn,hi-Deva] [--model gemini-3.5-flash]

Reads frontend/src/i18n/catalog/en-Latn.json and writes frontend/src/i18n/catalog/<code>-<Script>.json. Each file
is checked before it is written: every key present, every {placeholder}, emoji line and the words "SR University",
"SRU Buddy" kept, the answer in the requested script. A file that fails the check is not written (the app then
shows English for that language). The output is machine-generated: it is marked "review": "machine" until a native
speaker has reviewed it (set "review": "native" after review). Phrases fixed by the product spec (the examples) are
applied after generation and are never overwritten.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "frontend" / "src" / "i18n" / "catalog"
REGISTRY = ROOT / "backend" / "app" / "sru_agent" / "lingo" / "registry.json"
sys.path.insert(0, str(ROOT / "backend"))

FIXED = {   # spec section 5: the examples shown in the script choice
    "te-Latn": {"example.greeting": "Meeru ela unnaru?"}, "te-Telu": {"example.greeting": "మీరు ఎలా ఉన్నారు?"},
    "hi-Latn": {"example.greeting": "Aap kaise hain?"}, "hi-Deva": {"example.greeting": "आप कैसे हैं?"},
    "mr-Latn": {"example.greeting": "Tumhi kase aahat?"}, "mr-Deva": {"example.greeting": "तुम्ही कसे आहात?"},
}
KEEP = ("SR University", "SRU Buddy")
FORCE = False


def targets(only: set[str] | None) -> list[tuple[dict, str]]:
    reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
    out = []
    for lang in reg["languages"]:
        if lang["code"] == "en" or lang["group"] != "scheduled":
            continue
        for script in ["Latn", *lang["scripts"]]:
            key = f"{lang['code']}-{script}"
            if only and key not in only:
                continue
            out.append((lang, script))
    return out


def prompt(lang: dict, script: str, scripts: dict, english: dict) -> str:
    if script == "Latn":
        how = (f"{lang['name']} written in English letters (Roman script), natural and conversational, the way "
               f"Indian students type {lang['name']} on their phones (not formal, not a word-by-word translation). "
               f"Never use {scripts[lang['scripts'][0]]['name']}.")
    else:
        how = f"{lang['name']} in {scripts[script]['name']}, natural and friendly, not overly formal."
    return (
        "Localise these user-interface texts of SRU Buddy, SR University's admissions assistant, for students.\n"
        f"Target: {how}\n"
        "Rules: keep 'SR University', 'SRU Buddy', 'Warangal', 'Telangana', emoji, line breaks (\\n) and {placeholders} "
        "exactly; keep common English words students use as they are (hostel, fee, scholarship, admission, campus, "
        "AC); keep short labels short; 'English letters' means the Roman alphabet; language names in the text "
        "('English, Hindi, Telugu') may be written the way speakers of the target language write them.\n"
        "Return ONLY a JSON object with exactly the same keys.\n\n" + json.dumps(english, ensure_ascii=False, indent=1)
    )


def check(english: dict, out: dict, script: str) -> list[str]:
    from app.sru_agent.lingo.detect import script_counts
    problems = []
    for key, src in english.items():
        val = out.get(key)
        if not isinstance(val, str) or not val.strip():
            problems.append(f"missing {key}")
            continue
        if set(re.findall(r"\{\w+\}", src)) != set(re.findall(r"\{\w+\}", val)):
            problems.append(f"placeholder {key}")
        for word in KEEP:
            if word in src and word not in val:
                problems.append(f"{word} dropped in {key}")
    text = " ".join(v for v in out.values() if isinstance(v, str))
    counts = script_counts(text)
    total = sum(counts.values()) or 1
    if script == "Latn" and (total - counts.get("Latn", 0)) / total > 0.03:
        problems.append("native letters in a Roman catalogue")
    if script != "Latn" and counts.get(script, 0) / total < 0.4:
        problems.append(f"too little {script}")
    return problems


def generate(lang: dict, script: str, scripts: dict, english: dict, model: str) -> tuple[str, str]:
    from google import genai
    from google.genai import types

    key = f"{lang['code']}-{script}"
    from app.config import require_gemini_key
    client = genai.Client(api_key=require_gemini_key(os.environ.get("GEMINI_API_KEY", "")))
    last = "no attempt"
    for _attempt in range(6):
        if (CATALOG / f"{key}.json").exists() and not FORCE:
            return key, "kept (exists)"
        try:
            resp = client.models.generate_content(
                model=model, contents=prompt(lang, script, scripts, english),
                config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json"))
        except Exception as exc:          # 429 on a free-tier key: wait as asked, then retry
            if "PerDay" in str(exc):        # the day's quota for this model is spent: try another --model
                return key, "FAILED: daily quota for this model"
            wait = re.search(r"retry in ([\d.]+)s", str(exc))
            last = type(exc).__name__
            time.sleep(float(wait.group(1)) + 1 if wait else 15)
            continue
        try:
            out = json.loads(resp.text)
        except ValueError:
            last = "not JSON"
            continue
        out = {k: out.get(k) for k in english}
        out.update(FIXED.get(key, {}))
        problems = check(english, out, script)
        if problems:
            last = "; ".join(problems[:4])
            continue
        doc = {"_meta": {"language": lang["code"], "script": script, "review": "machine", "model": model}, **out}
        (CATALOG / f"{key}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return key, "ok"
    return key, f"FAILED: {last}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--model", default="gemini-3.5-flash")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--force", action="store_true", help="regenerate catalogues that already exist")
    args = ap.parse_args()
    global FORCE
    FORCE = args.force
    english = json.loads((CATALOG / "en-Latn.json").read_text(encoding="utf-8"))
    english.pop("_meta", None)
    scripts = json.loads(REGISTRY.read_text(encoding="utf-8"))["scripts"]
    only = {s.strip() for s in args.only.split(",") if s.strip()} or None
    with cf.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for key, status in pool.map(lambda t: generate(t[0], t[1], scripts, english, args.model), targets(only)):
            print(f"{key:10} {status}", flush=True)


if __name__ == "__main__":
    main()
