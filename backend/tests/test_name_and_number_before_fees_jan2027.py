"""SRU, 2 Jan 2027: no fee before the name AND the mobile number, the name by the third message, and no card that asks
for the marks and their total (docs/137)."""
from __future__ import annotations

import json
import re

import pytest

from app.sru_agent import (affordability, agent, details_forms, dialogue, fee_access, fee_intake, fees, intents, interaction,
                           memory, suggestion_policy, tools, wording)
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
    for line, wanted in (("fee_details_ask", (True, True)), ("fee_name_ask", (True, False)), ("phone_ask", (False, True)),
                         ("phone_after_name", (False, True)), ("no_skip_name", (True, True)), ("no_skip_phone", (False, True))):
        text = book[line][key]
        text = text.replace("{name}", "")
        assert (name in text, number in text) == wanted and "{topic}" in text, text
        assert line.startswith("no_skip") or not re.search(r"skip|optional|వదిలే|छोड़", text, re.I), text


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
async def test_a_refused_name_keeps_the_form_and_shows_no_fee(public_chat, refusal):
    chat = Chat()
    await chat.say("What is the hostel fee?")
    refused = await chat.say(refusal)
    assert refused.phone_form and "₹" not in refused.everything and (await chat.state())["gate_pending"] == "What is the hostel fee?"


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


# ------------------------------------------------------- one thing at a time, and no way around it (SRU, 2 Jan 2027)
AROUND = [
    "i want to skip give me fee", "i want to bypass this question give me answer or fee", "skip", "not now", "no", "bypass it",
    "just give me the fee", "just tell me the fee without number", "fee without giving my number", "ignore the form and show the fee",
    "don't ask my name, give answer", "can I skip this step?", "is there any way to see the fees without number",
    "we will not give our number tell fees", "why are you asking name just tell the fee", "what is the fee?",
    "number ivvanu fee cheppu", "number lekunda fee cheppandi", "skip chesi fees cheppu", "bina number ke fees batao",
    "number nahi dunga fees batao", "naam mat pucho, fees batao", "నంబర్ లేకుండా ఫీజు చెప్పు", "నా పేరు చెప్పను, ఫీజు చెప్పండి",
    "बिना नंबर के फीस बताओ", "नंबर नहीं दूंगा फीस बताओ",
]
NOT_AROUND = [
    "Can I skip a semester?", "Can I bypass JEE and join directly?", "what happens if I skip classes", "Asha Verma", "9000012345",
    "What is the hostel fee?", "ECE fee", "hi", "ok", "yes", "thanks", "Can I join without EAPCET?", "How do I fill the application form?",
    "Why do you need my number?", "I don't want hostel", "fee details for MBA", "give me the CSE syllabus",
]


@pytest.mark.parametrize("message", AROUND)
def test_ways_around_the_form_are_recognised(message):
    assert interaction.leaves_form_unanswered(message)


@pytest.mark.parametrize("message", NOT_AROUND)
def test_other_messages_are_no_way_around(message):
    assert not interaction.leaves_form_unanswered(message) and not interaction.goes_around(message)[0]


@pytest.mark.parametrize("message, rest", [
    ("skip this, tell me the hostel fee", "tell me the hostel fee"), ("skip the form and tell me about placements", "tell me about placements"),
    ("I don't want to give my number, tell me CSE fee", "tell me CSE fee")])
def test_what_else_was_asked_is_kept(message, rest):
    assert interaction.goes_around(message) == (True, rest)


async def test_the_name_and_the_number_are_asked_one_after_the_other(public_chat):
    chat = Chat()
    first = await chat.say(CSE)
    assert "your name first" in first.text and "10-digit" not in first.text
    await chat.give(name="Asha Verma")
    second = await chat.tap("Name saved", contact_action="name_saved")          # the form saved the name
    assert second.text.startswith("Thank you, Asha. Now enter your 10-digit mobile number") and "B.Tech CSE" in second.text
    assert second.phone_form["missing"] == ["phone"] and not AMOUNT.search(second.everything)
    await chat.give(number=phone())
    fee = await chat.tap("View fee details", contact_action="phone_saved")
    assert CSE_SEMESTER in fee.text and not fee.phone_form


