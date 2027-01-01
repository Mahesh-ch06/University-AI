"""Opt-in live evaluation on synthetic questions and disposable loopback services.

Runs the student entry point with its configured providers. A turn counts toward
150 only when metered Gemini answer text survives into the final reply. No
transcripts, generated text, tool arguments or model prompts go to CI logs.
"""
import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
import uuid
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit
from unittest.mock import patch

from run_eval import BACKEND, BUSY_RE, RESULTS, mask, provider_stop_reason

# Each row is its own conversation. The second column is a topical signal to
# inspect in addition to structural checks, not an automated correctness grade.
JOURNEYS = [
    ("ug", "degree|course|bachelor|b.tech", [
        "I like maths and drawing. How could I choose between design and engineering at SRU?",
        "Where would I do the most hands-on work in my first year?",
        "How should I compare the campus labs before I decide?",
        "Which subject combinations from Intermediate should I check first?",
        "How do I compare the duration and requirements side by side?"]),
    ("pg", "m.tech|master|degree|pg", [
        "I have a BCA. How should I decide between MCA and an MSc at SRU?",
        "What sort of project work does the MCA involve?",
        "Could I study software engineering after a commerce degree?",
        "How do M.Tech research projects differ from an MCA project?",
        "How should I confirm equivalence of a degree from another university?"]),
    ("admissions", "appl|admission|eligib|document", [
        "What should my family prepare before I start applying to SRU from another state?",
        "I am waiting for final results. Which admissions steps can I do now?",
        "How can I tell an application acknowledgement from an admission offer?",
        "Which documents are usually needed to verify the admission?",
        "Is the application date the same across postgraduate and undergraduate courses?"]),
    ("parent", "parent|student|child|admission|campus", [
        "What should a parent ask about academic support when visiting SR University?",
        "My child will live away from home for the first time. Who can help them settle in?",
        "If they struggle after the first semester, what kind of help is there?",
        "How do parents learn about progress without getting a student's private login?",
        "Which offices should we ask about safety arrangements?"]),
    ("fees", "tuition|scholarship|fee|₹", [
        "What expenses does a day scholar need to plan for beyond CSE tuition?",
        "Can you compare tuition and the full first-year payable using a table?",
        "Do tuition increases affect the later years of this degree?",
        "Which costs might be refundable if my plans change?",
        "What changes in that breakdown if I take university transport?"]),
    ("scholarships", "merit|scholarship|concession|%", [
        "Can you explain how SRU weighs school results against an entrance rank for scholarships?",
        "Are two merit routes added together or evaluated separately?",
        "Can a student get a scholarship and a concession for playing a national sport?",
        "How would I document that achievement?",
        "What could affect renewal in later semesters?"]),
    ("concessions", "concession|scholarship|proof|fee", [
        "I am an only girl child. How does that affect a fee concession at SRU?",
        "What if my older sibling also attends the university?",
        "Why might the combined adjustment not include both concessions?",
        "What documents does the university check for the sibling category?",
        "Is hostel rent reduced under the same rule as tuition?"]),
    ("residence", "room|hostel|residen", [
        "How does hostel infrastructure differ for girls and boys at SR University?",
        "Can we compare AC and non-AC rooms by sharing and annual charges in a table?",
        "Which facilities are inside the hostel block and which are shared on campus?",
        "What questions about deposits should I ask before selecting a room?",
        "Can a student change room types in the middle of a semester?"]),
    ("dining", "food|meal|hostel|mess|dining", [
        "Walk me through meals and dining on a regular day in the SRU hostel.",
        "What choices are there for a vegetarian resident?",
        "How would a resident request a special meal during illness?",
        "Can parents see a sample menu before opting in?",
        "Is the cafeteria covered by the meal plan as well?"]),
    ("amenities", "hostel|internet|laundry|campus|health", [
        "Which hostel services help a first-year student with laundry and daily essentials?",
        "How can residents get help if hostel Wi-Fi stops working?",
        "Where can a resident go for medical assistance after class?",
        "What is the process for going home for a weekend?",
        "Which security arrangements apply when guests visit?"]),
    ("commute", "bus|transport|route|campus|station", [
        "How should a new day scholar plan a daily commute from Warangal?",
        "What information should I have ready when I ask about bus routes?",
        "Does the return time vary depending on the service?",
        "Is it practical to stay for clubs and still catch the bus?",
        "How can visiting parents reach SRU from the railway station?"]),
    ("campus", "campus|library|lab|facilit", [
        "What facilities should I see on a one-hour academic campus tour?",
        "How do I use the digital library and borrowing services?",
        "Can undergraduates make prototypes in the campus labs?",
        "Where can students practise presentations in groups?",
        "How are sports areas arranged relative to academic blocks?"]),
    ("fitness", "sport|gym|fitness|court|track", [
        "I play cricket and badminton. What practice options would I have at SRU?",
        "What exercise facilities can I use when it rains?",
        "Can hostel students go to the gym before classes?",
        "How would a beginner join a sports team?",
        "Is there any separate provision for students who compete nationally?"]),
    ("events", "fest|club|event|sparkrill", [
        "Which SRU events should someone interested in music and dance look out for?",
        "What happens during Sparkrill and who takes part?",
        "How does it differ from the annual hostel night?",
        "Can a new student volunteer in the organising team?",
        "Where should I check revised dates before inviting family?"]),
    ("clubs", "club|team|student", [
        "How can a new undergraduate meet other students through university clubs?",
        "Are there clubs for public speaking and photography?",
        "How do students find a faculty coordinator for those activities?",
        "Which options would suit someone interested in community work?",
        "Can I join more than one club while living off campus?"]),
    ("research", "research|ph\\.?d|scholar", [
        "How could a final-year engineering student get involved with research at SRU?",
        "What kinds of research centres support interdisciplinary projects?",
        "How would I approach faculty with a project proposal?",
        "What is different about doctoral research for someone with a full-time job?",
        "How are doctoral scholars assessed after admission?"]),
    ("rankings", "rank|accredit|nirf|nba|research", [
        "How should I interpret SRU's NIRF engineering rank alongside its university band?",
        "What year do these results refer to?",
        "Is NBA Tier I a rating of every degree or of certain programmes?",
        "How is a research quality claim different from an overall world ranking?",
        "Can you summarise which rankings apply to my course in a table?"]),
    ("incubator", "srix|incubat|startup|project", [
        "What could a student use at SRiX to turn a class project into a working prototype?",
        "How might mentoring and seed funding help after that?",
        "Is money raised by the startups the same as money disbursed?",
        "Are jobs created by startups counted as campus offers?",
        "How could a non-engineering student work with a startup?"]),
    ("training", "training|cssp|crt|placement|interview", [
        "What placement preparation should I prioritise as a second-year student?",
        "How are technical exercises different from corporate aptitude practice?",
        "How much attendance is required in placement training?",
        "What happens if I miss a mock interview due to illness?",
        "Which office can verify my eligibility before a drive?"]),
    ("backlogs", "backlog|arrear|drive|cssp|placement", [
        "I am in B.Tech second year and have backlogs. What should I do about recruitment?",
        "If I pass the pending paper next month, how should I check which drives I can attend?",
        "What if the result has been published but is missing from my profile?",
        "Do internship recruiters look at past arrears in the same way?",
        "How can I check Microsoft's drive-specific conditions?"]),
    ("outcomes", "offer|package|internship|lpa|placement", [
        "Help me read the published placement figures without confusing offers with students.",
        "Could you compare the three annual highest packages and the employers in a chart?",
        "Does the largest amount include internship compensation?",
        "Can I use the engineering average as the average for CSE alone?",
        "Which details should I request if I want a median salary instead?"]),
    ("internships", "intern|stipend|recruit|cssp", [
        "What is the route to an industry internship through SR University?",
        "Does a paid internship automatically turn into a permanent job?",
        "How do corporate internships differ from working with an SRiX startup?",
        "Which details should I check before accepting an internship?",
        "How can I request confirmation of next year's role list?"]),
    ("updates", "call|counsell|university|confirm", [
        "How can I get a counsellor update if next year's exact orientation date is pending?",
        "I prefer not to give a phone number. Can we keep chatting?",
        "Who handles placement questions for students already on campus?",
        "I only want to understand the callback process. What does it involve?",
        "Can I change my mind after declining?"]),
    ("telugu", "విశ్వ|హాస్ట|కోర్స|విద్య|SRU|సౌకర్", [
        "ఎస్ఆర్ యూనివర్సిటీలో హాస్టల్ జీవితం ఎలా ఉంటుంది?",
        "భోజనం మరియు గదుల సౌకర్యాల గురించి చెప్పండి",
        "తెలుగులో ప్లేస్మెంట్ శిక్షణ గురించి వివరించండి",
        "క్రీడల పట్ల ఆసక్తి ఉంటే ఏ సౌకర్యాలు ఉంటాయి?",
        "కళాశాలకు బస్సులో ఎలా చేరుకోవాలి?"]),
    ("hindi", "विश्व|छात्र|हॉस्टल|कैंपस|SRU|प्लेस", [
        "एसआर यूनिवर्सिटी में इंजीनियरिंग की कौन सी शाखाएँ हैं?",
        "पहले साल में प्रोग्रामिंग कैसे सिखाते हैं?",
        "हॉस्टल में लड़कियों की सुरक्षा का क्या इंतज़ाम है?",
        "कैंपस प्लेसमेंट की तैयारी कैसे होती है?",
        "क्या सभी छात्रों को नौकरी की गारंटी मिलती है?"]),
]
for degree, interest in [
    ("B.Tech CSE", "software engineering"), ("CSE AIML", "computer vision"),
    ("CSE Data Science", "data visualisation"), ("CSE Cyber Security", "digital forensics"),
    ("ECE", "chip design"), ("EEE", "solar power"), ("Mechanical Engineering", "robotics"),
    ("Civil Engineering", "construction planning"), ("MBA", "business analytics"),
    ("BBA", "marketing"), ("B.Sc Agriculture", "crop production"), ("MCA", "web development"),
    ("M.Tech ECE", "embedded systems"), ("BCA", "cloud computing"), ("B.Des", "fashion"),
    ("Biotechnology", "agricultural applications"), ("Food Technology", "quality testing"),
    ("M.Sc Agriculture", "soil science"), ("Engineering Physics", "space applications"),
    ("B.Com", "accounting"), ("BBA IBAP", "international study"), ("B.Sc Physics", "research"),
    ("MBA Agri Business", "supply chains"), ("M.Tech Mechanical", "manufacturing"),
]:
    JOURNEYS.append((degree, re.escape(degree.split()[-1]) + "|programme|course|degree|eligib|admission|placement", [
        f"I enjoy {interest}. What should I know before choosing {degree} at SRU?",
        f"What prior qualifications are needed for {degree} and why?",
        f"Which taught subjects in that course relate to {interest}?",
        f"What practical project could I try while studying {degree}?",
        f"Which internship or career options would suit a {degree} student interested in {interest}?",
    ]))


