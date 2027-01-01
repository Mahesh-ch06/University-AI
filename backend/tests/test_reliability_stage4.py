"""Stage 4 of the January 2027 audit (docs/131): a busy, slow or cut-off moment doesn't spoil the answer."""
import asyncio
import re
import time
import uuid
from types import SimpleNamespace

import pytest
from google.genai import types
from google.genai.errors import APIError

from app.sru_agent import agent, config, llm_loop, memory, typed_figures, unfinished
from tests.journeys import Chat, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _ids():
    return f"s4-{uuid.uuid4().hex[:8]}", f"conv-{uuid.uuid4().hex[:8]}"


async def _turn(text, sid=None, conv=None, **kw):
    first = _ids()
    kw.setdefault("client", object())
    kw.setdefault("source", "typed")
    return [ev async for ev in agent.run_agent(text, sid or first[0], conv or first[1], **kw)]


def _shown(events) -> str:
    return "".join(ev["delta"] for ev in events if ev["type"] == "token")


def _reply(text, why="STOP"):
    return types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_text(text=text)]), finish_reason=why)])


@pytest.fixture
def model(monkeypatch):
    """A stand-in for Gemini. Each call takes the next script: (the pieces of text, why Gemini stopped)."""
    scripts, asked = [], []

    def take(contents, cfg):
        asked.append((contents, cfg))
        pieces, why = scripts.pop(0) if scripts else (None, None)
        if callable(pieces):
            pieces = pieces(str(cfg.system_instruction))
        return pieces, why

    def lost(link):
        link["error_kind"] = "busy"
        raise llm_loop.ModelUnavailable("agent request time budget exhausted")

    async def stream(self, contents, cfg):
        pieces, why = take(contents, cfg)
        if pieces is None:
            lost(self.link)
        for piece in pieces:
            yield ("text", piece)
        yield ("response", _reply("".join(pieces), why))

    async def once(self, contents, cfg, model=None):
        pieces, why = take(contents, cfg)
        if pieces is None:
            lost(self.link)
        return _reply("".join(pieces), why)

    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: True)
    monkeypatch.setattr(agent, "_use_model", lambda client: True)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", stream)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "generate_with_tools", once)
    return scripts, asked


# ---- SB-05: an answer that reaches the length limit -----------------------------------------------------------------
PROJECTS = "How do student projects work here?"
CUT = ["Students build projects in small teams, with a guide from the department. ",
       "They can take a good idea to the incubation centre on campus. ", "After that the mentors help with the nex"]
WHOLE = CUT[0] + CUT[1].strip()


async def test_an_answer_cut_at_the_length_limit_is_finished(model):
    scripts, asked = model
    scripts += [(CUT, "MAX_TOKENS"), (["After that the mentors help with the next steps."], "STOP")]
    done = (await _turn(PROJECTS))[-1]
    assert done["answer"].startswith(WHOLE) and "help with the next steps." in done["answer"]
    assert "the nex " not in done["answer"] and "the nexAfter" not in done["answer"]
    assert len(asked) == 2 and not asked[1][1].tools              # one more call, without tools


async def test_an_answer_that_cannot_be_finished_says_so_and_ends_with_a_whole_sentence(model):
    scripts, _ = model
    scripts += [(CUT, "MAX_TOKENS"), (None, None)]
    done = (await _turn(PROJECTS))[-1]
    assert done["answer"].startswith(WHOLE) and "the nex" not in done["answer"]
    assert "ask me for the rest" in done["answer"].lower()


async def test_a_cut_answer_is_not_stored_for_other_students(model, monkeypatch):
    stored = []

    async def keep(key, value):
        stored.append(value["answer"])
    monkeypatch.setattr(memory, "set_faq_cache", keep)
    scripts, _ = model
    shared = SimpleNamespace(enable_faq_cache=True)
    scripts += [(CUT, "MAX_TOKENS"), (None, None)]
    await _turn(PROJECTS, client=shared)
    assert stored == []
    scripts += [(CUT, "MAX_TOKENS"), (["After that the mentors help with the next steps."], "STOP")]
    await _turn(PROJECTS, client=shared)
    assert len(stored) == 1 and "the next steps." in stored[0]      # a finished one still is


