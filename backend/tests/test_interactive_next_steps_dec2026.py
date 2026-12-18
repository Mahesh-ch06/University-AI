"""15 Dec 2026 (owner): after an informational answer (agriculture, hostel, library, campus...) the student had no
next step: no question and no buttons. The owner wants a next-step question with 2-4 buttons after informational
answers, "but not for each and everything" (none after thanks, goodbye or a form step), and the replies must come
from understanding the question, not from scripted lines for the owner's examples.

1. Admin setting "suggestion_chips" has a new default, 'next_steps': an informational answer that does not end
   with a question still keeps up to three of the topic's next steps; a short reply keeps none. 'questions_only'
   and 'always' are unchanged.
2. The prompt (2026-12-15.2) asks the model to close with ONE next-step question naming 2-3 options and to
   acknowledge whatever the student shares in one genuine sentence. No fixed replies are added.
3. A programme overview offers joining too; "I'm interested in joining" then starts the admission questions for
   that programme instead of asking which programme again.
"""
import uuid

import pytest

from app.schemas.chat_settings import ChatSettingsUpdate
from app.services import app_settings
from app.sru_agent import agent, fee_journey, memory, prompt
from tests.test_v410_fresh_answers_and_fee_plan import model  # noqa: F401

_INFO = ("SR University's B.Sc. (Hons.) Agriculture is a four-year programme in the School of Agriculture, "
         "accredited by ICAR's NAEAB, with field practicals, a research farm and rural work experience in the final "
         "year.")


@pytest.fixture
def next_steps():
    app_settings.set_for_tests(suggestion_chips="next_steps")
    yield
    app_settings.set_for_tests(suggestion_chips="always")


# ------------------------------------------------------------------ 1. the setting
def test_next_steps_is_the_default_mode():
    assert app_settings.ChatSettings().suggestion_chips == "next_steps"
    assert ChatSettingsUpdate(suggestion_chips="next_steps").suggestion_chips == "next_steps"
    for mode in ("questions_only", "always"):
        assert ChatSettingsUpdate(suggestion_chips=mode).suggestion_chips == mode
    with pytest.raises(Exception):
        ChatSettingsUpdate(suggestion_chips="sometimes")


def test_an_informational_answer_without_a_question_keeps_its_next_steps(next_steps):
    chips = ["Eligibility", "Fees", "Placements", "Curriculum"]
    assert agent._chips_for(_INFO, chips, options=False) == ["Eligibility", "Fees", "Placements"]


def test_the_resume_button_is_kept_after_the_next_steps(next_steps):
    chips = ["Eligibility", fee_journey.RESUME, "Fees"]
    assert agent._chips_for(_INFO, chips, options=False) == ["Eligibility", "Fees", fee_journey.RESUME]


@pytest.mark.parametrize("short", ["You're welcome!", "Goodbye, take care.", "Noted, thank you.", "Okay."])
def test_a_short_reply_gets_no_buttons(next_steps, short):
    assert agent._chips_for(short, ["Fees", "Placements"], options=False) == []


def test_a_closing_question_with_options_keeps_the_matching_buttons(next_steps):
    answer = _INFO + "\n\nWhat would you like to explore next: eligibility, fees or placements?"
    chips = agent._chips_for(answer, ["Eligibility", "Fees", "Placements", "Hostel"], options=False)
    assert chips and "Hostel" not in chips and set(chips) <= {"Eligibility", "Fees", "Placements"}


def test_questions_only_mode_is_unchanged():
    app_settings.set_for_tests(suggestion_chips="questions_only")
    try:
        assert agent._chips_for(_INFO, ["Eligibility", "Fees"], options=False) == []
    finally:
        app_settings.set_for_tests(suggestion_chips="always")


def test_answer_options_are_always_kept(next_steps):
    assert agent._chips_for("Okay.", ["Yes", "No"], options=True) == ["Yes", "No"]