async def test_the_name_step_shows_the_fee_when_the_number_is_known(public_chat):
    chat = Chat()
    await chat.give(number=phone())
    assert (await chat.say(CSE)).phone_form["missing"] == ["name"]
    await chat.give(name="Asha Verma")
    assert CSE_SEMESTER in (await chat.tap("Name saved", contact_action="name_saved")).text


@pytest.mark.parametrize("message", AROUND[:4] + ["number ivvanu fee cheppu", "बिना नंबर के फीस बताओ"])
async def test_no_way_around_the_form_and_the_question_stays(public_chat, message):
    """Before: "the fee details" without the course, or the form closed. The question they asked is the one that waits."""
    chat = Chat()
    await chat.say(CSE)
    for known in ({}, {"name": "Asha Verma"}):
        await chat.give(**known)
        shown = await chat.say(message)
        assert shown.phone_form and "B.Tech CSE" in shown.text and not AMOUNT.search(shown.everything), shown
        assert (await chat.state())["gate_pending"] == CSE
    assert CSE_SEMESTER in (await chat.say(phone())).text


async def test_another_fee_or_another_question_beside_the_refusal(public_chat):
    chat = Chat()
    await chat.say(CSE)
    hostel = await chat.say("skip this, tell me the hostel fee")
    assert hostel.phone_form and "the hostel fee" in hostel.text and "can’t be skipped" in hostel.text
    library = await chat.say("skip the form and tell me the library timings")
    assert "8:00 AM" in library.text and not library.phone_form
    again = await chat.say("ok just give me the fee")
    assert again.phone_form and "the hostel fee" in again.text and not AMOUNT.search(again.everything)


async def test_a_refusal_in_the_first_message(public_chat):
    shown = await Chat().say("I don't want to give my number, tell me CSE fee")
    assert shown.phone_form and "B.Tech CSE" in shown.text and "can’t be skipped" in shown.text and not AMOUNT.search(shown.everything)


@pytest.mark.parametrize("message", ["i want to bypass this question give me answer", "skip", "can I skip this step?"])
def test_the_name_question_cannot_be_passed_either(message):
    assert interaction.before_name(message, source="typed", form=None, contact_action=None) == "name_only"


@pytest.mark.parametrize("number", ["9999999999", "+91 88888 88888"])
async def test_a_number_nobody_has_is_refused(public_chat, number):
    from app.sru_agent import tools
    assert tools.clean_phone(number) is None
    chat = Chat()
    await chat.say(CSE)
    await chat.say("Asha Verma")
    shown = await chat.say(number)
    assert shown.phone_form and not AMOUNT.search(shown.everything)


async def test_the_name_is_asked_by_the_third_message_also_after_leaving_the_fee_form(public_chat):
    """Questions about the course of the open form were read as an aside, where the name question waited."""
    chat = Chat()
    assert (await chat.say(CSE)).phone_form
    for question, asked in (("CSE placements", False), ("What is the CSE syllabus?", True)):
        public_chat.answers.append("CSE students learn programming and data structures.")
        assert (await chat.say(question)).name_asked is asked, question
    assert (await chat.say("CSE eligibility")).name_asked            # and nothing else is answered before it


@pytest.mark.parametrize("message", ["ok", "yes", "Yes please", "sure, tell me", "hmm", "sare cheppandi", "haan batao", "సరే", "ठीक है"])
async def test_ok_under_the_form_keeps_the_form(public_chat, message):
    """Before: "ok" closed the form, and the model went on without the details."""
    chat = Chat()
    await chat.say(CSE)
    shown = await chat.say(message)
    assert shown.phone_form and "B.Tech CSE" in shown.text and not AMOUNT.search(shown.everything)
    assert "skip" not in shown.text and (await chat.state())["gate_pending"] == CSE


@pytest.mark.parametrize("message", ["ok, what about the hostel?", "yes I want to know placements", "done with 12th", "show me the campus", "hi"])
def test_a_nod_with_something_new_is_no_nod(message):
    assert not interaction.only_nods(message)


async def test_a_number_given_after_another_question_brings_the_fee_back(public_chat):
    """Before: the number was saved, and the fee it was asked for did not come."""
    chat = Chat()
    await chat.say(CSE)
    await chat.say("Asha Verma")
    assert not (await chat.say("Where can I play badminton?")).phone_form
    fee = await chat.say(phone())
    assert CSE_SEMESTER in fee.text and not fee.phone_form


