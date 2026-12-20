"""Offline conversation evaluation using only synthetic inputs and a scripted non-answer.

Run from backend with PYTHONPATH=. See docs/100-conversation-quality-dec-2026.md.
Counts application behaviour, not a provider's quality, token bill or network latency.
"""
import argparse
import asyncio
import hashlib
import json
import logging
import os
import statistics
import time
import uuid
from pathlib import Path

if __name__ == "__main__":
    for key in ("GEMINI_API_KEY", "LLM_API_KEY", "REDIS_URL"):
        os.environ[key] = ""

from google.genai import types
from app.services import app_settings
from app.sru_agent import agent, config, memory, tools

REFERRAL = "Official university records do not specify this. Please contact the Admissions Office."


class Provider:
    def __init__(self):
        self.aio = self.models = self
        self.calls = self.inputs = self.outputs = 0
        self.text_parts = []

    async def generate_content(self, model, contents, config):
        self.calls += 1
        parts = [config.system_instruction or "", *(p.text or "" for c in contents for p in c.parts)]
        self.text_parts.extend(parts)
        self.inputs += sum(map(len, parts))
        self.outputs += len(REFERRAL)
        return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text=REFERRAL)]))])


# Each turn has one externally checkable expectation. No model judges its own reply.
CASES = [
    [
        ("My son got 94% in Inter. Calculate his B.Tech CSE fee with AC 3-sharing hostel.",
         ("₹1,19,000", "₹1,45,000", "₹20,000")),
        ("Actually, what if he gets 51% in Inter and a 45,000 rank in EAPCET? What will his CSE fee be?", ("55%", "51%")),
        ("Where is the Mechanical Engineering block located on campus?", ("mechanical", "campus map")),
        ("Now show me the fee again if he gets a 1,500 rank in EAPCET.", ("₹1,36,000", "CSE")),
        ("Wait—what if I'm asking for my daughter who wants BBA with 82% in CBSE?", ("BBA", "82%")),
        ("I want to visit the campus this Saturday.", ("Saturday", "confirm")),
        ("How many students are in the CSE department?", ("CSE", "intake", "enrolment")),
        ("No, I don't want a hostel, tell me the day scholar bus fee.", ("confirmed",)),
    ], [
        ("Is there a gym inside the girls' hostel?",
         ("trainers", "awaiting confirmation from SR University", "inside", "warden")),
        ("No, inside the building itself?", ("warden", "building")),
        ("If my child joins 2+2 IEP and gets a US visa rejection in 3rd year, will their 2 years be wasted?",
         ("credits", "fees", "graduation")),
        ("What is the difference between 2+2, 3+1, and 2+2+1 in IEP? Which one is cheapest?",
         ("2+2+1", "living expenses", "partner tuition")),
        ("Anna, IEP teeskuni 3rd year lo US vellakapothe regular CSE loki marchukonocha? Fee difference untunda?",
         ("credits", "fees")),
        ("Does SRU have caste-based fee reimbursement for Telangana and Andhra Pradesh students?",
         ("epass", "Andhra Pradesh", "admission route")),
        ("If a student has 95% in Inter, a national-level sports achievement and is an only girl child from Telangana, "
         "how much discount will she get?", ("Which programme",)),
        ("What if she gets 98% in Inter and is an only girl child? Does she get ₹1,51,000 off?", ("Which programme",)),
    ], [
        ("My son has 94% in Inter MPC and wants CSE.", ("CSE", "94%")),
        ("మా అబ్బాయికి 98% వస్తే ఫీజు ఎంత?", ("CSE", "₹1,36,000")),
        ("Meri beti 82% CBSE BBA", ("BBA", "82%")),
        ("माझ्या मुलाला 95% मिळाले तर फी किती?", ("CSE", "₹1,02,000")),
        ("Maa abbayi fee entha?", ("CSE", "₹1,02,000")),
    ], [
        ("Is there an ATM? Is there WiFi in the hostel?", ("ATM", "Wi-Fi")),
        ("Hostel lo gym unda mariyu library eppudu open avutundi?", ("gym", "library")),
        ("What is the attendance rule? What about weekend library access?", ("75%", "Sundays")),
    ],
]


async def run(repeat, tokenizer=None):
    logging.disable(logging.CRITICAL)
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="questions_only", fee_questions="evaluate_first")
    config.AGENT_UNDERSTANDING = False
    tools._knowledge_search = None

    async def empty(*args, **kwargs):
        return ""

    agent._lookup_exemplar_block = empty
    script = Provider()
    agent.get_client = lambda *a, **kw: script
    elapsed, failed = [], []
    actions = referrals = passed = 0
    start_cpu = time.process_time()
    for iteration in range(repeat):
        for case, rows in enumerate(CASES, start=1):
            sid = uuid.uuid4().hex
            await memory.update_profile(sid, name="Test Parent", phone="9876543210", welcome_actions_shown=True)
            for number, (msg, expected) in enumerate(rows, start=1):
                before = time.perf_counter()
                events = [e async for e in agent.run_agent(msg, sid, "test", client=script, source="typed",
                                                         require_contact_details=True)]
                elapsed.append(1000 * (time.perf_counter() - before))
                done = events[-1]
                if done["type"] != "done":
                    raise RuntimeError(f"Offline test did not finish at {case}.{number}")
                body = done["answer"].casefold()
                actions += sum(bool(e.get("is_action")) for e in done.get("tools_used", []))
                referrals += int(REFERRAL.casefold() in body)
                matched = all(word.casefold() in body for word in expected)
                if "awaiting confirmation from SR University" in expected:
                    matched = matched and any(c["type"] == "counsellor_update" for c in done["cards"])
                if matched:
                    passed += 1
                else:
                    failed.append(f"{iteration+1}/{case}.{number}")
    cpu_seconds = round(time.process_time()-start_cpu, 3)
    proxy = {}
    if tokenizer:
        # Optional measurement on synthetic text, outside turn timings. No downloads.
        import sentencepiece
        data = Path(tokenizer).read_bytes()
        if hashlib.sha256(data).hexdigest() != "1299c11d7cf632ef3b4e11937501358ada021bbdf7c47638d13c0ee982f2e79c":
            raise ValueError("Use the Gemma 3 cleaned tokenizer pinned by google-genai.")
        sp = sentencepiece.SentencePieceProcessor(model_proto=data)
        proxy = dict(gemma3_input_tokens=sum(len(sp.encode(s)) for s in script.text_parts if s),
                     gemma3_output_tokens=script.calls * len(sp.encode(REFERRAL)))
    print(json.dumps(dict(turns=len(elapsed), scripted_calls=script.calls, passed=passed, failures=failed,
                          bare_referrals=referrals, external_actions=actions, input_text_chars=script.inputs,
                          output_text_chars=script.outputs, median_ms=round(statistics.median(elapsed), 2),
                          p95_ms=round(sorted(elapsed)[int(0.95 * (len(elapsed)-1))], 2),
                          cpu_seconds=cpu_seconds, **proxy), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, choices=range(1, 101), default=1)
    parser.add_argument("--tokenizer", help="Local Gemma 3 model for optional text-only token estimates")
    args = parser.parse_args()
    asyncio.run(run(args.repeat, args.tokenizer))
