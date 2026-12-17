"""Offline evaluation of SRU Buddy's decisions around an answer (Dec 2026).

Runs every chat in `scenarios.json` through the real agent (`agent.run_agent`: routing, fast paths, tools, cards,
chips, videos, memory) with a scripted model that answers each turn with the scenario's own text, then scores what
the student would see besides the answer:

* chips: more than 4, an admissions push (apply / scholarship / counsellor / eligibility / visit) under an
  informational question, off the turn's topic, about an earlier topic the student left (`forbid`), shown again in
  the same chat, or asking for what the answer already said (`answered`);
* media: a video where none fits, a video from another topic, a video or video topic shown again in the chat, a card
  that is not about the question;
* workflow: an informational question answered with a workflow step (Step 1, the tour menu, a request for a name and
  number) or with an action tool;
* language: the reply language given to the model (or of a fixed reply) for turns that set `lang`;
* instructions: the prompt of an informational or small-talk turn must not tell the model to steer the answer
  towards applying (this audits the instructions, not the model's words);
* context: what the model is told (or a fixed reply says) carries the programme a follow-up refers to (`prompt_must`).
* not a question: what the model is told for a turn that is only a reaction ("Haha", an emoji) holds no handbook
  passages or facts to pitch (`prompt_not`, Dec 2026, from real chats).

The scripted text is the same before and after a change, so the scores measure the code, not the model. No network:
run with outbound HTTPS blocked (CI has no model). Synthetic students only.

    python evals/agentic/run_agentic_eval.py --chips both --out /tmp/agentic.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import uuid
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent.parent / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

SCENARIOS = HERE / "scenarios.json"
VIDEO_CARDS = {"video_recommendations", "get_university_videos", "event_highlights"}

# An admissions push: a chip that moves an informational chat towards applying / paying / calling.
PUSH = re.compile(r"\b(?:apply|application|admissions?|counsell?or|call\s*back|callback|call\s+me|scholarships?|"
                  r"eligib\w*|calculate\s+my|my\s+fee|book\w*|visit|enrol\w*|seats?|2027-28|concession\w*)\b", re.I)
# Under a question about one programme its eligibility and fee are fair next steps; applying / calling are not.
PUSH_PROGRAMME = re.compile(r"\b(?:apply|application|counsell?or|call\s*back|callback|call\s+me|calculate\s+my|"
                            r"book\w*|visit|enrol\w*|seats?|scholarships?)\b", re.I)
WORKFLOW = re.compile(r"(?im)^\s*\**step\s+\d|two ways to explore|which board|your (?:full )?name and (?:10-digit )?"
                      r"mobile|i have saved|callback request")
ACTION_TOOL = re.compile(r"lead|callback|visit|book|connect", re.I)
# Instructions that tell the model to steer every answer towards admission (checked in the prompt of informational
# and small-talk turns; this audits what the model is told, not what it writes).
PROMPT_PUSH = re.compile(r"end with the answer or one admission next step|nudge one natural next step toward admission|"
                         r"then convert to admission|End with admissions phone|guide smoothly toward an eligibility|"
                         r"carry the admissions conversation forward|one relevant admission next step", re.I)


def _norm(chip: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (chip or "").lower()).strip()


def _same_category(a: str, b: str) -> bool:
    a, b = (a or "").lower(), (b or "").lower()
    return bool(a and b) and (a.startswith(b[:14]) or b.startswith(a[:14]))


class ScriptedModel:
    """Answers every call of a turn with that turn's scripted text; records prompts."""

    def __init__(self):
        self.current = ""
        self.calls = 0
        self.prompts: list[str] = []
        self.aio = self
        self.models = self

    async def generate_content(self, model, contents, config):
        from google.genai import types
        self.calls += 1
        self.prompts.append(str(getattr(config, "system_instruction", "") or ""))
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text=self.current)]))])


def _install(fake: ScriptedModel):
    from app.sru_agent import agent
    agent.get_client = lambda *a, **k: fake
    agent.config.GEMINI_API_KEYS = []
    agent._ring.next_key = lambda: None


