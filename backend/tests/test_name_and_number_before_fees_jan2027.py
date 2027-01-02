"""SRU, 2 Jan 2027: no fee before the name AND the mobile number, the name by the third message, and no card that asks
for the marks and their total (docs/137)."""
from __future__ import annotations

import json
import re

import pytest

from app.sru_agent import (affordability, agent, details_forms, dialogue, fee_access, fee_intake, fees, intents, interaction,
                           suggestion_policy, wording)
from tests.journeys import Chat, phone, public_chat  # noqa: F401

CSE = "What is the B.Tech CSE fee?"
pytestmark = pytest.mark.asyncio(loop_scope="session")

AMOUNT = re.compile(r"₹|\bRs\.?\s*\d")
CSE_SEMESTER = fees.inr(fees.load_data()["programs"]["btech_cse"]["tuition_per_year"] // 2)
BOTH = {"name": "Asha Verma", "phone": "9000012345"}


# ------------------------------------------------------------------------------------------- what is still missing
@pytest.mark.parametrize("profile, missing", [
    (None, ["name", "phone"]), ({}, ["name", "phone"]), ({"name": "Asha"}, ["phone"]), ({"phone": "9000012345"}, ["name"]),
    (BOTH, []), ({**BOTH, "name": " "}, ["name"]), ({**BOTH, "name": None}, ["name"]), ({**BOTH, "phone": "12345"}, ["phone"]),
])
def test_both_are_needed(profile, missing):
    assert details_forms.contact_missing(profile) == missing and details_forms.contact_required(profile) is bool(missing)
    for reason in ("fee", "scholarship"):
        assert details_forms.contact_form_card(profile, reason=reason)["missing"] == (missing or ["phone"])


@pytest.mark.parametrize("lang, script", [("en", "Latn"), ("te", "Latn"), ("te", "Telu"), ("hi", "Latn"), ("hi", "Deva")])
def test_the_request_names_what_is_missing_in_every_written_language(lang, script):
    book = json.loads((wording.Path(wording.__file__).parent / "knowledge_base/interaction_phrases.json").read_text("utf-8"))["lines"]
    key = lang if (lang, script) in (("en", "Latn"), ("te", "Telu"), ("hi", "Deva")) else f"{lang}-Latn"
    name, number = {"en": ("name", "mobile"), "te-Latn": ("peru", "mobile"), "te": ("పేరు", "మొబైల్"),
                    "hi-Latn": ("naam", "mobile"), "hi": ("नाम", "मोबाइल")}[key]
    for line, wanted in (("fee_details_ask", (True, True)), ("fee_name_ask", (True, False)), ("phone_ask", (False, True))):
        text = book[line][key]
        assert (name in text, number in text) == wanted and "{topic}" in text, text
        assert not re.search(r"skip|optional|వదిలే|छोड़", text, re.I), text


# --------------------------------------------------------------------------------------------------- whole chats
async def test_the_number_alone_shows_no_fee(public_chat):
    chat = Chat()
    first = await chat.say(CSE)
    assert first.phone_form["missing"] == ["name", "phone"] and not AMOUNT.search(first.everything)
    number = await chat.say(phone())
    assert number.phone_form["missing"] == ["name"] and not AMOUNT.search(number.everything)
    assert "enter your name" in number.text and "B.Tech CSE" in number.text
    assert CSE_SEMESTER in (await chat.say("Asha Verma")).text


async def test_the_name_alone_shows_no_fee(public_chat):
    chat = Chat()
    await chat.say(CSE)
    name = await chat.say("Asha Verma")
    assert name.phone_form["missing"] == ["phone"] and not AMOUNT.search(name.everything)
    assert CSE_SEMESTER in (await chat.say(phone())).text


async def test_a_number_from_an_earlier_visit_is_not_enough(public_chat):
    """A student from before this rule has a number and no name on file."""
    chat = Chat()
    await chat.give(number=phone())
    for question in (CSE, "What is the hostel fee?"):
        shown = await chat.say(question)
        assert not AMOUNT.search(shown.everything) and shown.phone_form, (question, shown)
        assert shown.phone_form["missing"] == ["name"], question


@pytest.mark.parametrize("known, missing", [({"number": "9000012345"}, ["name"]), ({"name": "Asha"}, ["phone"]), ({}, ["name", "phone"])])
async def test_a_scholarship_check_ends_at_the_form_not_at_the_result(public_chat, known, missing):
    chat = Chat()
    await chat.give(**known)
    shown = await chat.say("My marks are 92%. What scholarship do I get in CSE?")
    for answer in ("CBSE", "MPC (Maths, Physics, Chemistry)"):
        assert not shown.phone_form and not shown.name_asked, shown            # the steps themselves are not interrupted
        shown = await chat.tap(answer)
    assert shown.phone_form and shown.phone_form["missing"] == missing, shown
    assert not re.search(r"₹|\b(?:20|25|30|35|40)%", shown.everything)


async def test_fines_stay_open_to_everyone(public_chat):
    shown = await Chat().say("What is the fine for ragging?")
    assert not shown.phone_form


@pytest.mark.parametrize("question", ["What is the PhD fee?", "What is the PhD fee and the stipend?"])
async def test_the_number_never_replaces_the_question_that_waits(public_chat, question):
    chat = Chat()
    await chat.say(question)
    waiting = (await chat.state())["gate_pending"]
    await chat.say(phone())
    assert (await chat.state())["gate_pending"] == waiting
    assert "₹60,000" in (await chat.say("Asha Verma")).text


async def test_what_if_marks_stay_held_until_the_name(public_chat):
    chat = Chat()
    await chat.say("Can I pay my semester fees in USD?")
    await chat.say(phone())
    assert "Indian rupees" in (await chat.say("Asha Verma")).text


def test_the_fee_endpoints_need_both():
    from fastapi.testclient import TestClient

    from app.main import app
    from app.sru_agent.router import fee_profile
    for profile, missing in (({"phone": "9000012345"}, ["name"]), ({"name": "Asha"}, ["phone"]), ({}, ["name", "phone"])):
        app.dependency_overrides[fee_profile] = lambda p=profile: p
        try:
            api = TestClient(app)
            config = api.get("/api/v1/agent/fee-config").json()
            assert config["status"] == "needs_mobile_number" and config["missing"] == missing
            assert not fee_access.priced(json.dumps(config))
            assert api.post("/api/v1/agent/calculate", json={"program": "btech_cse", "percent": 92}).status_code == 403
        finally:
            app.dependency_overrides.pop(fee_profile, None)


# --------------------------------------------------------------------------------- the name, by the third message
@pytest.mark.parametrize("messages", [
    ["hi", "hello", "Where is the library?"],
    ["hi", "Where is the library?", "library timings"],
    ["Where is SRU?", "hi", "Is there a gym?"],
    ["CSE placements", "CSE placements", "CSE placements"],
    ["Is non-veg food available in the canteen?", "Why should I choose SR University?", "What is the price of biryani at the canteen?"],
])
async def test_the_name_is_asked_by_the_third_message(public_chat, messages):
    chat = Chat()
    shown = [await chat.say(m) for m in messages]
    assert sum(s.name_asked for s in shown) == 1, [s.text for s in shown]
    after = await chat.say("Tell me about placements")
    assert after.text in [*wording.options("name_first"), *wording.options("name_only")]      # nothing else until it is given
    await chat.give(name="Asha")
    assert "recruit" in (await chat.say("Tell me about placements")).text


async def test_the_name_is_not_asked_on_the_first_message(public_chat):
    for first in ("hi", "Where is SRU?", "CSE placements", "Is there a gym?"):
        assert not (await Chat().say(first)).name_asked


async def test_a_saved_name_is_never_asked_again(public_chat):
    chat = Chat()
    await chat.give(name="Asha")
    for message in ("hi", "Where is the library?", "Is there a gym?", "CSE placements", "library timings"):
        assert not (await chat.say(message)).name_asked


@pytest.mark.parametrize("third", ["Please do not call me", "ok bye", "I want to end my life"])
async def test_a_bad_moment_is_passed_over_and_the_next_answer_asks(public_chat, third):
    chat = Chat()
    await chat.say("hi")
    await chat.say("hello")
    assert not (await chat.say(third)).name_asked
    if "life" not in third:
        assert (await chat.say("Where is the library?")).name_asked


async def test_a_step_of_a_check_is_not_interrupted(public_chat):
    chat = Chat()
    for message in ("Calculate my scholarship", "Undergraduate (UG)", "B.Tech Computer Science & Engineering (CSE)",
                    "Telangana Intermediate (TSBIE)"):
        shown = await chat.tap(message)
        assert not shown.name_asked and any(t.startswith("counsellor_") for t in shown.types), message


@pytest.mark.parametrize("text", ["continue estimate", "Resume fee estimate", "fee quote"])
def test_going_back_to_an_estimate_is_not_a_name(text):
    assert interaction.name_given(text) is None


def test_the_messages_of_a_chat_are_counted_for_the_whole_chat():
    from app.sru_agent import applicants
    assert "messages_seen" in applicants.COMMON_STATE and interaction.ASK_BY == 3


# ------------------------------------------------------------------------------------- no card for marks and total
@pytest.mark.parametrize("reply", [
    "B.Tech students need a CGPA of at least 3.50 to move to the second year.",
    "What marks did you score in Intermediate?", "Please share your percentage or rank.",
])
def test_no_reply_gets_a_marks_card_because_of_its_words(reply):
    assert details_forms.forms_for_reply(reply, [], {}) == [] == agent._with_marks_form(reply, [])


def test_no_marks_card_leaves_the_total_open():
    assert affordability._marks_form("btech_cse")["max_marks"] == 100
    for stage in ("completed", "1st_year", "2nd_year"):
        for board in ("ts_state_board", "ap_state_board", "cbse", "icse", "nios", "other", "ib"):
            cards = agent._with_marks_form("What were your Intermediate marks?", [],
                                           profile={"board_key": board, "academic_stage": stage})
            assert cards and cards[0]["max_marks"], (board, stage)


# ------------------------------------------------------------------------------- the closing question beside the name
@pytest.mark.parametrize("name", ["B.Sc. Chemistry", "M.Sc. Physics", "B.Tech. CSE", "Ph.D. Physics"])
def test_a_degree_is_not_the_end_of_a_sentence(name):
    lead = f"**{name}**\n\nIt runs for 3 years."
    assert suggestion_policy.without_unearned_question(
        f"{lead} What would you like to know about {name}?", name, asked_beside=True) == lead


# ---- questions and refusals about the name under the fee form ---------------------------------------------------------
@pytest.mark.parametrize("question", ["Why do you need my name?", "why my details?", "naa peru enduku?", "మీకు పేరు ఎందుకు?",
                                      "मेरा नाम क्यों चाहिए?"])
async def test_why_my_name_gets_its_reason_and_the_form_stays(public_chat, question):
    chat = Chat()
    await chat.say("What is the hostel fee?")
    told = await chat.say(question)
    assert told.done.get("keep_form") and "₹" not in told.everything      # the form above stays open
    assert (await chat.say(f"Asha {phone()}")).text.count("₹") > 2


@pytest.mark.parametrize("refusal", ["I don't want to give my name", "I won't share my details", "naa peru cheppanu"])
async def test_a_refused_name_closes_the_form_and_shows_no_fee(public_chat, refusal):
    chat = Chat()
    await chat.say("What is the hostel fee?")
    closed = await chat.say(refusal)
    assert not closed.phone_form and "₹" not in closed.everything
    assert (await chat.say("What is the hostel fee?")).phone_form


@pytest.mark.parametrize("question", ["Why is the hostel fee so high? Give details", "What is the name of the hostel?",
                                      "What details are required for admission?", "Why is the name SR University?"])
def test_other_questions_are_not_read_as_why_my_name(question):
    assert interaction.read(question, state={"gate_pending": "hostel fee?"}, source="typed").kind == interaction.ASK


@pytest.mark.parametrize("sentence, name", [("నా పేరు ఆశ", "ఆశ"), ("मेरा नाम आशा वर्मा है।", "आशा वर्मा"), ("నా పేరు ఎందుకు", None),
                                            ("నా పేరు వాడకండి", None), ("मेरा नाम मत लो", None), ("ఫీజు", None)])
def test_a_name_said_in_telugu_or_hindi_script(sentence, name):
    assert intents.extract_name(sentence, bare_ok=True) == name == interaction.introduces(sentence)


# ---- the total of an exam is asked nowhere ---------------------------------------------------------------------------
_TOTAL = re.compile(r"how many total|total marks|maximum|out of (?:how|what)|with the total", re.I)


@pytest.mark.parametrize("raw, answer, percent", [("890", "89%", 89.0), ("890", "89", 89.0), ("890", "890 out of 1000", 89.0), ("450", "75%", 75.0)])
def test_marks_without_a_total_bring_the_percentage_question(raw, answer, percent):
    intake = {"program": "btech_cse", "board": "state_board", "waiting_for": "percent", "turns": 1}
    asked = fee_intake.decide(raw, {}, intake)
    assert f"percentage is **{raw} marks**" in asked["text"] and not _TOTAL.search(asked["text"]) and not asked["chips"]
    done = fee_intake.decide(answer, {}, asked["state"])
    assert done["action"] == "calculate" and done["args"]["percent"] == percent


def test_no_step_of_the_eligibility_check_asks_for_the_total():
    state = {"step": "marks", "program": "btech_cse", "goal": "eligibility"}
    asked = dialogue.decide("850", {"dialogue": state}, {})
    assert "percentage is **850 marks**" in asked["text"] and not _TOTAL.search(asked["text"]) and not asked.get("chips")
    assert not _TOTAL.search(dialogue._marks_question("btech_cse"))


async def test_the_model_is_told_to_ask_for_the_percentage():
    question = "I have 450 marks in CBSE. Can I join B.Tech ECE?"
    note = await agent._eligibility_note(question, "btech_ece", {}, {"profile": {}, "message": question})
    assert "ask what percentage they scored" in note and "450 out of 1000" not in note
