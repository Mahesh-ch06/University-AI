"""Replay 12 synthetic student journeys. Print aggregate counts only.

Run with PYTHONPATH=. from backend. The asterisk marks an in-chat button.
The provider deliberately declines every request. See docs/107-companion-conversation.md.
"""
import asyncio
import json
import logging
import statistics
import time

# Use the same offline database, API and memory isolation as the widget replay.
from eval_widget_journeys import Provider, REFERRAL, agent, app_settings, config, empty, memory, tools


JOURNEYS = [['I got 92% in CBSE. What scholarship can I get for B.Tech CSE?',
  'How much do I pay after the scholarship?',
  'What about hostel?',
  'I want ECE instead',
  'What scholarship can I get?'],
 ['*Calculate my scholarship',
  '*B.Tech CSE',
  '*CBSE',
  '*Completed 12th',
  '92%',
  'No special concessions',
  'No hostel'],
 ['How much scholarship will I get with 92% in CBSE?',
  'CSE',
  'What is the fee after scholarship?',
  'What about hostel?',
  'Thank you'],
 ['*Explore programs offered at SR University',
  '*B.Tech',
  '*B.Tech CSE',
  '*Placements',
  '*Placement training',
  '*Internships'],
 ['*Tell me about placements at SRU',
  '*Yes',
  '*ECE',
  '*Placement training',
  '*Highest package by year',
  'How many companies?'],
 ['*Why should I choose SR University?',
  'I want B.Tech CSE',
  'What about hostel?',
  'What are the hostel facilities?',
  'Do you have WiFi?',
  'I need an education loan'],
 ['Hi',
  'How many startups has SRiX supported?',
  'What are the admission requirements?',
  'I got 85% in CBSE. What scholarship can I get?',
  'Thank you'],
 ['My son got 92% in Intermediate MPC.',
  'Calculate his CSE fee.',
  'Include AC 3-sharing hostel',
  'What if he gets 96%?',
  'My daughter wants BBA with 82% in CBSE.'],
 ['*Calculate my scholarship', '*B.Tech CSE', '*TS Intermediate', '*Completed 12th', '950 out of 1000'],
 ['I have 92% in CBSE and want B.Tech CSE.',
  'What is the scholarship?',
  'What about placements?',
  'What about hostel?',
  'How much scholarship will I get?'],
 ['I want CSE', '*Scholarships', '*CBSE', '*Completed 12th', '92%', 'What happens next?'],
 ['How many recruiters?',
  "What is SRU's NIRF ranking?",
  'How do I apply?',
  'What are the library timings?',
  'What about the bus?',
  'Do I have to pay now?']]


async def replay():
    logging.disable(logging.CRITICAL)
    config.AGENT_UNDERSTANDING = False
    app_settings.set_for_tests(ai_answers=True, suggestion_chips="next_steps", fee_questions="evaluate_first")
    tools._knowledge_search = None
    agent._lookup_exemplar_block = empty
    provider = Provider()
    agent.get_client = lambda *a, **kw: provider
    elapsed = []
    duplicates = referrals = generic = mismatches = 0
    for case, questions in enumerate(JOURNEYS):
        sid = f"converseglobal{case}"
        await memory.update_profile(sid, name="Mahesh Kumar", phone="9876543210", welcome_actions_shown=True)
        previous = None
        for raw in questions:
            start = time.perf_counter()
            events = [e async for e in agent.run_agent(
                raw.lstrip("*"), sid, "global", client=provider, require_contact_details=True,
                source="button" if raw.startswith("*") else "typed")]
            elapsed.append((time.perf_counter() - start) * 1000)
            if events[-1]["type"] != "done" or not events[-1].get("answer"):
                raise RuntimeError(f"Missing answer in journey {case}")
            answer = events[-1]["answer"]
            duplicates += answer == previous
            referrals += REFERRAL in answer
            generic += "I can't confirm that detail" in answer
            mismatches += "".join(e["delta"] for e in events if e["type"] == "token") != answer
            previous = answer
            provider.text_parts.clear()
    print(json.dumps(dict(turns=len(elapsed), scripted_calls=provider.calls, input_text_chars=provider.inputs,
                          duplicates=duplicates, raw_referrals=referrals, generic_gap=generic,
                          stream_mismatches=mismatches, median_ms=round(statistics.median(elapsed), 2))))


if __name__ == "__main__":
    asyncio.run(replay())