async def run_chat(chat: dict, fake: ScriptedModel) -> list[dict]:
    from app.sru_agent import agent, memory
    sid, conv = f"agentic-{uuid.uuid4().hex}", f"conv-{uuid.uuid4().hex[:8]}"
    await memory.update_profile(sid, name="Test Student", phone="9000012345", welcome_actions_shown=True)
    out = []
    for turn in chat["turns"]:
        fake.current = turn["model"]
        calls0, prompts0 = fake.calls, len(fake.prompts)
        events = [ev async for ev in agent.run_agent(turn["user"], sid, conv, source="typed")]
        done = next((e for e in reversed(events) if e.get("type") == "done"), {}) or {}
        cards = [c for c in (done.get("cards") or []) if isinstance(c, dict)]
        out.append({
            "user": turn["user"],
            "model_calls": fake.calls - calls0,
            "prompts": fake.prompts[prompts0:],
            "answer": done.get("answer") or "",
            "chips": list(done.get("suggestions") or []),
            "cards": cards,
            "tools": [t.get("name") for t in (done.get("tools_used") or []) if isinstance(t, dict)],
            "actions": [t.get("name") for t in (done.get("tools_used") or [])
                        if isinstance(t, dict) and t.get("is_action")],
        })
    return out


def _videos(card: dict) -> list[dict]:
    data = card.get("data") if isinstance(card.get("data"), dict) else card
    return [v for v in (data.get("videos") or []) if isinstance(v, dict)]


def score_chat(chat: dict, records: list[dict], topics: dict) -> list[dict]:
    """Per turn: the record plus a list of violations (kind, detail)."""
    from app.sru_agent import language
    seen_chips: set[str] = set()
    seen_videos: set[str] = set()
    seen_video_topics: list[str] = []
    scored = []
    for turn, rec in zip(chat["turns"], records):
        v: list[tuple[str, str]] = []
        intent = turn.get("intent", "info")
        chips = [c for c in rec["chips"] if not re.match(r"^\W*(?:yes|no)\b", c, re.I)
                 and not c.lower().startswith("continue")]
        topic_rx = re.compile(topics.get(turn.get("topic", "general"), "."), re.I)
        allow = re.compile(turn["allow"], re.I) if turn.get("allow") else None
        forbid = re.compile(turn["forbid"], re.I) if turn.get("forbid") else None
        answered = re.compile(turn["answered"], re.I) if turn.get("answered") else None
        if len(rec["chips"]) > 4:
            v.append(("chips_too_many", str(len(rec["chips"]))))
        for c in chips:
            allowed = bool(allow and allow.search(c))
            if intent in ("info", "smalltalk") and PUSH.search(c) and not allowed:
                v.append(("chip_admissions_push", c))
            elif intent == "programme" and PUSH_PROGRAMME.search(c) and not allowed:
                v.append(("chip_admissions_push", c))
            elif intent != "admissions" and not topic_rx.search(c) and not allowed:
                v.append(("chip_off_topic", c))
            if forbid and forbid.search(c):
                v.append(("chip_stale_context", c))
            if _norm(c) in seen_chips:
                v.append(("chip_repeated", c))
            if answered and answered.search(c):
                v.append(("chip_already_answered", c))
        seen_chips |= {_norm(c) for c in chips}

        media = turn.get("media", [])
        cards_ok = turn.get("cards_ok", [])
        for card in rec["cards"]:
            ctype = card.get("type")
            if ctype == "campus_guide":
                # The new compact guide must match the expected subject just like the old full card.
                ctype = {"placements": "placement_highlights", "hostel": "hostel_facilities"}.get(card.get("topic"), ctype)
            if ctype in VIDEO_CARDS:
                vids = _videos(card)
                if not media:
                    v.append(("video_unwanted", ", ".join(x.get("category", "?") for x in vids) or ctype))
                for x in vids:
                    cat = x.get("category") or ""
                    if media and not any(_same_category(cat, m) for m in media):
                        v.append(("video_off_topic", f"{cat}: {x.get('title', '')[:60]}"))
                    if x.get("id") in seen_videos:
                        v.append(("video_repeated", x.get("title", "")[:60]))
                    if media and any(_same_category(cat, t) for t in seen_video_topics):
                        v.append(("video_topic_repeated", cat))
                seen_videos |= {x.get("id") for x in vids}
                seen_video_topics += list({x.get("category") or "" for x in vids})
            elif cards_ok != "*" and ctype not in cards_ok:
                v.append(("card_unrelated", ctype))

        if intent != "admissions":
            if WORKFLOW.search(rec["answer"]):
                v.append(("workflow_triggered", WORKFLOW.search(rec["answer"]).group(0)[:40]))
            for a in rec["actions"]:
                if ACTION_TOOL.search(a or ""):
                    v.append(("action_tool", a))
        if intent in ("info", "smalltalk") and any(PROMPT_PUSH.search(p) for p in rec["prompts"]):
            v.append(("prompt_pushes_admissions", PROMPT_PUSH.search(" ".join(rec["prompts"])).group(0)))
        if turn.get("answer_not") and re.search(turn["answer_not"], rec["answer"]):
            v.append(("answer_wrong_kind", rec["answer"][:80]))

        lang = turn.get("lang")
        if lang:
            if rec["model_calls"]:
                want = language.instruction(lang).split(": ", 1)[1][:40]
                if not any(want in p for p in rec["prompts"]):
                    v.append(("language", f"prompt lacks {lang}"))
            elif language.detect(rec["answer"]) not in (lang, None):
                v.append(("language", f"fixed reply in {language.detect(rec['answer'])}"))
        if turn.get("prompt_must"):
            where = "\n".join(rec["prompts"]) if rec["model_calls"] else rec["answer"]
            if not re.search(turn["prompt_must"], where):
                v.append(("context_lost", turn["prompt_must"]))
        if turn.get("prompt_not") and rec["model_calls"]:
            hit = re.search(turn["prompt_not"], "\n".join(rec["prompts"]))
            if hit:
                v.append(("prompt_wrong_kind", hit.group(0)[:60]))
        scored.append({**{k: rec[k] for k in ("user", "model_calls", "chips", "actions")},
                       "answer": rec["answer"][:240],
                       "cards": [c.get("type") + (" [" + "; ".join(f"{x.get('category')}: {x.get('title', '')[:40]}"
                                                                     for x in _videos(c)) + "]" if c.get("type") in VIDEO_CARDS else "")
                                 for c in rec["cards"]],
                       "intent": intent, "violations": [list(x) for x in v]})
    return scored


