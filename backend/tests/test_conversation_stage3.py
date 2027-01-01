"""Stage 3 of the January 2027 audit (docs/130): the conversation is kept as the student left it."""
import uuid

import pytest
from google.genai import types

from app.sru_agent import agent, llm_loop, memory, placement_answers, understanding
from tests.journeys import Chat, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _ids():
    return f"s3-{uuid.uuid4().hex[:8]}", f"conv-{uuid.uuid4().hex[:8]}"


async def _ask(text, sid, conv):
    return [ev async for ev in agent.run_agent(text, sid, conv, client=object())][-1]


@pytest.fixture
def model(monkeypatch):
    """A stand-in for Gemini: each turn takes the next script, a list of text pieces; None = the connection is lost."""
    scripts, asked = [], []

    async def stream(self, contents, cfg):
        asked.append(str(contents))
        pieces = scripts.pop(0) if scripts else [None]
        for piece in pieces:
            if piece is None:
                self.link["error_kind"] = "busy"
                raise llm_loop.ModelUnavailable("agent request time budget exhausted")
            yield ("text", piece)
        yield ("response", types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
            role="model", parts=[types.Part.from_text(text="".join(pieces))]))]))

    monkeypatch.setattr(agent, "_can_stream", lambda link, runtime=None: True)
    monkeypatch.setattr(agent, "_use_model", lambda client: True)
    monkeypatch.setattr(llm_loop.GeminiAgentProvider, "stream_with_tools", stream)
    return scripts, asked


GOOD = ("How do student projects work?", "Students build projects in small teams, with a guide from the department.")
NEXT = "What makes SRU different from other colleges?"
CUT = ["Students can take an idea to the incubation centre on campus. ", "After that the mentors help with the nex", None]


# ---- SB-04: "Try again" ------------------------------------------------------------------------------------------
async def _first_exchange(sid, conv):
    await memory.update_profile(sid, welcome_actions_shown=True, name="Kiran")
    await memory.append_history(sid, *GOOD, conv)


async def test_an_interrupted_answer_is_remembered_and_try_again_keeps_the_exchange_before_it(model):
    scripts, asked = model
    sid, conv = _ids()
    await _first_exchange(sid, conv)
    scripts.append(CUT)
    done = await _ask(NEXT, sid, conv)
    assert "incubation centre" in done["answer"] and "Response was interrupted" in done["answer"]
    history = await memory._raw_history(sid, conv)
    assert [h["text"] for h in history][:3] == [*GOOD, NEXT] and "incubation centre" in history[3]["text"]
    assert history[3]["unanswered"] and not history[1].get("unanswered")

    scripts.append(["The incubation centre on campus guides students from the idea to the first customers."])
    done = await _ask("Try again", sid, conv)
    assert "first customers" in done["answer"]
    history = await memory._raw_history(sid, conv)
    assert [h["text"] for h in history][:3] == [*GOOD, NEXT] and len(history) == 4
    assert not any(h.get("unanswered") for h in history)


async def test_the_busy_reply_is_taken_out_again_and_nothing_else(model):
    scripts, _ = model
    sid, conv = _ids()
    await _first_exchange(sid, conv)
    scripts.append([None])
    done = await _ask(NEXT, sid, conv)
    assert done["retry"]
    scripts.append(["The incubation centre on campus guides students from the idea to the first customers."])
    await _ask("Try again", sid, conv)
    history = await memory._raw_history(sid, conv)
    assert [h["text"] for h in history][:3] == [*GOOD, NEXT] and len(history) == 4


async def test_only_an_unanswered_exchange_is_dropped():
    sid, conv = _ids()
    await memory.append_history(sid, *GOOD, conv)
    assert not await memory.drop_unanswered(sid, conv, NEXT)               # the last question was answered
    assert len(await memory._raw_history(sid, conv)) == 2
    await memory.append_history(sid, NEXT, "I'm busy.", conv)              # read back from the database: no mark
    assert await memory.drop_unanswered(sid, conv, NEXT)
    await memory.append_history(sid, "the public part of it", "I'm busy.", conv, unanswered=True)
    assert await memory.drop_unanswered(sid, conv, NEXT)                   # only a part of the question was worked on
    assert [h["text"] for h in await memory._raw_history(sid, conv)] == list(GOOD)


