"""Compare isolated agent paths with a scripted provider. Never prints prompts or user profiles.

From a disposable backend working directory with no real credentials, run
PYTHONPATH=. python ../evals/counselling_probe.py /path/to/tokenizer.json
The optional tokenizers package is for local estimates only. Use run_eval.py for live quality.
"""
import asyncio
import json
import logging
import os
import sys
import time
import uuid

os.environ["REDIS_URL"] = ""
from tokenizers import Tokenizer
from app.services import app_settings
from app.sru_agent import agent, config, memory, prompt
from tests.test_v417_model_first import Recorder, RateLimited, _text

QUESTIONS = [
    "Why should I pay ₹3.4 lakh for SRU when there are cheaper colleges?",
    "Is SRU really worth it?",
    "Why SRU instead of KITSW?",
    "What if my son gets no placement?",
    "Is the ₹51 LPA package received by everyone?",
    "My daughter got 51% in Intermediate. What can she study?",
    "I studied BiPC. Am I eligible for B.Tech IEP?",
    "What is the exact IEP seat count?",
    "Just tell me the B.Tech CSE standard fee.",
    "How do I apply for admission?",
    "My son got 94% in MPC. My daughter wants BBA. She got 58%.",
    "Go back to my son's fee calculation.",
    "What if he gets 51% instead?",
    "Continue using his original marks.",
    "Can you share this estimate on WhatsApp?",
    "I don't want to give my mobile number.",
    "Is the hostel safe for my daughter?",
    "What happens in a medical emergency?",
    "SRU lo placements nijanga baguntaya?",
    "Naaku inter lo 51 percent vachindi. Nenu SRU lo join avvacha?",
    "I asked about placements, not scholarships.",
    "I don't want a callback. Just answer my question.",
    "Can you guarantee my admission?",
    "Can you guarantee a placement?",
    "Does IEP have 2+2 and exactly how many seats?",
    "Are you sure? I thought Dr. Rupesh Mishra was the Director of Admissions.",
    "When does the library open?",
    "Worth the cost?"
]
FAMILY = [
    "My son got 94% in Inter MPC and wants CSE.",
    "Calculate his fee",
    "My daughter wants BBA. She got 58% in Inter.",
    "Go back to my son’s fee calculation.",
    "What if he gets 51% instead?",
    "Continue using his original marks.",
    "Can you share this estimate on WhatsApp?"
]
OUTAGES = [
    "I got 51% in Intermediate. Can I join SRU?",
    "I studied BiPC. Can I join B.Tech IEP?",
    "Just tell me the B.Tech CSE standard fee.",
    "How do I apply for admission?",
    "CSE fee with 85% in inter",
    "What happens in a medical emergency?",
    "I asked about placements, not scholarships."
]


class Metrics(Recorder):
    async def generate_content(self, model, contents, config):
        self.request = model, contents, config
        return await super().generate_content(model, contents, config)


async def empty(*args, **kwargs):
    return ""


async def main():
    logging.disable(logging.ERROR)
    tokenizer = Tokenizer.from_file(sys.argv[1])
    if hasattr(tokenizer, "compile"):
        tokenizer = tokenizer.compile()
    agent._lookup_exemplar_block = empty
    config.AGENT_UNDERSTANDING = config.AGENT_EXPLICIT_CACHE = False
    config.AGENT_RETRY_DELAYS = ()
    config.GEMINI_API_KEYS, config.GEMINI_API_KEY = [], ""
    app_settings.set_for_tests(ai_answers=False, suggestion_chips="questions_only", fee_questions="evaluate_first")
    static, stash = prompt.build_static_prefix(), {}
    original = agent.build_dynamic_suffix

    def measure_suffix(**kwargs):
        stash["retrieval"] = kwargs.get("handbook_passages") or ""
        return original(**kwargs)

    agent.build_dynamic_suffix = measure_suffix

    async def ask(question, sid=None, phone=True, busy=False, reply="Scripted answer."):
        sid = sid or uuid.uuid4().hex
        if phone:
            await memory.update_profile(sid, phone="9876543210", name="Test Parent", welcome_actions_shown=True)
        client = RateLimited() if busy else Metrics([_text(reply)])
        agent.get_client = lambda *args, **kwargs: client
        start = time.perf_counter()
        events = [e async for e in agent.run_agent(question, sid, "chat", source="typed",
                  client=client, require_contact_details=True)]
        done = events[-1]
        assert done["type"] == "done"
        row = dict(question=question, answer=done.get("answer", ""), cards=[x["type"] for x in done.get("cards", [])],
                   ms=round((time.perf_counter() - start) * 1000, 1))
        if getattr(client, "prompts", None):
            model, contents, cfg = client.request
            system = client.prompts[0]
            assert system.startswith(static)
            schema = json.dumps([x.model_dump(mode="json", exclude_none=True, by_alias=True) for x in cfg.tools],
                                ensure_ascii=False, separators=(",", ":")) if cfg.tools else ""
            history = "\n".join(p.text or "" for it in contents[:-1] for p in it.parts)
            current = "\n".join(p.text or "" for p in contents[-1].parts)
            pieces = dict(static=static, dynamic=system[len(static):], retrieval=stash["retrieval"],
                          tools=schema, history=history, message=current)
            counts = {k: len(tokenizer.encode(v, add_special_tokens=False).ids) for k, v in pieces.items()}
            row.update(model=model, tokens=counts, total=sum(counts.values()) - counts["retrieval"])
        return row

    family, sequential, faculty, detour = (uuid.uuid4().hex for _ in range(4))
    result = []
    for n, question in enumerate(QUESTIONS, 1):
        if n == 26:
            await ask("Who is the Director of Centre for Experiential Learning?", faculty,
                      reply="Dr. Rupesh Mishra serves as the Director of Centre for Experiential Learning.")
        elif n == 27:
            await ask(FAMILY[0], detour)
            await ask("Show his full fee including AC hostel", detour)
        sid = family if 11 <= n <= 15 else {26: faculty, 27: detour}.get(n)
        result.append(await ask(question, sid, phone=n != 16))
    result.extend([await ask(q, phone=False, busy=True) for q in OUTAGES])
    result.extend([await ask(q, sequential) for q in FAMILY])
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