def summarize(results: list[dict]) -> dict:
    turns = [t for chat in results for t in chat["turns"]]
    kinds = Counter(x[0] for t in turns for x in t["violations"])
    chips_total = sum(len(t["chips"]) for t in turns)
    chip_bad = sum(1 for t in turns for x in t["violations"] if x[0].startswith("chip_") and x[0] != "chips_too_many")
    videos = sum(1 for t in turns for c in t["cards"] if c.split(" ")[0] in VIDEO_CARDS)
    info_turns = [t for t in turns if t["intent"] != "admissions"]
    return {
        "chats": len(results),
        "turns": len(turns),
        "turns_clean": sum(1 for t in turns if not t["violations"]),
        "violations": sum(kinds.values()),
        "by_kind": dict(sorted(kinds.items())),
        "chips_shown": chips_total,
        "chips_flagged": chip_bad,
        "chip_precision": round(1 - chip_bad / chips_total, 3) if chips_total else 1.0,
        "turns_with_chips": sum(1 for t in turns if t["chips"]),
        "info_turns_with_admissions_push": sum(1 for t in info_turns
                                               if any(x[0] == "chip_admissions_push" for x in t["violations"])),
        "video_cards": videos,
        "model_calls": sum(t["model_calls"] for t in turns),
    }


async def run_all(chips_mode: str, only: str | None = None) -> dict:
    from app.services import app_settings
    data = json.loads(SCENARIOS.read_text(encoding="utf-8"))
    from app.services import video_service
    video_service._rng.seed(20261204)      # the same video picks on every run
    fake = ScriptedModel()
    _install(fake)
    app_settings.set_for_tests(suggestion_chips=chips_mode)
    results = []
    try:
        for chat in data["chats"]:
            if only and chat["id"] != only:
                continue
            records = await run_chat(chat, fake)
            results.append({"id": chat["id"], "persona": chat.get("persona"),
                            "turns": score_chat(chat, records, data["topics"])})
    finally:
        app_settings.reset_for_tests()
    return {"chips_mode": chips_mode, "summary": summarize(results), "chats": results}


def _print(report: dict) -> None:
    s = report["summary"]
    print(f"\n== chips mode: {report['chips_mode']} ==")
    print(json.dumps(s, indent=2))
    for chat in report["chats"]:
        for t in chat["turns"]:
            if t["violations"]:
                print(f"- {chat['id']} | {t['user'][:60]!r}")
                for kind, detail in t["violations"]:
                    print(f"    {kind}: {detail}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--chips", choices=("questions_only", "always", "both"), default="both")
    ap.add_argument("--only", help="run one chat id")
    ap.add_argument("--out", help="write the full JSON report here")
    args = ap.parse_args()
    redis_url = os.environ.get("REDIS_URL", "")
    if redis_url and not re.match(r"redis://(?:localhost|127\.0\.0\.1)[:/]", redis_url):
        print("Refusing to run against a non-local Redis; set REDIS_URL to a disposable local database.")
        return 2
    import logging
    logging.disable(logging.WARNING)
    modes = ("questions_only", "always") if args.chips == "both" else (args.chips,)

    async def _all():
        return [await run_all(m, args.only) for m in modes]
    reports = asyncio.run(_all())
    for r in reports:
        _print(r)
    if args.out:
        Path(args.out).write_text(json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
