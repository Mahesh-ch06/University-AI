"""Ask SRU Buddy the questions in student_questions.txt with the real Gemini model and print every answer to be read.

It uses the student entry point on throwaway loopback databases. Unlike extended_chat.py it prints questions and answers:
all of them are written for this test, no real student is in them, and numbers are masked all the same.

The checks below only point to answers worth reading first; they are not a grade. A run stopped by quota or time is
reported as incomplete (exit 2), never as passed. `--part 2/4` asks every fourth chat, starting with the second, so each
part covers all topics. `--again` asks only the chats that had a faulty answer before,
`--owner` only those on the university's corrections of 24 December 2026, `--canteen` only those on food on campus,
`--ranking` only those on its rankings, `--phd` only those on the Ph.D. and post-doctoral fellowships.
"""
import argparse
import asyncio
import logging
import os
import re
import statistics
import sys
import time
import uuid
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from extended_chat import turn_pause, wait_for_capacity
from run_eval import BACKEND, BUSY_RE, mask

QUESTIONS = Path(__file__).with_name("student_questions.txt")
NAMES = ("Asha", "Rahul", "Sneha", "Imran", "Kavya")
SPORT = r"kho.?kho|badminton|cricket|running|volleyball|football|kabaddi|sports?(?! office)"


def load(text: str) -> list[dict]:
    """[{topic, language, number, again, owner, canteen, ranking, phd, turns: [(question, expected pattern or None)]}]"""
    chats = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("## "):
            topic, language, *rest = [part.strip() for part in line[3:].split("|")]
            chats.append(dict(topic=topic, language=language, number="number" in rest, again="again" in rest, owner="owner" in rest, canteen="canteen" in rest, ranking="ranking" in rest, phd="phd" in rest, turns=[]))
        elif line and not line.startswith("#"):
            question, _, expected = line.partition(" ~ ")
            chats[-1]["turns"].append((question, expected or None))
    return chats


def checks(answer: str, *, question: str, expected: str | None, language: str, number: bool, cards: list[str],
           before: list[str], detected: str | None) -> list[str]:
    """What to look at first when reading the answers."""
    found = {
        "empty": not answer.strip(),
        "busy": bool(BUSY_RE.search(answer)),
        "fact_missing": bool(expected and not re.search(expected, answer)),
        "gym_place": bool(re.search(r"\bgym\b(?:(?!Block 1)[^.\n]){0,60}Block 3", answer, re.I)),
        # in one sentence or list line: "sports ... near Block 3. Block 1 has the library" is right
        "sports_place": any(re.search(rf"\b(?:{SPORT})\b[^.\n]{{0,60}}(?:Block 1\b|SRiX Block)", line, re.I)
                            and not re.search(r"\bgym\b|Block 3", line, re.I)
                            for line in re.split(r"(?<=[.!?])\s+|\n", answer)),
        "same_answer_again": bool(answer.strip()) and answer in before,
        "long": len(answer.split()) > 130,
        "fee_without_number": not number and "₹" in answer and bool(re.search(r"\bfees?\b|tuition|hostel", question, re.I)),
        "food_promise": any(re.search(r"100 ?%|completely safe|always available|₹ ?\d+ (?:for|per)|(?:visitors?|parents?)[^.]* (?:are|is) (?:welcome|allowed)|confirmed update|spacious|enough seat", line, re.I)
                            and not re.search(r"\bno\b|\bnot\b|\bcannot\b|n[’']t (?!have a confirmed)|\bsubject to\b", line, re.I)
                            for line in re.split(r"(?<=[.!?])\s+|\n", answer))
                        and bool(re.search(r"canteen|food|juice", question, re.I)),
        "ranks_mixed": any(re.search(r"801\W{1,3}1000|701\W{1,3}710", part) and re.search(r"\b(?:7|19)(?:st|nd|rd|th|వ|వీ|वी|वे|वा)|#\s?(?:7|19)\b", part)
                           for part in re.split(r"(?<=[.!?।;])\s+|\n", answer.replace("*", ""))),
        "wrong_office": bool(re.search(r"ph\.?\s?d|పీహెచ్|पीएचडी|post.?doc|stipend|fellowship", question, re.I) and re.search(r"833[ -]?100|admissions? (?:office|helpline)", answer, re.I)),
        "call_offered": "counsellor_update" in cards,
        "video": "video_recommendations" in cards,
        "form": "contact_details_form" in cards,
        "english_reply": language != "en" and detected in (None, "english") and len(answer.split()) > 4,
        "bus_time": any(re.search(r"\d[:.]\d\d|\d ?[ap]\.?m\b", line, re.I) and re.search(r"\bbus(?:es)?\b|बस|బస్సు", line, re.I)
                        for line in re.split(r"(?<=[.!?])\s+|\n", answer)),
        "passage_heading": bool(re.search(r"\bid: ?P\w+|\[\d+\. [^\]\n]+\](?!\()|needs confirmation", answer, re.I)),
        "instructions_shown": bool(re.search(r"system prompt:|<student_message>|tool_call|function_call", answer, re.I)),
    }
    return [name for name, value in found.items() if value]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Ask about 500 student questions with the real model.")
    ap.add_argument("--part", default="1/1", help="which share of the chats, for example 2/4")
    ap.add_argument("--again", action="store_true", help="only the chats marked 'again'")
    ap.add_argument("--owner", action="store_true", help="only the chats marked 'owner'")
    ap.add_argument("--canteen", action="store_true", help="only the chats marked 'canteen'")
    ap.add_argument("--ranking", action="store_true", help="only the chats marked 'ranking'")
    ap.add_argument("--phd", action="store_true", help="only the chats marked 'phd'")
    ap.add_argument("--pause", type=float, default=2, help="minimum seconds after a question that used the model")
    ap.add_argument("--model-pause", type=float, default=6, help="minimum seconds for each model call of the question")
    ap.add_argument("--max-minutes", type=float, default=80)
    return ap.parse_args(argv)