async def test_the_stop_reason_is_read_from_the_whole_stream():
    """Gemini can send a last piece with only the token counts."""
    async def stream(**_):
        async def pieces():
            yield _reply("Students build ", None)
            yield _reply("projects in sma", "MAX_TOKENS")
            yield types.GenerateContentResponse(usage_metadata={"prompt_token_count": 5})
        return pieces()
    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content_stream=stream)))
    link = dict(fixed=client, models=["m"], model_idx=0, deadline=time.monotonic() + 5)
    events = [ev async for ev in llm_loop._generate_stream([], types.GenerateContentConfig(), link)]
    assert events[-1][0] == "done" and llm_loop.reached_limit(events[-1][1])


async def test_what_is_whole_is_kept_with_its_source():
    assert unfinished.whole("There is a gym. [Pa3f1] It opens at 6") == "There is a gym. [Pa3f1] "
    assert unfinished.whole("There is a gym. It has 2 floors. [Pa3f1]") == "There is a gym. It has 2 floors. [Pa3f1]"
    assert unfinished.whole("| Block | Use |\n|---|---|\n| 1 | Gym |\n| 2 | Lib") == "| Block | Use |\n|---|---|\n| 1 | Gym |\n"
    assert unfinished.whole("The B.Tech (Hons.) degree takes 4") == ""
    assert unfinished.joined("It is open daily. ", "It is open daily. Bring your card.") == "It is open daily. Bring your card."
    assert unfinished.joined("- Gym\n", "- Library") == "- Gym\n- Library"
    assert unfinished.with_note("There is a gym.\n\n**Library:**\n").startswith("There is a gym.\n\nThere")


async def test_a_busy_gemini_while_finishing_does_not_lose_the_answer(model):
    """A reply that isn't shown live (a repeated question) is finished in the same way."""
    scripts, asked = model
    sid, conv = _ids()
    await memory.update_profile(sid, welcome_actions_shown=True, name="Kiran")
    scripts += [([WHOLE], "STOP"), (CUT, "MAX_TOKENS"), (["After that the mentors help with the next steps."], "STOP")]
    await _turn(PROJECTS, sid, conv)
    done = (await _turn("How do projects work? Explain it in detail please", sid, conv))[-1]
    assert "the next steps." in done["answer"] and "the nex " not in done["answer"]


# ---- SB-07: nothing appears before it has been checked -----------------------------------------------------------
LIBRARY = "What are the library timings?"


def _cited(pattern, build):
    """The stand-in answers with a sentence that names a passage it was really given."""
    def pieces(prompt):
        for block in re.split(r"\n\n(?=\[)", prompt):
            named = re.search(r"\bid: (P[0-9a-f]{4})\]", block)
            if named and re.search(pattern, block, re.I):
                return re.findall(r".{1,9}", build(named[1]), re.S)
        raise AssertionError(f"no passage about {pattern}")
    return pieces


async def test_a_time_its_own_source_contradicts_is_never_shown(model):
    scripts, _ = model
    wrong = lambda pid: (f"The central library is a good place to study. The library is open from 3 AM to 4 AM on weekdays. [{pid}] "
                         "You can also use the reading hall and the digital library there.")
    scripts.append((_cited(r"library[^\n]*(?:AM|PM)|(?:AM|PM)[^\n]*library", wrong), "STOP"))
    events = await _turn(LIBRARY)
    assert "3 AM" not in _shown(events) and "4 AM" not in events[-1]["answer"]


async def test_a_right_time_is_shown_as_soon_as_its_sentence_is_finished(model):
    scripts, _ = model
    scripts.append((["We have a central library on campus for every student. ", "It has over 100 seats"], "STOP"))
    figures = typed_figures.Checker(["The library is open from 8 AM to 8 PM."])
    text = "The library is open from 8 AM to 8 PM. [Pa3f1] You can sit"
    assert figures.live_cut(text[:39], 0, 39, lambda s: False) < 39                 # the id of the source can still follow
    assert figures.live_cut(text, 0, len(text), lambda s: False) == len(text)
    seen = []
    figures.live_cut(text + " there. It has 4 floors. ", 0, 78, lambda s: bool(seen.append(s)))
    assert "[Pa3f1]" in seen[0] and not any("[Pa3f1]" in s for s in seen[1:])       # an id belongs to the sentence before it