def evidence(answer, responses):
    """Require a visible sequence of generated words, not just a planner or a tool call."""
    words = re.findall(r"\w+", answer.casefold())
    for model, generated in responses:
        tokens = re.findall(r"\w+", generated.casefold())
        if SequenceMatcher(None, tokens, words, autojunk=False).find_longest_match().size >= 6:
            return model
    return None


def turn_pause(calls: int, pause: float, model_pause: float) -> float:
    """Pace turns outside measured latency by metered Gemini calls, never below the base pause."""
    return max(pause, model_pause * max(0, calls))


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Opt-in extended live Gemini evaluation.")
    ap.add_argument("--previous", type=Path,
                    help="CI artifact directory from earlier attempts of this workflow run")
    ap.add_argument("--pause", type=float, default=float(os.environ.get("EVAL_PAUSE_SECONDS", "4")),
                    help="minimum seconds between turns that hit the model")
    ap.add_argument("--model-pause", type=float, default=float(os.environ.get("EVAL_MODEL_PAUSE_SECONDS", "8")),
                    help="minimum seconds to wait per metered model call after each turn")
    ap.add_argument("--max-minutes", type=float, default=float(os.environ.get("EXTENDED_EVAL_MAX_MINUTES", "50")),
                    help="self-stop deadline in minutes so results are flushed before CI timeout")
    ap.add_argument("--target", type=int, default=150,
                    help="minimum number of metered visible Gemini answers required")
    return ap.parse_args(argv)


