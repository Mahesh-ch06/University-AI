"""Which figures wait for a mobile number, and what happens to the rest of the message (docs/116, cases GATE-01…09,
WHY-09, FLOW-04, TALK-14). A figure is judged by what it is a figure of: a stipend is public, tuition is not."""
import json
import re

import pytest

from app.sru_agent import details_forms, fee_access, fees, tools
from tests.journeys import Chat, phone, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

CSE_YEAR = fees.inr(fees.load_data()["programs"]["btech_cse"]["tuition_per_year"])
CSE_SEMESTER = fees.inr(fees.load_data()["programs"]["btech_cse"]["tuition_per_year"] // 2)
MIXED = "Does the canteen serve non-veg food and how much is the B.Tech CSE fee?"


def _no_price(shown):
    """Nothing the page receives in this turn holds a protected figure: text, partial text, cards, buttons."""
    parts = [shown.text, shown.streamed, *shown.chips, *[e.get("delta") or "" for e in shown.events]]
    assert not any(fee_access.priced(p) for p in parts), shown
    assert not details_forms.priced_payload(shown.cards)
    assert CSE_YEAR not in shown.everything and CSE_SEMESTER not in shown.everything


async def _save_number(chat, number=None):
    await chat.give(name="Asha", number=number or phone())
    return await chat.tap("View fee details", contact_action="phone_saved")


# ------------------------------------------------------------------------------------------------ the figures
@pytest.mark.parametrize("text", [
    "The Microsoft stipend was ₹1.25 lakh per month.", "The stipend was ₹1,25,000 per month.",
    "Stipend: ₹125000/month.", "Internship stipends:\n- Microsoft: ₹1,25,000 per month\n- Amazon: ₹80,000 per month",
    "| Company | Stipend |\n|---|---|\n| Microsoft | ₹1,25,000 |", "The highest package is ₹51 LPA.",
    "SRiX startups raised ₹53.2 crore.", "A coffee is ₹20.", "The average package is ₹8–10 LPA.",
    "SRU has 171 startups and 2,700 patents filed.",
])
def test_public_figures_stay(text):
    assert fee_access.withhold(text) == (text, False)


@pytest.mark.parametrize("text,kept", [
    (f"Tuition is {CSE_YEAR} a year. The course lasts four years.", "The course lasts four years."),
    (f"The stipend is ₹1.25 lakh per month and tuition is {CSE_YEAR}.", "The stipend is ₹1.25 lakh per month."),
    (f"The fees are:\n- Tuition: {CSE_YEAR}\n- Hostel: ₹1,20,000\n\nThe course has labs in every semester.",
     "The course has labs in every semester."),
    ("| Course | Years | Fee |\n|---|---|---|\n| CSE | 4 | ₹3,40,000 |", "| Course | Years |\n|---|---|\n| CSE | 4 |"),
    ("Merit scholarship\n**30%**", "Merit scholarship"),
    ("You get a 30% scholarship. SRU is in Warangal, near Hasanparthy.", "SRU is in Warangal, near Hasanparthy."),
])
def test_only_the_protected_part_goes(text, kept):
    assert fee_access.withhold(text) == (kept, True)


@pytest.mark.parametrize("text", [
    f"As a stipend note, CSE costs {CSE_YEAR} a year.", f"The stipend won’t cover it: {CSE_YEAR} for CSE.",
    f"{CSE_YEAR} is what you pay, with a stipend later.", "Fees: 340000", f"₹{CSE_YEAR[1:]}", "First year: 3,65,000",
])
def test_the_word_stipend_does_not_open_a_fee(text):
    kept, removed = fee_access.withhold(text)
    assert removed and not re.search(r"\d", kept)


@pytest.mark.parametrize("size", [1, 2, 3, 7, 20])
def test_fragments_never_show_the_start_of_a_price(size):
    answer = (f"The Microsoft stipend was ₹1.25 lakh per month. CSE tuition is {CSE_YEAR} a year. "
              "The course lasts four years.")
    shown = waiting = ""
    for i in range(0, len(answer), size):
        waiting += answer[i:i + size]
        n = fee_access.ready(shown, waiting)
        shown, waiting = shown + waiting[:n], waiting[n:]
        assert "3,4" not in shown and "tuition is" not in shown
    assert shown.strip() == "The Microsoft stipend was ₹1.25 lakh per month."


def test_nested_cards_are_judged_figure_by_figure():
    public = {"type": "placements", "data": {"rows": [{"label": "Stipend", "value": "₹1,25,000 per month"}]}}
    hidden = {"type": "notes", "data": {"sections": [{"title": "Tuition fee", "items": [{"value": CSE_YEAR}]}]}}
    assert not details_forms.priced_payload(public)
    assert details_forms.priced_payload(hidden) and details_forms.priced_payload([public, hidden])


# ------------------------------------------------------------------------------------------- mixed messages
@pytest.mark.parametrize("message,public,held", [
    (MIXED, "canteen", "CSE fee"),
    ("Why choose SRU and what is the CSE fee?", "Why choose SRU", "CSE fee"),
    ("Compare the internship stipend and my tuition", "stipend", "tuition"),
    ("What is the hostel fee? Is there wifi in the hostel?", "wifi", "hostel fee"),
    ("Tell me about CSE eligibility, placements and fees", "eligibility", "fees"),
    ("canteen lo biryani unda, CSE fee entha?", "biryani", "fee entha"),
    ("What documents are needed and what are the fees for BBA?", "documents", "BBA"),
    ("Is there a gym, and what's the hostel fee?", "gym", "hostel fee"),
])
def test_a_mixed_message_has_two_parts(message, public, held):
    parts = fee_access.split(message)
    assert public in parts.public and held in parts.held
    assert not details_forms.needs_phone(parts.public) and details_forms.needs_phone(parts.held)


@pytest.mark.parametrize("message", [
    "What are the B.Tech CSE fees?", "hostel and mess fees", "CSE and ECE fees", "fees and scholarships",
    "Which branch has good placements and low fees?", "I got 950 marks and want to know the fee",
    "What is the CSE fee and when should I pay it?", "What is the annual and semester fee",
    "I like CSE but I am scared we cannot afford it. What options do I have?", "Is there a gym and a library?",
])
def test_one_question_is_not_cut_in_two(message):
    assert fee_access.split(message) is None


@pytest.mark.parametrize("message", [
    "How much does a laptop cost?", "What is the price of coffee in the canteen?", "cost of living in Warangal",
    "How much is a train ticket to Hyderabad?", "Is biryani expensive there?",
])
def test_other_prices_do_not_open_the_form(message):
    assert not details_forms.needs_phone(message)


@pytest.mark.parametrize("message", [
    "What are the hostel laundry charges?", "How much does laundry cost in the hostel?", "gym fees?", "laundry charges",
    "What is the fee for the gym?", "What is the library membership fee?", "library fee entha?",
])
def test_a_small_service_has_no_price_to_unlock(message):
    assert not details_forms.needs_phone(message)


@pytest.mark.parametrize("message", [
    "What is the bus fee?", "What are the bus timings and the bus fee?", "bus timings and fee", "What is the bus fee? And what time does it leave?",
    "How much is the bus fee and when should I pay it?", "What are the placements and the bus fee?", "gym fee and bus fee", "transport charges",
])
def test_the_bus_charge_is_never_shown_so_no_number_is_asked(message):
    """The transport department names it at the time of joining (owner, 24 Dec 2026)."""
    assert not details_forms.needs_phone(message)


@pytest.mark.parametrize("message", [
    "hostel fee and laundry charges", "Does the hostel fee include laundry?", "CSE fee and gym fee", "How much is the mess fee?",
    "What is the hostel fee?", "hostel fee and bus fee", "bus and hostel fees", "bus timings and CSE fee", "bus timings and fee structure",
])
def test_a_fee_card_price_next_to_a_small_service_still_opens_the_form(message):
    assert details_forms.needs_phone(message)


# ------------------------------------------------------------------------------------------------ whole chats
async def test_gate01_the_name_and_the_number_with_their_purpose(public_chat):
    chat = Chat()
    shown = await chat.say("What are the B.Tech CSE fees?")
    assert "B.Tech CSE fee" in shown.text and "please tell me your name first" in shown.text and "skip" not in shown.text
    assert shown.phone_form["missing"] == ["name", "phone"] and shown.phone_form["reason"] == "fee"
    assert not shown.name_asked and not shown.chips
    _no_price(shown)
    assert not any(fee_access.priced(m.content) for m in await chat.reopened())


async def test_gate02_resumes_once_and_makes_no_lead(public_chat):
    from sqlalchemy import func, select

    from app.db.session import async_session_factory
    from app.models.lead import ProspectiveLead
    chat, number = Chat(), phone()
    await chat.say("What are the B.Tech CSE fees?")
    result = await _save_number(chat, number)
    assert CSE_SEMESTER in result.text and "CSE" in result.text and not result.phone_form
    again = await chat.say("Where is the library?")
    assert CSE_SEMESTER not in again.everything
    await chat.saved()
    async with async_session_factory() as db:
        assert await db.scalar(select(func.count()).select_from(ProspectiveLead).where(ProspectiveLead.phone == number)) == 0


async def test_gate03_a_saved_number_is_reused_for_another_course(public_chat):
    chat = Chat()
    await chat.say("What are the B.Tech CSE fees?")
    await _save_number(chat)
    shown = await chat.say("Show MBA fees")
    assert "MBA" in shown.text and "CSE" not in shown.text and not shown.phone_form


async def test_gate04_no_skip_then_side_question_then_resume(public_chat):
    chat = Chat()
    await chat.say("What are the B.Tech CSE fees?")
    skipped = await chat.tap("Not now", contact_action="phone_skipped")
    assert skipped.phone_form and not skipped.chips and not skipped.name_asked
    _no_price(skipped)
    aside = await chat.say("Where can I play badminton?")
    assert "badminton" in aside.text and "fee" not in aside.text.lower() and not aside.phone_form
    assert aside.name_asked                                # the third message, also after the fee form was closed
    await chat.give(name="Asha")
    back = await chat.say("Continue my fee estimate")
    assert "B.Tech CSE" in back.text and back.phone_form
    assert CSE_SEMESTER in (await _save_number(chat)).text


@pytest.mark.parametrize("message", [
    MIXED, "What is the CSE fee? Also, is non-veg food served in the canteen?",
    "Is there non-veg in the canteen, and B.Tech CSE fee entha?",
])
async def test_gate05_the_canteen_is_answered_and_only_the_fee_waits(public_chat, message):
    chat = Chat()
    shown = await chat.say(message)
    assert shown.text.startswith("Yes") and "biryani" in shown.text and "hostel" not in shown.text.lower()
    assert "CSE fee" in shown.text and shown.phone_form
    assert shown.streamed == shown.text
    _no_price(shown)
    fee = await _save_number(chat)
    assert CSE_SEMESTER in fee.text and "canteen" not in fee.text.lower()
    messages = await chat.reopened()
    assert messages[0].content == message                       # the student's own words are kept whole


async def test_WHY_09_the_public_half_is_answered_and_only_the_fee_waits(public_chat):
    from app.sru_agent import why_sru
    chat = Chat()
    shown = await chat.say("Why choose SRU and what is the CSE fee?")
    public, _, request = shown.text.partition("To see **the B.Tech CSE fee")
    assert "live projects" in public and request and shown.phone_form
    _no_price(shown)
    assert not shown.done.get("protected") and shown.text not in [why_sru.text_of(n) for n in range(1, 7)]


@pytest.mark.parametrize("figure", ["₹1.25 lakh per month", "₹1,25,000 per month", "₹125000/month"])
async def test_gate06_a_stipend_stays_public(public_chat, figure):
    public_chat.answers.append(f"The Microsoft internship stipend was {figure}.")
    shown = await Chat().say("What was the Microsoft internship stipend?")
    assert figure in shown.text and not shown.phone_form


async def test_gate07_stipend_shown_tuition_held(public_chat):
    public_chat.answers.append("The Microsoft internship stipend was ₹1,25,000 per month. "
                               f"Tuition for B.Tech CSE is {CSE_YEAR} a year.")
    shown = await Chat().say("Compare the internship stipend and my B.Tech CSE tuition")
    assert "₹1,25,000 per month" in shown.text and shown.phone_form
    assert CSE_YEAR not in shown.everything


async def test_a_price_nobody_asked_for_goes_without_a_form(public_chat):
    public_chat.answers.append(f"B.Tech CSE has labs in programming and networks. Its tuition is {CSE_YEAR} a year.")
    shown = await Chat().say("Which labs does the CSE department have?")
    assert "labs" in shown.text and not shown.phone_form
    _no_price(shown)


async def test_a_failed_public_part_can_be_tried_again(public_chat):
    chat = Chat()
    shown = await chat.say("Compare the internship stipend and my B.Tech CSE tuition")
    assert shown.chips == ["Try again"] and shown.phone_form


async def test_flow04_special_consideration_is_explained_first(public_chat):
    shown = await Chat().tap("Special consideration")
    body = shown.text.lower()
    assert body.index("certain categories") < body.index("mobile number")
    assert "documents" in body and "sports" in body and shown.phone_form
    assert "you qualify" not in body and "you are eligible" not in body
    _no_price(shown)


@pytest.mark.parametrize("message", [
    "I like CSE but I am scared we cannot afford it. What options do I have?",
    "We are a middle class family and the fees are very high for us",
    "I'm worried my parents can't pay for engineering",
])
async def test_talk14_a_cost_worry_gets_support_options(public_chat, message):
    shown = await Chat().say(message)
    body = shown.text.lower()
    assert "scholarship" in body and "loan" in body and "special concessions" in body
    assert not shown.phone_form and not shown.name_asked and shown.text.count("?") == 1
    assert 1 <= len(shown.chips) <= 3
    assert not re.search(r"congrat|guarantee|great|don.t worry|call you", body)
    _no_price(shown)


async def test_talk14_the_course_carries_into_the_scholarship_check(public_chat):
    chat = Chat()
    shown = await chat.say("I like CSE but I am scared we cannot afford it. What options do I have?")
    step = await chat.tap(shown.chips[0])
    assert "B.Tech CSE" in step.text and "board" in step.text


async def test_the_hostel_fee_is_known_without_the_model(public_chat):
    chat = Chat()
    held = await chat.say("What is the hostel fee?")
    assert "the hostel fee" in held.text
    _no_price(held)
    shown = await _save_number(chat)
    for amount in fees.hostel_per_year().values():
        assert fees.inr(amount) in shown.text


@pytest.mark.parametrize("language,script,words", [
    ("te", "Telu", "మొబైల్ నంబర్"), ("hi", "Deva", "मोबाइल नंबर"), ("te", "Latn", "mundu mee peru cheppandi")])
async def test_the_request_is_in_the_chosen_language(public_chat, language, script, words):
    from app.sru_agent import memory
    chat = Chat()
    await memory.update_profile(chat.session, preferred_language=language, preferred_script=script)
    shown = await chat.say("What are the B.Tech CSE fees?")
    assert words in shown.text and "B.Tech CSE" in shown.text and shown.phone_form
    _no_price(shown)


# ------------------------------------------------------------------------------------------- mobile numbers
@pytest.mark.parametrize("typed", [
    "9876501234", "919876501234", "+919876501234", "+91 98765 01234", "+91-98765-01234", "09876501234",
    "0091 9876501234", "+91 09876501234", "98765 01234", "987-650-1234", "(987) 650 1234", "9876 501 234",
])
def test_gate09_one_number_in_every_format(typed):
    assert tools.clean_phone(typed) == tools.find_phone(typed) == "9876501234"


@pytest.mark.parametrize("typed", [
    "987650123", "98765012345", "9876501234 9123450678", "9876501234 or 9123450678", "+1 9876501234",
    "+44 7911 123456", "+98 7650 1234", "1234567890", "98765 01234 56789", "919876501",
])
def test_gate09_unclear_numbers_are_refused_not_cut(typed):
    assert tools.find_phone(typed) is None
    if not re.search("[a-z]", typed):
        assert tools.clean_phone(typed) is None


def test_marks_are_not_a_phone_number():
    assert tools.find_phone("925 950 1000") is None and tools.find_phone("I scored 925 out of 1000") is None


async def test_gate09_a_wrong_number_can_be_corrected_in_the_chat(public_chat):
    chat = Chat()
    await chat.say("What are the B.Tech CSE fees?")
    short = await chat.say("987650123")
    assert "9 digits" in short.text and short.phone_form and not (await chat.profile()).get("phone")
    two = await chat.say("9876501234 or 9123450678")
    assert "more than one number" in two.text and not (await chat.profile()).get("phone")
    name = await chat.say("my number is 987 650 1234")
    assert "enter your name" in name.text and name.phone_form["missing"] == ["name"]
    _no_price(name)
    done = await chat.say("Asha Verma")
    assert CSE_SEMESTER in done.text and (await chat.profile())["phone"] == "9876501234"


def test_cards_and_history_are_json_safe():
    assert json.dumps(details_forms.safe_payload({"rows": [{"label": "Labs", "tuition_per_year": 1}]}))


async def test_the_open_form_is_still_there_after_a_reload(public_chat):
    """GATE-05, UX-07: they asked why the number is needed. The form stays, and it also comes back with the page."""
    chat = Chat()
    await chat.say("What are the B.Tech CSE fees?")
    why = await chat.say("Why do you need my number?")
    assert why.done.get("keep_form") and not why.phone_form and "_open_form" not in why.done
    last = (await chat.reopened())[-1]
    assert [c for c in last.cards if c["type"] == "contact_details_form"] == [details_forms.contact_form_card({}, reason="fee")]


async def test_a_question_about_something_else_leaves_no_form_behind(public_chat):
    chat = Chat()
    await chat.say("What are the B.Tech CSE fees?")
    other = await chat.say("When does the library open?")
    assert not other.done.get("keep_form") and not other.phone_form
    assert not [c for c in (await chat.reopened())[-1].cards if c["type"] == "contact_details_form"]


async def test_GATE_07_the_form_is_the_only_thing_to_answer(public_chat):
    """A public answer keeps its facts but not its own "Would you like ...?" when the number form comes under it."""
    chat = Chat()
    public_chat.answers.append("The top internship stipend was **₹1.25 lakh per month**.\n\n"
                               "Would you like to see how SRU helps you prepare for interviews?")
    shown = await chat.say("Compare the internship stipend and my tuition for CSE")
    assert shown.phone_form and "₹1.25 lakh per month" in shown.text
    assert "?" not in shown.text and "?" not in shown.streamed
    assert CSE_YEAR not in shown.everything and CSE_SEMESTER not in shown.everything


def test_a_closing_question_is_dropped_only_after_an_answer():
    drop = fee_access.without_closing_question
    assert drop("SRU has paid internships.\n\nWould you like to see them?") == "SRU has paid internships."
    assert drop("Which campus do you mean?") == "Which campus do you mean?"
    assert drop("A.\n\n- one?\n- two?") == "A.\n\n- one?\n- two?"


@pytest.mark.parametrize("text,waits", [
    ("Merit scholarships range from 10% to 40%.", True), ("Scholarships between 10% and 25% are given on marks.", True),
    ("Tuition can be offset through merit scholarships ranging from 10% to 40%.", True),
    ("Keeping a scholarship needs 75% attendance.", False), ("Scholarships for marks above 90% depend on the board.", False),
])
def test_a_scholarship_range_waits_like_a_single_rate(text, waits):
    """23 Dec 2026, live check: "merit scholarships ranging from 10% to 40%" was shown before a number was saved."""
    assert fee_access.withhold(text) == (("", True) if waits else (text, False))