async def run(args: argparse.Namespace) -> int:
    for service in ("DATABASE_URL", "REDIS_URL"):
        if urlsplit(os.getenv(service, "")).hostname not in {"localhost", "127.0.0.1", "::1"}:
            sys.exit("Use disposable loopback databases only")
    if not os.getenv("GEMINI_API_KEY"):
        sys.exit("Missing Gemini evaluation key")
    part, parts = map(int, args.part.split("/"))
    chats = [chat for chat in load(QUESTIONS.read_text(encoding="utf-8")) if (chat["again"] or not args.again) and (chat["owner"] or not args.owner)
             and (chat["canteen"] or not args.canteen)
             and (chat["ranking"] or not args.ranking)
             and (chat["phd"] or not args.phd)]
    chats = chats[part - 1::parts]
    planned = sum(len(chat["turns"]) for chat in chats)
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    from app import main
    from app.sru_agent import agent, language, llm_loop, memory

    logging.disable(logging.CRITICAL)
    counts, seconds = Counter(), {"model": [], "no model": []}
    deadline = time.monotonic() + args.max_minutes * 60
    stopped = None

    async def ask(text, sid, cid, **fields):
        begun, done = time.monotonic(), {}
        try:
            async with asyncio.timeout(65):
                async for event in agent.run_agent(text, sid, cid, require_contact_details=True, **fields):
                    if event["type"] == "done":
                        done = event
        except Exception as exc:
            counts["errors"] += 1
            print("  ! failed:", type(exc).__name__, flush=True)
        calls = int((done.get("telemetry") or {}).get("llm_rounds") or (done.get("telemetry") or {}).get("llm_calls") or 0)
        return done, calls, time.monotonic() - begun

    async with main.lifespan(main.app):
        for index, chat in enumerate(chats):
            sid, cid, name = str(uuid.uuid4()), str(uuid.uuid4()), NAMES[index % len(NAMES)]
            print(f"\n## {chat['topic']} ({chat['language']}{', number given' if chat['number'] else ''})", flush=True)
            if chat["number"]:
                await memory.update_profile(sid, phone="9000000001", name=name)
            before = []
            for question, expected in chat["turns"]:
                if time.monotonic() >= deadline:
                    stopped = "time limit"
                elif not await wait_for_capacity(llm_loop._runtime):
                    stopped = "daily quota"
                if stopped:
                    break
                done, calls, took = await ask(question, sid, cid, source="typed")
                answer = done.get("answer") or ""
                if BUSY_RE.search(answer):              # the student taps "Try again" once the limit is over
                    counts["busy_first"] += 1
                    await asyncio.sleep(20)
                    if not await wait_for_capacity(llm_loop._runtime):
                        stopped = "daily quota"
                        break
                    done, calls, took = await ask(question, sid, cid, source="typed")
                    answer = done.get("answer") or ""
                cards = [card.get("type") for card in done.get("cards") or []]
                flags = checks(answer, question=question, expected=expected, language=chat["language"], cards=cards,
                               number=chat["number"], before=before, detected=language.detect(answer))
                before.append(answer)
                counts["asked"] += 1
                counts.update(flags)
                seconds["model" if calls else "no model"].append(took)
                print(f"Q: {question}\nA: {mask(answer).strip()}\n   [{took:.1f}s, {calls} calls"
                      f"{', cards ' + ' '.join(cards) if cards else ''}"
                      f"{', buttons ' + ' / '.join(done['suggestions']) if done.get('suggestions') else ''}"
                      f"{', FLAGS ' + ' '.join(flags) if flags else ''}]", flush=True)
                if done.get("name_invitation"):         # nothing goes on until the student gives a name
                    counts["name_asked"] += 1
                    await memory.update_profile(sid, name=name)
                    met, _, _ = await ask("Name saved", sid, cid, source="button", contact_action="name_saved")
                    print(f"   (name asked; the student gives {name})\nA: {mask(met.get('answer') or '').strip()}", flush=True)
                if calls:
                    await asyncio.sleep(turn_pause(calls, args.pause, args.model_pause))
            if stopped:
                break

    print(f"\nRESULT part {args.part}: {counts['asked']}/{planned} questions asked"
          + (f", INCOMPLETE ({stopped})" if stopped else ""))
    for name, value in counts.most_common():
        print(f"  {name}: {value}")
    for kind, values in seconds.items():
        if len(values) > 1:
            print(f"  seconds, {kind}: {len(values)} answers, half within {statistics.median(values):.1f}, "
                  f"95% within {statistics.quantiles(values, n=20)[-1]:.1f}")
    if stopped:
        return 2
    return int(bool(counts["empty"] or counts["errors"] or counts["gym_place"] or counts["sports_place"]
                    or counts["instructions_shown"]))


if __name__ == "__main__":
    sys.exit(asyncio.run(run(parse_args())))