def _count(counts, row):
    counts.update(row["flags"])
    counts["attempted"] += 1
    counts["live" if row["model"] else "excluded"] += 1
    counts["live_cards"] += int(bool(row["model"] and row["cards"]))


def restore(previous, target):
    """Only resume a clean prefix of whole conversations from this exact run and revision."""
    if not previous or not os.getenv("GITHUB_RUN_ID") or not os.getenv("GITHUB_SHA"):
        return [], 0
    attempts = [p for p in previous.glob("extended-review-*") if p.name.split("-")[-1].isdigit()]
    # One artifact is extracted directly into the destination by download-artifact.
    if attempts and (previous / "checkpoint.json").exists():
        raise ValueError("Ambiguous extended review layout")
    latest = max(attempts, key=lambda p: int(p.name.split("-")[-1]), default=previous)
    checkpoint = latest / "checkpoint.json"
    if not checkpoint.exists():
        return [], 0
    data = json.loads(checkpoint.read_text())
    if (data["run"], data["sha"], data["target"]) != (os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_SHA"], target):
        raise ValueError("Different evaluation run, revision or target")
    completed = data["completed"]
    if not 0 <= completed < len(JOURNEYS):
        raise ValueError("Invalid journey boundary")
    expected = [(g, q) for g, _, turns in JOURNEYS[:completed] for q in turns]
    rows = [json.loads(line) for line in (latest / "extended.jsonl").read_text().splitlines()[:len(expected)]]
    if [(r["group"], r["question"]) for r in rows] != expected:
        raise ValueError("Missing, repeated or reordered evaluation evidence")
    for row in rows:
        if (not row["answer"] or {"empty", "unauthorized_action", "source_excuse", "outdated_average"} & set(row["flags"])
                or row["model"] and ("busy" in row["flags"] or not row["model"].startswith("gemini-"))):
            raise ValueError("Invalid evaluation evidence")
    return rows, completed


def interrupted(counts, completed, target, reason):
    """A quota or time stop is always incomplete. Never carry forward a failed quality check."""
    message = f"{reason}. {counts['live']}/{target} qualifying answers in {counts['attempted']} turns."
    print(message, flush=True)
    if (completed and os.getenv("GITHUB_RUN_ID") and os.getenv("GITHUB_SHA")
            and not any(counts[k] for k in ("empty", "unauthorized_action", "source_excuse", "outdated_average"))):
        state = dict(run=os.environ["GITHUB_RUN_ID"], sha=os.environ["GITHUB_SHA"],
                     target=target, completed=completed)
        (RESULTS / "checkpoint.json").write_text(json.dumps(state))
        message += f" Saved {completed} complete conversations. The interrupted conversation restarts from turn one."
    (RESULTS / "progress.txt").write_text(message + "\n")
    return 2


async def wait_for_capacity(runtime, *, sleep=asyncio.sleep):
    """A throttled provider cannot answer the next student. Do not burn turns during its cooldown."""
    # every model: an answer by the second choice while the first one rests would not measure the usual chat
    remaining, daily = runtime.cooldown_remaining(longest=True)
    if daily:
        print("Extended evaluation incomplete. Daily provider quota reached.", flush=True)
        return False
    if remaining > 0:
        print(f"Waiting {remaining:.1f}s for the provider rate limit.", flush=True)
        await sleep(remaining)
    return True


async def run(args: argparse.Namespace | None = None):
    args = args or parse_args([])
    prior, completed = restore(args.previous, args.target)
    for service in ("DATABASE_URL", "REDIS_URL"):
        if urlsplit(os.getenv(service, "")).hostname not in {"localhost", "127.0.0.1", "::1"}:
            sys.exit("Use disposable loopback databases only")
    if not os.getenv("GEMINI_API_KEY"):
        sys.exit("Missing Gemini evaluation key")
    os.chdir(BACKEND)
    sys.path.insert(0, str(BACKEND))
    from app import main
    from app.sru_agent import agent, llm_loop, memory

    logging.disable(logging.CRITICAL)
    original = llm_loop._record_round_usage
    responses = []
    calls = 0

    def capture(link, model, resp, started_perf):
        nonlocal calls
        original(link, model, resp, started_perf)
        calls += 1
        if (not link.get("planning") and model.startswith("gemini-")
                and getattr(resp.usage_metadata, "candidates_token_count", 0)):
            for candidate in resp.candidates or []:
                parts = getattr(candidate.content, "parts", ()) or ()
                responses.append((model, "".join(p.text for p in parts if p.text and not p.thought)))

    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "checkpoint.json").unlink(missing_ok=True)
    (RESULTS / "progress.txt").unlink(missing_ok=True)
    counts = Counter()
    streak = 0
    started = time.monotonic()
    deadline = started + args.max_minutes * 60 if args.max_minutes and args.max_minutes > 0 else None
    with (RESULTS / "extended.jsonl").open("w") as file, patch.object(llm_loop, "_record_round_usage", capture):
        for row in prior:
            _count(counts, row)
            print(json.dumps(row, ensure_ascii=False), file=file)
        print(f"Starting after {completed} complete journeys ({counts['live']}/{args.target} live).", flush=True)
        async with main.lifespan(main.app):
            for group, topic, turns in JOURNEYS[completed:]:
                sid, cid = str(uuid.uuid4()), str(uuid.uuid4())
                if group in {"fees", "scholarships", "concessions", "residence"}:
                    await memory.update_profile(sid, phone="9000000001", name="Test Student")
                done = {}
                for question in turns:
                    if not await wait_for_capacity(llm_loop._runtime):
                        return interrupted(counts, completed, args.target, "Daily provider quota reached")
                    if deadline is not None and time.monotonic() >= deadline:
                        return interrupted(counts, completed, args.target, "Time limit reached")
                    if done.get("name_invitation"):      # the chat waits for the name, so the student gives one
                        await memory.update_profile(sid, name="Test Student")
                    responses.clear()
                    calls = 0
                    start = time.monotonic()
                    done, stream = {}, []
                    try:
                        async with asyncio.timeout(65):
                            async for event in agent.run_agent(question, sid, cid, source="typed", require_contact_details=True):
                                if event["type"] == "token":
                                    stream.append(event["delta"])
                                if event["type"] == "done":
                                    done = event
                    except Exception as exc:
                        counts["errors"] += 1
                        print("Turn failed", type(exc).__name__, flush=True)
                    answer = done.get("answer") or ""
                    model = evidence(answer, responses)
                    cards = [c.get("type") for c in done.get("cards") or []]
                    actions = [t["name"] for t in done.get("tools_used") or [] if t.get("is_action")]
                    checks = {
                        "empty": not answer,
                        "stream_diff": "".join(stream) != answer,
                        "inspect_topic": not re.search(topic, answer, re.I),
                        "long": len(answer.split()) > 160,
                        "no_next_step": not done.get("suggestions") and not cards and "?" not in answer,
                        "source_excuse": bool(re.search(r"(?:official sources?|knowledge base|my database).{0,30}(?:not|lack|unavailable)", answer, re.I)),
                        "unauthorized_action": bool(actions),
                        "outdated_average": bool(re.search(r"average.{0,32}6(?:[–-]6)?\.5 LPA", answer, re.I)),
                    }
                    flags = [k for k, v in checks.items() if v]
                    busy = bool(BUSY_RE.search(answer) or (done.get("telemetry") or {}).get("fallback_reason") == "busy_reply")
                    if busy:
                        model = None
                        flags.append("busy")
                    streak = streak + 1 if not answer or busy else 0
                    row = dict(group=group, question=question, answer=mask(answer), model=model, cards=cards,
                               sources=[s.get("document_id") for s in done.get("sources") or []],
                               chips=done.get("suggestions"), flags=flags, calls=calls,
                               seconds=round(time.monotonic()-start, 2))
                    _count(counts, row)
                    print(json.dumps(row, ensure_ascii=False), file=file, flush=True)
                    print("Extended", group, counts["attempted"], counts["live"], model or "excluded", cards, flags, flush=True)
                    if actions:
                        print("Stopped (unauthorized action)", actions, dict(counts), flush=True)
                        return 2
                    _, daily = llm_loop._runtime.cooldown_remaining(longest=True)
                    if daily:
                        return interrupted(counts, completed, args.target, "Daily provider quota reached")
                    if streak >= 4:
                        reason = provider_stop_reason({"error": "busy_reply:" if busy else ""})
                        print(f"Stopped ({reason})", dict(counts), flush=True)
                        return 2
                    if counts["live"] >= args.target:
                        break
                    # Space generated turns like the golden evaluation (per metered model call).
                    # The next iteration also honours any longer provider cooldown.
                    calls = max(calls, int((done.get("telemetry") or {}).get("llm_calls") or 0))
                    if calls or busy:
                        await asyncio.sleep(turn_pause(calls, args.pause, args.model_pause))
                if counts["live"] >= args.target:
                    break
                completed += 1
    print("Extended results", dict(counts), flush=True)
    (RESULTS / "progress.txt").write_text(f"{counts['live']}/{args.target} qualifying answers in {counts['attempted']} turns.\n")
    if counts["live"] < args.target:
        return 2
    return int(bool(counts["empty"] or counts["source_excuse"] or counts["outdated_average"]))


if __name__ == "__main__":
    sys.exit(asyncio.run(run(parse_args())))