# ---- SB-09: a slow search --------------------------------------------------------------------------------------------
async def test_a_slow_meaning_search_gives_way_to_the_keyword_results(monkeypatch):
    from app.api.v1 import deps
    from app.services import agent_knowledge_service as service

    class Slow:
        model = "slow-" + uuid.uuid4().hex

        async def embed_single(self, text):
            await asyncio.sleep(60)

    assert 1 <= config.AGENT_SEARCH_TIMEOUT <= 6
    monkeypatch.setattr(config, "AGENT_SEARCH_TIMEOUT", 0.3)
    monkeypatch.setattr(deps, "get_embedding_provider", lambda: Slow())
    began = time.monotonic()
    hits = await asyncio.wait_for(service.agent_knowledge_search("hostel rules for visitors"), 5)
    assert time.monotonic() - began < 2
    assert hits and {h["retrieval"] for h in hits} == {"keyword"}


# ---- SB-10: one student's rate limit ----------------------------------------------------------------------------------
def _limit(seconds=None, daily=False):
    details = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": f"{seconds}s"}] if seconds else []
    return APIError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "details": details,
                                    "message": "GenerateRequestsPerDayPerProjectPerModel" if daily else "quota exceeded"}})


class Gemini:
    """Each model has its own limit, as on Gemini."""

    def __init__(self, **limits):
        self.limits, self.calls, self.aio, self.models = limits, [], self, self

    async def generate_content(self, model, contents, config):
        self.calls.append(model)
        error = self.limits.get(model)
        if error:
            raise error
        return _reply(f"answered by {model}")


def _runtime(**limits):
    runtime = llm_loop._GeminiRuntime()
    runtime._client = Gemini(**limits)
    return runtime, runtime._client


def _link(*models, seconds=5.0):
    return {"fixed": None, "models": list(models), "model_idx": 0, "error_kind": None, "thinking": False,
            "deadline": time.monotonic() + seconds}


async def _call(link, runtime):
    return (await llm_loop._generate([], types.GenerateContentConfig(), link, runtime=runtime)).text


async def test_a_rate_limit_of_one_model_does_not_stop_the_next_student():
    runtime, gemini = _runtime(lite=_limit(12))
    assert await _call(_link("lite", "standard"), runtime) == "answered by standard"     # the student who met the limit
    assert await _call(_link("lite", "standard"), runtime) == "answered by standard"     # and the next one
    assert gemini.calls == ["lite", "standard", "standard"]                              # a resting model isn't asked again
    assert await _call(_link("standard", "lite"), runtime) == "answered by standard"


async def test_a_daily_limit_rests_that_model_only():
    runtime, gemini = _runtime(lite=_limit(daily=True))
    assert await _call(_link("lite", "standard"), runtime) == "answered by standard"
    left, daily = runtime.cooldown_remaining(["lite"])
    assert daily and left > 3000 and not runtime.cooling_down(["lite", "standard"])


async def test_gemini_s_own_waiting_time_is_used_and_a_short_one_is_waited_out():
    runtime, gemini = _runtime(lite=_limit(0.4), standard=_limit(0.4))
    runtime.rate_limited(False, 0.4, "lite")
    runtime.rate_limited(False, 0.4, "standard")
    assert runtime.cooldown_remaining(["lite", "standard"])[0] < 1                       # not 45 seconds
    gemini.limits.clear()
    assert (await _call(_link("lite", "standard"), runtime)).startswith("answered by")


async def test_when_every_model_rests_for_long_the_student_is_told_at_once():
    runtime, gemini = _runtime()
    runtime.rate_limited(False, 40, "lite")
    runtime.rate_limited(False, 40, "standard")
    link, began = _link("lite", "standard", seconds=20), time.monotonic()
    with pytest.raises(llm_loop.ModelUnavailable):
        await _call(link, runtime)
    assert link["error_kind"] == "rate" and not gemini.calls and time.monotonic() - began < 1


async def test_the_old_rule_comes_back_with_one_setting(monkeypatch):
    monkeypatch.setattr(config, "AGENT_PAUSE_PER_MODEL", False)
    monkeypatch.setattr(config, "AGENT_RETRY_DELAYS", ())
    runtime, gemini = _runtime(lite=_limit())
    with pytest.raises(Exception):
        await _call(_link("lite", "standard"), runtime)
    assert runtime.cooling_down(["standard"]) and gemini.calls == ["lite"]


# ---- T17: one text everywhere --------------------------------------------------------------------------------------
async def test_the_final_the_saved_and_the_replayed_answer_are_the_same(public_chat):
    chat = Chat()
    public_chat.answers.append("Students build projects in small teams, with a guide from the department.")
    shown = await chat.say(PROJECTS)
    saved = await memory.get_history(chat.session, chat.conversation)
    replayed = (await chat.reopened())[-1]
    assert saved[-1]["text"] == shown.text == replayed.content and "small teams" in shown.text
