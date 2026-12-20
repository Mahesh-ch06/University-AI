"""2,000 synthetic student conversations. No model, database, CRM or browser connections.

Run from backend with PYTHONPATH=. and optional zero-based shard and shard count.
Only aggregate checks and synthetic case numbers are printed. The stub declines
requests, so timing measures local routing, not production model latency.
"""
import asyncio
from collections import Counter
import itertools
import json
import logging
import sys
import time
import uuid

from eval_widget_journeys import Provider, agent, app_settings, config, empty, memory, tools
from app.sru_agent import fees, placements


def cases():
    marks = (55, 56, 58, 59, 60, 61, 64, 65, 66, 69, 70, 72, 75, 78, 80, 82, 85, 88, 90, 92, 94, 95, 97, 98, 99)
    for score, course, verb, raw in itertools.product(
            marks, ("CSE", "ECE"), ("I got", "I scored", "I secured", "My score is", "My result was"), (False, True)):
        value = f"{score * 10} marks" if raw else f"{score}%"
        turns = [(f"{verb} {value} in Intermediate", "board" if raw else "programme")]
        if raw:
            turns += [("out of 1000", f"{score}%"), ("State Board", "programme")]
        key = fees.find_program(course)
        rate = fees.scholarship_for(key, score, "state_board")["percent"]
        yield "score", turns + [(f"Can I join B.Tech {course}?", "subjects"), ("MPC", course),
                                ("Will I get a scholarship?", f"{rate}% tuition" if rate else "below")]
    questions = ("Is there a", "Do you have a", "Do we have any", "Does SRU have a", "Tell me about the")
    next_topics = (("SRU rankings", "- **"), ("NIRF", "Engineering"), ("What are the library timings?", "library"),
                   ("*Tell me about placements at SRU", "poster"), ("How many paid internships?", "paid internships"))
    for query, club, action, switch in itertools.product(
            questions, ("dance", "music", "coding", "photography", "drama", "sports", "fashion", "gardening",
                        "architecture", "design"), ("How can I join it?", "*How can I join it?"), next_topics):
        pending = club == "architecture"
        yield "clubs", [(f"{query} {club} club?", "pending_club" if pending else "Club"),
                        (action, "pending_club" if pending else "Student Affairs"), switch]
    for lead, program, question, switch in itertools.product(
            ("*Tell me about placements at SRU", "How are placements?", "Placements", "Tell me about placement",
             "What about placements?"), ("CSE", "ECE", "Civil", "Mechanical", "EEE"),
            ("How many job offers?", "How many paid internships?", "How many recruiters?", "Highest package in 2026?"),
            next_topics):
        value = placements.single_stat(question, "placements", structured=True).split("**")[1]
        yield "placements", [(lead, "poster"), (program, program), (question, value), switch]
    for prompt, ask, hours, switch in itertools.product(
            ("Rankings", "Show me rankings", "What are SRU rankings?", "NIRF rank", "SRU’s NIRF rank?"),
            ("What are the library timings?", "Library timings", "What are the library hours?", "Library hours?"),
            ("On Sundays?", "What about Sundays?", "Is it open on Sundays too?", "What about weekends?", "On weekends?"),
            next_topics):
        yield "switch", [(prompt, "- **"), (ask, "library"), (hours, "Sundays"), switch]


async def replay(shard=0, count=1):
    logging.disable(logging.CRITICAL)
    config.AGENT_UNDERSTANDING = False
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")
    tools._knowledge_search = None
    agent._lookup_exemplar_block = empty
    provider = Provider()
    agent.get_client = lambda *a, **kw: provider
    totals, failures, examples = Counter(), Counter(), {}
    for i, (group, turns) in enumerate(cases()):
        if i % count != shard:
            continue
        totals["sessions"] += 1
        sid = uuid.uuid4().hex
        if group == "score":
            await memory.update_profile(sid, name="Mahesh Kumar", phone="9876543210", welcome_actions_shown=True)
        for n, (message, expected) in enumerate(turns):
            source = "button" if message.startswith("*") else "typed"
            started = time.perf_counter()
            events = [e async for e in agent.run_agent(message.lstrip("*"), sid, "test", client=provider,
                                                       source=source, require_contact_details=True)]
            totals["wall_ms"] += round((time.perf_counter() - started) * 1000)
            done = events[-1]
            assert done["type"] == "done", (i, n)
            assert not any(t.get("is_action") for t in done.get("tools_used", []))
            answer = done["answer"]
            assert answer and answer == "".join(e["delta"] for e in events if e["type"] == "token"), (i, n)
            totals["turns"] += 1
            totals[source] += 1
            poster = any(c.get("poster") and c.get("highlights") for c in done.get("cards", []))
            match = poster if expected == "poster" else expected.casefold() in answer.casefold() and not poster
            if expected == "pending_club":
                match = (not poster and all(term in answer for term in (
                    "Architecture Club", "awaiting confirmation from SR University", "Student Affairs"))
                    and any(c["type"] == "counsellor_update" for c in done["cards"]))
            if not match:
                key = f"{group}-{n}-{expected}"
                failures[key] += 1
                examples.setdefault(key, i)
            provider.text_parts.clear()
    totals["provider_calls"] = provider.calls
    print(json.dumps(dict(totals=totals, misses=failures, first_case=examples)))


if __name__ == "__main__":
    asyncio.run(replay(*map(int, sys.argv[1:])))
