"""Offline replay. Run with PYTHONPATH=. from either backend checkout.

This uses a scripted client to isolate the application. It cannot measure model quality,
real tokens, provider latency or throughput. Only synthetic state and counters are emitted.
"""
import argparse
import asyncio
import json
import logging
import os
import statistics
import time
import uuid

# Standalone test process only. Prevent accidental use of configured credentials or Redis.
if __name__ == "__main__":
    for key in ("GEMINI_API_KEYS", "GOOGLE_API_KEY", "GEMINI_API_KEY", "LLM_API_KEY", "REDIS_URL"):
        os.environ[key] = ""

from app.sru_agent import agent, config, memory
from app.services import app_settings
from tests.test_v411_fee_evaluation_agent import CountingModel


class Script(CountingModel):
    chars = 0

    async def generate_content(self, model, contents, config):
        self.chars += len(str(getattr(config, "system_instruction", "") or ""))
        self.chars += sum(len(p.text or "") for c in contents for p in c.parts)
        return await super().generate_content(model, contents, config)


# message, expected active owner, selected programme, confirmed percent, additional check
CSE = "btech_cse"
SON = "My son has 94% in Inter MPC and wants CSE."
BASE = [
    [(SON, "son", CSE, 94, ""),
     ("Where is the Mechanical Engineering block?", "son", CSE, 94, "detour"),
     ("Calculate his fee again with a 1,500 EAPCET rank", "son", CSE, 94, "temporary"),
     ("My daughter has 82% in CBSE and wants BBA.", "daughter", "bba", 82, "daughter"),
     ("Calculate her fee", "daughter", "bba", 82, ""),
     ("What about my son's previous fee?", "son", CSE, 94, "return")],
    [(SON, "son", CSE, 94, ""),
     ("What if he scores 98%?", "son", CSE, 94, "temporary"),
     ("Actually, he scored 91%.", "son", CSE, 91, ""),
     ("MBA placements?", "son", CSE, 91, "detour"),
     ("Compare ECE and Civil Engineering", "son", CSE, 91, "detour"),
     ("I changed my mind. He wants ECE instead.", "son", "btech_ece", 91, "")],
    [(q, None, None, None, "narrow") for q in [
        "Is there a gym inside the girls' hostel?", "Is there a gym inside the girls' hostel?",
        "How many students study CSE?", "Where is the Civil Engineering lab?"]],
    [("My son has 94% in Inter. Can he get CSE, what scholarship will he get, how much will AC hostel cost "
      "and can we visit this Saturday?", "son", CSE, 94, "multi")],
    [("My son got 94% in Inter MPC and has EAPCET rank 1500, he wants CSE", "son", CSE, 94, "rank"),
     ("My daughter got 82% in CBSE and wants BBA", "daughter", "bba", 82, "daughter"),
     ("His fee?", "son", CSE, 94, "rank"),
     ("Her fee?", "daughter", "bba", 82, "daughter")],
    [("Can I get CSE with 93% in CBSE MPC?", "self", CSE, 93, ""),
     ("What if I get 98%?", "self", CSE, 93, "temporary"),
     ("Where are the MBA classrooms?", "self", CSE, 93, "detour"),
     ("Show my previous fee", "self", CSE, 93, "return")],
]
EXTRA = [
    [("My niece scored 84% in CBSE and wants BCA.", "niece", "bca", 84, ""),
     ("Can you describe the Mechanical labs?", "niece", "bca", 84, "detour"),
     ("Supposing she scored 99%?", "niece", "bca", 84, "temporary"),
     ("My nephew got 79% in Inter MPC and is applying for EEE.", "nephew", "btech_eee", 79, ""),
     ("What does my niece pay?", "niece", "bca", 84, "return")],
    [("My first daughter has 88% in Inter MPC and wants ECE", "daughter_1", "btech_ece", 88, ""),
     ("My second daughter got 96% in Inter MPC and wants ECE", "daughter_2", "btech_ece", 96, ""),
     ("Where is BBA taught?", "daughter_2", "btech_ece", 96, "detour"),
     ("What is the first daughter's fee?", "daughter_1", "btech_ece", 88, "return")],
    [("Mera beta CBSE 78% BBA", "son", "bba", 78, ""),
     ("BCA labs kahan hain?", "son", "bba", 78, "detour"),
     ("Maa ammayi CBSE 96% MPC ECE", "daughter", "btech_ece", 96, ""),
     ("What if she gets 91% instead?", "daughter", "btech_ece", 96, "temporary"),
     ("Mere bete ki fee?", "son", "bba", 78, "return")],
]


async def empty(*args, **kwargs):
    return ""


async def run(cases, repeat):
    logging.disable(logging.CRITICAL)
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="questions_only", fee_questions="evaluate_first")
    config.AGENT_UNDERSTANDING = False
    agent._hybrid_handbook_context = agent._lookup_exemplar_block = empty
    script = Script()
    agent.get_client = lambda *a, **kw: script
    times, checks, rows = [], {}, []

    def record(label, result):
        total = checks.setdefault(label, [0, 0])
        total[0] += int(bool(result))
        total[1] += 1

    for run_id in range(repeat):
        for case, turns in enumerate(cases):
            sid = uuid.uuid4().hex
            await memory.update_profile(sid, name="Test Parent", phone="9876543210", welcome_actions_shown=True)
            for n, (msg, who, course, pct, tag) in enumerate(turns):
                start = time.perf_counter()
                events = [e async for e in agent.run_agent(msg, sid, "test", client=script,
                          require_contact_details=True, source="typed")]
                times.append(1000 * (time.perf_counter() - start))
                done = events[-1]
                if done["type"] != "done":
                    raise RuntimeError(f"replay failed at conversation {case+1}, turn {n+1}")
                st = await memory.get_conversation_state(sid, "test")
                owner = st.get("active_applicant", "self")
                profile = await memory.get_profile(sid) if owner == "self" else st.get("applicant_details") or {}
                program, mark, rank = st.get("active_program"), profile.get("percent"), profile.get("eapcet_rank")
                cards = [c["type"] for c in done.get("cards", [])]
                answer = done["answer"]
                ok = (owner, program, mark) == (who, course, pct)
                if who:
                    record("programme", program == course)
                    record("marks", mark == pct)
                    if who != "self":
                        record("named_owner", owner == who)
                    record("complete_context", ok)
                if tag in ("detour", "return"):
                    record("restored_course_and_mark", program == course and mark == pct)
                if tag == "temporary":
                    record("preserved_mark_and_rank", mark == pct and not rank)
                if tag in ("rank", "daughter"):
                    record("owner_and_rank", ok and (rank == 1500 if tag == "rank" else not rank))
                if tag == "narrow":
                    record("no_unrelated_widget", not set(cards).intersection(
                        {"hostel_facilities", "campus_tour", "video_recommendations"}))
                if tag == "multi":
                    record("all_four_parts", all(t in answer for t in ("55%", "MPC", "30%", "₹1,35,000", "Saturday")))
                if not run_id:
                    rows.append(dict(case=case+1, turn=n+1, tag=tag, owner=owner, programme=program, percent=mark,
                                     rank=rank, cards=cards, correct=ok if who else None))
    print(json.dumps(dict(conversations=len(cases), repeat=repeat, turns=len(times), checks=checks, rows=rows,
                          calls=script.calls, prompt_text_chars=script.chars, median_ms=round(statistics.median(times), 2),
                          p95_ms=round(sorted(times)[int(0.95 * (len(times)-1))], 2)), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--extra", action="store_true")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    asyncio.run(run(EXTRA if args.extra else BASE, args.repeat))
