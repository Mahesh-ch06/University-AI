"""Synthetic multi-turn widget replay. Run from backend with PYTHONPATH=. No live APIs.

python scripts/eval_widget_journeys.py > /tmp/widget.jsonl
Compare the same ordered cases across revisions. Never commit transcripts. The
provider always declines, so this exercises source selection, fallbacks, state,
buttons and the calculator, not Gemini accuracy or concurrent serving capacity.
"""
import asyncio
import itertools
import json
import logging
import os
import sys
import uuid

# The real provider, database, CRM and vector callbacks are unnecessary here.
for key in ("REDIS_URL", "GEMINI_API_KEY", "GEMINI_API_KEYS", "GOOGLE_API_KEY", "LLM_API_KEY"):
    os.environ[key] = ""
os.environ["DATABASE_URL"] = "postgresql+asyncpg://localhost:1/synthetic"

from app.services import app_settings
from app.sru_agent import agent, config, memory, tools
from eval_conversation_quality import Provider, REFERRAL


# * denotes a structured button payload. Plain strings are typed turns.
BRANCHES = ("CSE", "ECE", "EEE", "Civil", "Mechanical", "BBA", "MBA", "BCA")
HOUSING = ("Hostel infrastructure", "girls hostel facilities?", "Hostel lo facilities enti?",
           "हॉस्टल में क्या सुविधाएं हैं?", "హాస్టల్ సౌకర్యాలు ఎలా ఉంటాయి?")
FACILITIES = ("Hot water timings?", "Is there Wi-Fi in the hostel?", "Study rooms?", "What about laundry?",
              "Show hostel room options", "CCTV in hostel?", "Mess food?", "Is there a wardrobe?")
MEALS = ("What time is dinner?", "Breakfast timings?", "What about lunch?", "Evening snacks?",
         "What about breakfast and lunch?", "Mess timings", "Is there non-veg food in the hostel?",
         "What time is dinner in the hostel?")
RECORD = ("*Tell me about placements at SRU", "How are placements at SRU?", "Placements", "placement record",
          "Can you give me an overview of placements?")
STATS = ("How many students were actually placed?", "How many job offers?", "Median salary?",
         "How many paid internships?", "Highest package in 2026?", "Are placements guaranteed?",
         "What about the average?", "How many recruiters?")
OTHER = ("Who are you?", "How do I apply for admission?", "What are the library timings?",
         "Is there a dance club?", "Can parents visit campus?", "Is there an ATM? Is there WiFi in the hostel?",
         "What is the attendance rule?", "No thanks, I don’t want a callback.")
GROUPS = {
    "branch": (RECORD, BRANCHES, STATS),
    "buttons": (RECORD, tuple("*" + b for b in BRANCHES),
                ("*Internships", "*Placement training", "*Highest package by year", "*Top recruiters",
                 "Average package?", "Is this on campus or off campus?", "Placement CGPA?", "I want hostel details")),
    "hostel": (HOUSING, FACILITIES, MEALS),
    "parent": (("I am a parent. Is the girls hostel safe?", "Hostel rooms for my son?", "Hostel amenities for my daughter",
                "Hostel safety and medical support", "How is the hostel food?"), FACILITIES, OTHER),
    "recruiters": (("Top packages", "Which companies recruit?", "Who hires the most students?",
                    "ప్లేస్‌మెంట్స్ లో ఏ కంపెనీలు వస్తాయి?", "प्लेसमेंट में कौन सी कंपनियां आती हैं?"),
                   ("As per selections", "By package?", "Highest package by year", "How many companies visited?",
                    "Are there internship opportunities?", "How do I prepare?", "Campus visit", "Hostel infrastructure"), STATS),
    "anonymous": (("*Calculate my scholarship", "*Special consideration", "How much is the fee for B.Tech CSE?",
                   "Hostel fees entha?", "MBA fees and scholarships?"),
                  ("I won’t give my number", "Skip", "No thanks", "I asked about placements, not fees",
                   "Hostel infrastructure", "Library hours?", "Can I visit SRU?", "Who are you?"), OTHER),
    "explorer": (("*Explore programs offered at SR University", "*Why should I choose SR University?",
                  "I saw an ad for SRU", "I don’t know which course to take", "I need a course with internships"),
                 ("*B.Tech", "What courses are there?", "I studied BiPC. Can I do CSE?", "What is IEP?",
                  "M.Tech", "Tell me about agriculture", "Clubs and events", "I want to join"), OTHER),
    "estimate": (tuple(f"My son got {n}% in Intermediate MPC." for n in (51, 55, 76, 92, 98)),
                 tuple(f"Calculate his {b} fee." for b in BRANCHES),
                 ("Include AC 3-sharing hostel", "No hostel, day scholar", "What if he gets 96%?",
                  "What if his EAPCET rank is 1500?", "My daughter wants BBA with 82% in CBSE.",
                  "Actually he wants ECE", "Show the full fee", "No, I meant placements, not fees.")),
}


def journeys():
    for group, choices in GROUPS.items():
        for a, b, c in itertools.product(*choices):
            yield group, [a, "*Yes", b, c] if group == "branch" else [a, b, c]


async def empty(*args, **kwargs):
    return ""


async def replay(shard, count):
    logging.disable(logging.CRITICAL)
    config.AGENT_UNDERSTANDING = False
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="next_steps", fee_questions="evaluate_first")
    tools._knowledge_search = None
    agent._lookup_exemplar_block = empty
    provider = Provider()
    agent.get_client = lambda *a, **kw: provider
    for i, (group, turns) in enumerate(journeys()):
        if i % count != shard:
            continue
        sid, conv = uuid.uuid4().hex, "synthetic"
        if group == "estimate":
            await memory.update_profile(sid, name="Test Parent", phone="9876543210")
        for step, turn in enumerate(turns, 1):
            origin = "button" if turn.startswith("*") else "typed"
            msg = turn.lstrip("*")
            calls = provider.calls
            events = [e async for e in agent.run_agent(msg, sid, conv, client=provider, source=origin,
                                                       require_contact_details=True)]
            done = events[-1]
            assert done["type"] == "done", (i, step, done["type"])
            assert not any(t.get("is_action") for t in done.get("tools_used", []))
            cards = done.get("cards") or []
            guide = next((c for c in cards if c["type"] == "campus_guide"), {})
            groups = guide.get("groups") or []
            first = groups[guide["initial"]]["items"][0] if groups else ""
            state = await memory.get_conversation_state(sid, conv)
            print(json.dumps(dict(case=i, group=group, step=step, source=origin, question=msg,
                answer=done["answer"], suggestions=done.get("suggestions", []), cards=[c["type"] for c in cards],
                guide=guide.get("topic"), first=first.get("title") if isinstance(first, dict) else first,
                program=state.get("active_program"), topic=state.get("active_topic"),
                calls=provider.calls - calls, raw_referral=REFERRAL in done["answer"],
                stream_matches="".join(e["delta"] for e in events if e["type"] == "token") == done["answer"]),
                ensure_ascii=False))
            provider.text_parts.clear()


if __name__ == "__main__":
    asyncio.run(replay(*(map(int, sys.argv[1:]) if len(sys.argv) > 1 else (0, 1))))