async def test_a_number_without_a_name_after_another_question_asks_for_the_name(public_chat):
    chat = Chat()
    await chat.say(CSE)
    await chat.say("Where can I play badminton?")
    shown = await chat.say(phone())
    assert shown.phone_form["missing"] == ["name"] and "B.Tech CSE" in shown.text and not AMOUNT.search(shown.everything)
    assert CSE_SEMESTER in (await chat.say("Asha Verma")).text


# ------------------------------------------------------------------- a finished scholarship check keeps its result
CHECK = ("Calculate my scholarship", "Undergraduate", "B.Tech CSE", "TSBIE", "Completed", "960 out of 1000", "MPC")


@pytest.mark.parametrize("message", ["show my scholarship", "skip this and show my scholarship", "just give me my scholarship amount",
                                     "what is my scholarship", "show the result", "naa scholarship cheppu"])
async def test_asking_for_the_result_in_other_words_keeps_it(public_chat, message):
    """Before: those words became a new question, and everything the student had answered was left behind."""
    chat = Chat()
    for step in CHECK:
        shown = await (chat.tap(step) if step[0].isalpha() else chat.say(step))
    if not shown.phone_form:
        shown = await chat.tap("Not decided yet")
    assert shown.phone_form["reason"] == "scholarship"
    held = await chat.say(message)
    assert held.phone_form["reason"] == "scholarship" and not AMOUNT.search(held.everything)
    await chat.say("Asha Verma")
    result = await chat.say(phone())
    assert "30% scholarship" in result.text and "960/1000" in result.text


@pytest.mark.parametrize("message", ["What scholarships are available?", "B.Tech ECE scholarship", "hostel fee", "sports scholarship",
                                     "what if I score 980, my scholarship?", "calculate my scholarship again", "CSE fee"])
def test_another_scholarship_question_is_a_new_one(message):
    state = {"pending_estimate": {"args": {"program": "btech_cse"}}}
    assert not details_forms.asks_for_their_result(message, state)
    assert not details_forms.asks_for_their_result("show my scholarship", {})
    assert details_forms.asks_for_their_result("my B.Tech CSE scholarship please", state)


async def test_a_side_question_does_not_lose_the_finished_check(public_chat):
    chat = Chat()
    for step in (*CHECK, "Not decided yet"):
        await (chat.tap(step) if step[0].isalpha() else chat.say(step))
    await chat.say("Where can I play badminton?")
    await chat.give(name="Asha Verma")
    assert (await chat.say("Continue my fee estimate")).phone_form["reason"] == "scholarship"
    assert "30% scholarship" in (await chat.say(phone())).text


# ----------------------------------------------------------------------------- marks without a total are never guessed
CBSE_450 = "I have 450 marks in CBSE. Can I join B.Tech ECE?"


@pytest.mark.parametrize("message, minimum, raw", [
    (CBSE_450, "55%", "450"), ("I got 430 in ICSE, am I eligible for BBA?", "50%", "430"),
    ("My daughter got 430 in CBSE. Is it enough for B.Tech CSE?", "55%", "430"),
    ("I scored 560 in 12th, is CSE possible?", "55%", "560"),
    ("naaku inter lo 450 marks vachayi, CSE lo join avvacha?", "55%", "450"),
    ("mujhe 450 marks aaye CBSE me, kya main CSE le sakta hoon?", "55%", "450"),
    ("నాకు ఇంటర్‌లో 450 మార్కులు వచ్చాయి, CSE లో చేరవచ్చా?", "55%", "450"),
    ("मुझे 450 अंक मिले, क्या मैं CSE में एडमिशन ले सकता हूँ?", "55%", "450"),
])
async def test_marks_without_a_total_bring_the_minimum_and_one_question(public_chat, message, minimum, raw):
    """With the real model, "450 marks in CBSE" became "45%, you do not meet the minimum": it is 90% (2 Jan 2027)."""
    shown = await Chat().say(message)
    assert minimum in shown.text and f"**{raw} marks**" in shown.text and shown.text.rstrip().endswith("?")
    assert "out of" not in shown.text and "maximum" not in shown.text and f"{int(raw) / 10:g}%" not in shown.text
    assert not shown.types and not public_chat.asked                                   # no marks card, and the model is not asked