# ------------------------------------------------------------------ 2. the prompt: general rules, no scripts
def test_the_prompt_asks_for_one_next_step_question_with_options():
    text = prompt.build_system_prompt()
    assert prompt.PROMPT_VERSION == "2026-12-15.3"
    assert "ONE short next-step question offering 2-3 options" in text
    assert "none when the chat is ending or a form is waiting" in text
    # the answer layout says the same, and still forbids the empty closing question
    assert "at most ONE short question, a next-step one alone on the last line" in text
    assert 'never\n   "Would you like to know more?"' in text or '"Would you like to know more?"' in text
    assert len(text) < 10_000


def test_the_prompt_asks_for_a_genuine_acknowledgement_not_a_script():
    text = prompt.build_system_prompt()
    assert "first acknowledge it in one genuine sentence that fits what they said" in text
    # the owner's examples were examples only: none of them is written into the prompt as a reply
    for scripted in ("glad you came from our ads", "I'm really impressed", "Thank you for sharing"):
        assert scripted.lower() not in text.lower()
    # the conduct rules stay (AGENTS.md rule 22)
    assert "never use informal nicknames" in text.lower()
    assert "NEVER use canned celebratory hype" in text


# ------------------------------------------------------------------ 3. joining after a programme overview
async def _turns(messages, sources=None):
    sid = f"next-{uuid.uuid4().hex[:10]}"
    await memory.update_profile(sid, name="Asha Verma", welcome_actions_shown=True)
    conv, out = None, []
    for i, m in enumerate(messages):
        done = None
        src = (sources or {}).get(i)
        async for ev in agent.run_agent(m, sid, conv, client=None, **({"source": src} if src else {})):
            if ev["type"] == "done":
                done = ev
        conv = done.get("conversation_id") or conv
        out.append(done)
    return out


async def test_a_programme_overview_offers_joining(model):
    out = await _turns(["Explore programs offered at SR University", "Undergraduate (UG)", "Cse"],
                       sources={0: "button", 1: "button", 2: "typed"})
    done = out[-1]
    assert "What would you like to explore about B.Tech CSE next" in done["answer"]
    assert "how to join" in done["answer"]
    assert "I'm interested in joining" in (done.get("suggestions") or [])


async def test_interested_in_joining_after_an_overview_keeps_that_programme(model):
    out = await _turns(["Explore programs offered at SR University", "Undergraduate (UG)", "Cse",
                        "I'm interested in joining"], sources={0: "button", 1: "button", 2: "typed", 3: "button"})
    done = out[-1]
    assert "interested in joining B.Tech CSE" in done["answer"]
    assert "Which programme" not in done["answer"]
    assert "Check my eligibility" in (done.get("suggestions") or [])
    assert model.calls == 0


# ------------------------------------------------------------------ 4. what the real-model check showed (15 Dec)
def test_the_options_question_is_kept_in_next_steps_mode(next_steps):
    from app.sru_agent import postprocess
    answer = _INFO + "\n\nWould you like to explore library timings, membership rules, or digital resources?"
    # the closing question with options is the next step itself: it stays, and its options become the buttons
    assert postprocess.strip_trailing_filler_question(answer, keep_question=True) == answer
    # the other modes still drop an "A or B?" closing question (unchanged)
    assert "Would you like" not in postprocess.strip_trailing_filler_question(answer)


def test_option_buttons_do_not_start_with_our_or_your():
    from app.sru_agent.suggestion_policy import options_from_question
    q = "Text.\n\nWould you like to explore library timings, membership rules, or our digital database access?"
    assert options_from_question(q) == ["Library timings", "Membership rules", "Digital database access"]


def test_a_fact_status_copied_into_the_brackets_is_never_shown():
    from app.sru_agent import citations
    text = ("SR University has a 170+ acre campus [fact.campus.life | verified, "
            "fact.infrastructure.laboratories_count | verified]. It has 39 clubs [fact.campus.life | verified].")
    assert citations.strip_markers(text) == "SR University has a 170+ acre campus. It has 39 clubs."
    # a markdown link is never touched
    assert citations.strip_markers("See [the fee page](https://sru.edu.in/fee-scholarship/).") == \
        "See [the fee page](https://sru.edu.in/fee-scholarship/)."