# ---- SB-12: placement follow-ups ---------------------------------------------------------------------------------
@pytest.mark.parametrize("first, then, branch, says", [
    ("How many students were placed?", "I am asking about CSE only.", "btech_cse", "CSE students were placed"),
    ("How many students were placed?", "I'm only asking about ECE", "btech_ece", "ECE students were placed"),
    ("What is the average package for CSE?", "I am asking about ECE only", "btech_ece", "₹5 LPA"),
    ("highest package for ECE?", "no I mean for CSE only", "btech_cse", "46.38 LPA"),
    ("highest package for ECE?", "just for mechanical", "btech_mech", "Mechanical"),
])
async def test_only_this_branch_is_the_same_question_for_that_branch(public_chat, first, then, branch, says):
    chat = Chat(gives_name=True)
    await chat.say(first)
    shown = await chat.say(then)
    assert says in shown.text and not public_chat.asked, shown
    assert (await chat.state())["placement_program"] == branch


@pytest.mark.parametrize("message, names", [
    ("I am asking about CSE only", True), ("only for ECE please", True), ("just mechanical branch", True),
    ("I am asking about the CSE fee only", False), ("only CSE students get internships?", False),
    ("Is CSE the only branch?", False), ("I am only interested in robotics", False),
])
def test_a_branch_switch_says_nothing_else(message, names):
    from app.sru_agent import followups
    assert followups._only_names_a_programme(message) is names


def _plan(resolved, **more):
    return understanding.Understanding(resolved, asks=[{"ask": resolved, "cover": ""}], **more)


PLACED = {"active_topic": "placements"}


@pytest.mark.parametrize("message, resolved, state, figure", [
    ("What about the previous year?", "What was the highest package at SRU in 2025?", PLACED, "46.38 LPA"),
    ("and the year before that?", "What was SRU's highest package in 2024?", PLACED, "51 LPA"),
    ("and for mech?", "How many B.Tech Mechanical students were placed?", PLACED, "distinct students placed** for **Mechanical"),
])
def test_a_completed_follow_up_gets_its_verified_answer(message, resolved, state, figure):
    asked, answer = placement_answers.completed(message, _plan(resolved), state)
    assert asked == resolved and figure in answer.reply.text


@pytest.mark.parametrize("message, resolved, state", [
    ("Where is the library?", "Where is the library at SR University?", PLACED),                         # the student moved on
    ("What about the previous year?", "What was the highest package at SRU in 2025?", {"active_topic": "rankings"}),
    ("Which companies hire CSE students?", "Which companies hire CSE students?", PLACED),                # complete as it is
])
def test_a_new_question_is_not_a_placement_follow_up(message, resolved, state):
    assert placement_answers.completed(message, _plan(resolved), state) == ("", None)
    assert placement_answers.completed(message, None, state) == ("", None)


def test_a_year_without_figures_has_no_verified_answer():
    asked, answer = placement_answers.completed(
        "What about the previous year?", _plan("How many CSE students were placed in the previous year?"), PLACED)
    assert asked and answer is None


async def test_the_year_follow_up_reaches_the_model_with_the_verified_figure(public_chat, monkeypatch):
    async def read(message, history, **_):
        return _plan("What was the highest package at SRU in 2025?") if "previous" in message else None
    monkeypatch.setattr(agent, "_understander", lambda client=None: read)
    monkeypatch.setattr(understanding, "understand", read)
    chat = Chat(gives_name=True)
    await chat.say("What is the highest package?")
    public_chat.answers.append("In 2025 the highest package was **₹46.38 LPA** at Amazon.")
    shown = await chat.say("What about the previous year?")
    assert "46.38 LPA" in shown.text
    assert "VERIFIED PLACEMENT ANSWER (to: What was the highest package at SRU in 2025?)" in public_chat.prompts[-1]
    assert "Write as a university admissions adviser" in public_chat.prompts[-1]
    assert (await chat.state())["active_topic"] == "placements"