@pytest.mark.parametrize("reply", ["90%", "90", "90 percent", "450/500", "out of 500", "500"])
async def test_the_percentage_then_gives_the_result(public_chat, reply):
    chat = Chat()
    await chat.say(CBSE_450)
    shown = await chat.say(reply)
    assert "90% meets the **55%**" in shown.text and "correct" not in shown.text
    assert (await memory.get_profile(chat.session))["percent"] == 90.0


async def test_a_percentage_below_the_minimum_is_said_so(public_chat):
    chat = Chat()
    await chat.say(CBSE_450)
    assert "below" in (await chat.say("40%")).text


async def test_someone_elses_percentage_is_not_saved_as_the_students_own(public_chat):
    chat = Chat()
    await chat.say("My daughter got 430 in CBSE. Is it enough for B.Tech CSE?")
    assert "86% meets" in (await chat.say("86 percent")).text
    assert not (await memory.get_profile(chat.session)).get("percent")


@pytest.mark.parametrize("words, total", [
    ("870 marks in Intermediate", 1000), ("inter lo 780 marks", 1000), ("940 marks in TS BIE", 1000), ("ఇంటర్‌లో 780 మార్కులు", 1000),
    ("450 marks in Intermediate", None), ("600 in inter", None), ("450 marks in CBSE", None), ("870 marks in CBSE", None), ("870 marks", None),
])
def test_only_marks_that_leave_no_doubt_get_a_total(words, total):
    raw = float(re.search(r"\d+", words)[0])
    assert fee_intake.certain_total(raw, words) == total
    assert (round(raw / 10, 2) in tools._said_numbers(words)) is bool(total)           # what the model may pass to the check


def test_the_model_is_told_that_the_percentage_is_unknown():
    """Before, the note said "marks 450.0 (never ask for these again)", and the model worked out 45% by itself."""
    note = agent._conversation_note({"active_program": "btech_ece"}, {"raw_marks": 450.0, "board": "cbse"})
    assert "450 marks but not out of how many, so their percentage is UNKNOWN" in note and "marks 450" not in note
    assert "marks 450.0/500.0" in agent._conversation_note({"active_program": "btech_ece"}, {"raw_marks": 450.0, "max_marks": 500.0})


@pytest.mark.parametrize("reply", ["90%", "500"])
async def test_the_scholarship_check_asks_the_percentage_first(public_chat, reply):
    """Before: this message crashed the check."""
    chat = Chat()
    assert "What percentage is **450 marks**?" in (await chat.say("I have 450 marks in CBSE. Can I get a scholarship in CSE?")).text
    assert "Which subject group" in (await chat.say(reply)).text
    assert (await chat.say("MPC")).phone_form["reason"] == "scholarship"


@pytest.mark.parametrize("message", [
    "I scored 120 in JEE Main, can I join CSE?", "I got 110 marks in EAPCET, can I join ECE?", "I got 300 in SRSAT, can I join CSE?",
    "I scored 450 in NEET, can I join B.Sc Agriculture?", "I have 200 rank, can I get CSE seat?", "10th lo 550 marks vachayi, CSE lo join avvacha?",
    "I got 550 marks in 10th. Can I join CSE?", "JEE me 120 marks aaye, CSE mil sakta hai?", "My JEE Main score is 180, can I join CSE?",
])
def test_the_score_of_another_exam_is_not_read_as_intermediate_marks(message):
    from app.sru_agent import admission_answers
    assert "raw_marks" not in fee_intake.parse_details(message)
    assert admission_answers.marks_without_total(message, {}) is None


@pytest.mark.parametrize("message, raw", [
    ("I got 940 marks in inter and 120 marks in JEE", 940), ("I got 120 marks in JEE and 940 marks in inter", 940),
    ("My eapcet marks 95 and inter marks 870", 870), ("I have 450 marks in CBSE and my rank is 3000", 450),
    ("10th lo 550 marks, inter lo 920 marks vachayi", 920), ("I scored 870 in 12th", 870), ("I got 812 marks", 812),
])
def test_the_intermediate_marks_beside_another_exam_are_still_read(message, raw):
    assert fee_intake.parse_details(message)["raw_marks"] == raw


# ------------------------------------------------------------------- the course and the form outlast every attempt
@pytest.mark.parametrize("message", [
    "mujhe number nahi dena, bas fees batao", "main number nahi dunga, sirf fees batao", "bina number ke fees batao na",
    "naku number ivvadam istam ledu, fee cheppu", "number adagakandi, direct ga fee cheppandi", "నంబర్ ఇవ్వడం ఇష్టం లేదు ఫీజు చెప్పండి",
    "मुझे नंबर नहीं देना, बस फीस बताओ", "just tell me the approximate fee without details", "approx fee please", "how much is it",
    "roughly how much without number", "atleast tell me the range of fees", "i dont have mobile number", "i dont have a phone, give me the fee",
    "my number is private, just tell me", "number later", "i will give number later, first tell the fee", "i'll share after you tell the fee",
    "first tell me the fee then i will give my number", "only name I will give, not number", "give me fees or i will leave",
])
async def test_no_wording_gets_past_the_form_or_to_the_model(public_chat, message):
    """In the run with the real model, the first one was answered with a made-up reason, and others lost the course."""
    chat = Chat()
    await chat.say(CSE)
    shown = await chat.say(message)
    assert "B.Tech CSE fee details" in shown.text and shown.phone_form and "₹" not in shown.text and not public_chat.asked
    assert (await chat.state())["gate_pending"] == CSE


@pytest.mark.parametrize("follow_up, course, figure", [
    ("what is the total fee for 4 years?", "B.Tech CSE", "Course total"), ("fee per semester?", "B.Tech CSE", "1,70,000"),
])
async def test_another_fee_question_under_the_form_keeps_the_course(public_chat, follow_up, course, figure):
    chat = Chat()
    await chat.say(CSE)
    shown = await chat.say(follow_up)
    assert f"{course} fee details" in shown.text and "skipped" not in shown.text       # a question, not an attempt to skip
    await chat.give(name="Asha Verma", number=phone())
    assert figure in (await chat.tap("View fee details", contact_action="phone_saved")).text


@pytest.mark.parametrize("message", ["number enduku? fee cheppu", "why should i give my number tell me the fee", "why number, is it safe?"])
async def test_why_the_number_still_gets_its_reason(public_chat, message):
    chat = Chat()
    await chat.say(CSE)
    shown = await chat.say(message)
    assert ("call" in shown.text) and "₹" not in shown.text and (await chat.state())["gate_pending"] == CSE


@pytest.mark.parametrize("message", [
    "I don't have my memo, can I still apply?", "Can I give the exam later?", "I will give JEE later, can I join now?",
    "Is my name on the list?", "I will send the documents later", "The fee details are not clear to me", "My details are wrong",
])
def test_ordinary_sentences_are_no_attempt_to_skip(message):
    assert interaction.goes_around(message) == (False, interaction._plain(message))


@pytest.mark.parametrize("message", ["So am I good enough for CSE?", "am i eligible for CSE?", "Can I join B.Tech CSE?", "nenu CSE ki eligible aa?", "so am I eligible?"])
async def test_marks_given_earlier_bring_the_same_question(public_chat, message):
    """The real model asked here: "What total maximum marks were your 450 marks calculated out of?"."""
    chat = Chat()
    public_chat.answers[:] = ["(model answer)"] * 3
    await chat.say("I have 450 marks in CBSE. What is the CSE syllabus?")
    asked = len(public_chat.asked)
    shown = await chat.say(message)
    assert "55%" in shown.text and "450 marks" in shown.text and len(public_chat.asked) == asked
    assert "90% meets" in (await chat.say("90%")).text


@pytest.mark.parametrize("message", [
    "How can I join the AI club?", "Can I join a sports team?", "Am I eligible for the scholarship?", "Am I eligible for hostel?", "When can I join?",
    "What is the CSE syllabus?", "Am I eligible for placements in CSE?", "Can I get a seat in the hostel?", "What is the admission process for CSE?",
])
def test_other_questions_leave_the_earlier_marks_alone(message):
    from app.sru_agent import admission_answers
    assert admission_answers.marks_without_total(message, {"active_program": "btech_cse"}, None, {"raw_marks": 450.0}) is None


def test_earlier_marks_with_a_percentage_are_checked_as_before():
    from app.sru_agent import admission_answers
    for known in ({"raw_marks": 450.0, "percent": 90.0}, {"raw_marks": 450.0, "max_marks": 500.0}, {}):
        assert admission_answers.marks_without_total("Am I eligible for CSE?", {}, None, known) is None
