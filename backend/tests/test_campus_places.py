"""Campus places: a question gets the facts of the place it names and nothing from another one (docs/116).
FOOD, SCOPE, LANG and GATE numbers are the acceptance cases of the December 2026 conversation specification."""
import re
from datetime import date, timedelta

import pytest

from app.sru_agent import fact_service, memory, places
from tests.journeys import Chat, public_chat  # noqa: F401
from tests.test_conversation_journeys import _to_the_board_step

pytestmark = pytest.mark.asyncio(loop_scope="session")

HOSTEL = re.compile(r"hostel|\bmess\b|dining|(?<![\w-])4,?000|seats?\b|four meals|supervisor|హాస్టల్|हॉस्टल", re.I)
CLOCK = re.compile(r"\d\s*(?:AM|PM)|\d:\d\d", re.I)
DISH = "Hyderabadi chicken dum biryani"


def _only_the_answer(shown):
    """Nothing the student didn't ask for: no form, call offer, video, card of another topic, chip, or name question."""
    kinds = set(shown.types)
    assert not kinds, shown
    assert not shown.phone_form and not shown.name_asked
    assert not re.search(r"\b(?:call|counsellor|mobile|phone)\b", shown.text, re.I)


@pytest.mark.parametrize("question", [
    "Is non-veg food available in the canteen?", "Does the canteen serve non-veg?", "is non veg available in canteen",
    "Do we get non-vegetarian food at the SRU canteen?", "Can I get non veg in the college canteen?"])
async def test_FOOD_01_02_non_veg_in_the_canteen(public_chat, question):
    shown = await Chat().say(question)
    assert shown.text.startswith("Yes. The SRU canteen serves non-veg food") and DISH in shown.text
    assert not HOSTEL.search(shown.everything) and not re.search(r"confirm|verif", shown.text)
    assert not shown.chips and shown.streamed == shown.text
    _only_the_answer(shown)


async def test_FOOD_03_how_the_canteen_is(public_chat):
    shown = await Chat().say("How is the canteen?")
    assert "veg and non-veg" in shown.text and "Taste is personal" in shown.text
    assert not HOSTEL.search(shown.text) and not re.search(r"hygien|every student|best|love", shown.text, re.I)
    _only_the_answer(shown)


@pytest.mark.parametrize("question, day", [
    ("Do they serve biryani every Sunday in the canteen?", "every Sunday"),
    ("Is there biryani in the canteen today?", "today"),
    ("canteen lo biryani every day untunda", "every day|roju")])
async def test_FOOD_04_a_listed_dish_is_not_a_daily_promise(public_chat, question, day):
    shown = await Chat().say(question)
    assert DISH in shown.text and re.search(day, shown.text) and re.search("hasn’t confirmed|confirm cheyyaledu", shown.text)
    assert not HOSTEL.search(shown.text) and not CLOCK.search(shown.text)
    _only_the_answer(shown)                       # no call is offered for a dish (SRU, 23 Dec 2026)


@pytest.mark.parametrize("question", [
    "What time does the canteen close?", "When does the canteen close?", "Till what time is the canteen open?",
    "canteen closing time", "Canteen timings"])
async def test_FOOD_05_canteen_hours_are_not_another_places_hours(public_chat, question):
    shown = await Chat().say(question)
    assert "SR University hasn’t confirmed" in shown.text and "canteen counter" in shown.text
    assert not CLOCK.search(shown.text) and not re.search(r"cafeteria|kiosk|midnight|dining", shown.text, re.I)
    _only_the_answer(shown)


@pytest.mark.parametrize("question, item", [
    ("What is the price of biryani at the canteen?", "biryani"), ("How much is a coffee at the canteen?", "coffee"),
    ("Canteen biryani entha?", "biryani"), ("cost of dosa in canteen", "dosa")])
async def test_FOOD_06_GATE_08_a_food_price_is_not_a_fee(public_chat, question, item):
    shown = await Chat().say(question)
    assert item in shown.text and "price" in shown.text.lower()
    assert not re.search(r"₹|\d", shown.text) and "education" not in shown.text
    _only_the_answer(shown)


async def test_FOOD_07_the_cafeteria_closing_time(public_chat):
    shown = await Chat().say("What time does the Central Cafeteria close?")
    assert "6:00 PM" in shown.text and not re.search("midnight|8:30 PM|mess|canteen", shown.text)
    _only_the_answer(shown)


async def test_FOOD_08_dinner_in_the_mess(public_chat):
    shown = await Chat().say("What time is dinner in the hostel mess?")
    assert "7:30 PM to 8:30 PM" in shown.text and "canteen" not in shown.text
    _only_the_answer(shown)


async def test_FOOD_09_10_who_can_order_at_night(public_chat):
    shown = await Chat().say("Can hostel students order from the canteen at night?")
    assert "midnight" in shown.text and "doorstep" in shown.text and not re.search("24|everyone|all students", shown.text)
    _only_the_answer(shown)
    chat = Chat()
    shown = await chat.say("Can a day scholar get a midnight delivery?")
    assert "hostel students" in shown.text and "hasn’t confirmed whether day scholars" in shown.text
    assert not re.match(r"(?:yes|no)\b", shown.text, re.I)


async def test_SCOPE_01_the_aspect_is_kept_when_only_the_place_changes(public_chat):
    chat = Chat()
    first = await chat.say("Hostel mess timings")
    assert "7:30" in first.text
    shown = await chat.say("What about the canteen?")
    assert "canteen counter’s opening hours" in shown.text and not CLOCK.search(shown.text)


async def test_SCOPE_02_the_excluded_place_stays_out(public_chat):
    shown = await Chat().say("No hostel, just the canteen menu please.")
    assert DISH in shown.text and "full menu" in shown.text and not HOSTEL.search(shown.text)
    assert "hostel_facilities" not in shown.everything


async def test_SCOPE_03_a_mixed_up_place_is_put_right_at_once(public_chat):
    chat = Chat()
    public_chat.answers.append("Yes, the hostel mess serves chicken curry twice a week in the dining hall.")
    await chat.say("I want to know whether chicken or any such non veg items are there for students")
    shown = await chat.say("I meant the canteen, not the hostel.")
    assert shown.text.startswith("Sorry, you meant the canteen.") and DISH in shown.text
    assert shown.text.count("Sorry") == 1 and not HOSTEL.search(shown.text) and "hostel_facilities" not in shown.everything


async def test_SCOPE_04_no_place_named(public_chat):
    shown = await Chat().say("Do you offer non-veg?")
    assert "canteen" in shown.text and "hostel mess" in shown.text and len(shown.text) < 220
    _only_the_answer(shown)


async def test_SCOPE_05_the_badminton_court(public_chat):
    shown = await Chat().say("Where is the badminton court?")
    assert "beside Block 3" in shown.text and "SRiX" not in shown.text and "Block 1" not in shown.text      # SRU, 23 Dec 2026
    _only_the_answer(shown)


async def test_SCOPE_06_library_and_reading_hall_have_their_own_hours(public_chat):
    chat = Chat()
    shown = await chat.say("When does the library close?")
    assert "8:00 PM" in shown.text and "4:00 PM" in shown.text
    shown = await chat.say("And the reading hall?")
    assert "10:00 PM" in shown.text and "8:00 PM" not in shown.text


async def test_a_day_is_kept_for_the_next_place(public_chat):
    chat = Chat()
    shown = await chat.say("Is the library open on Sunday?")
    assert "10:00 AM to 4:00 PM" in shown.text and "8:00 PM" not in shown.text
    shown = await chat.say("And the canteen?")
    assert "Sundays" in shown.text and "hasn’t confirmed" in shown.text and not CLOCK.search(shown.text)


async def _speaks(chat, language, script):
    from app.sru_agent import memory
    await memory.update_profile(chat.session, preferred_language=language, preferred_script=script)


@pytest.mark.parametrize("question, language, script, said, letters", [
    ("Canteen lo non veg food unda?", "te", "Latn", "untundi", "[A-Za-z]"),
    ("cantin lo chicken biriyani untada bro", None, None, "untundi", "[A-Za-z]"),
    ("క్యాంటీన్‌లో నాన్ వెజ్ ఫుడ్ ఉంటుందా?", "te", "Telu", "ఉంటుంది", "[\u0c00-\u0c7f]"),
    ("Canteen mein non veg milta hai?", "hi", "Latn", "milta hai", "[A-Za-z]"),
    ("कैंटीन में नॉन वेज मिलता है?", "hi", "Deva", "मिलता है", "[\u0900-\u097f]")])
async def test_LANG_01_02_03_07_the_answer_is_in_the_students_language(public_chat, question, language, script, said, letters):
    chat = Chat()
    if language:
        await _speaks(chat, language, script)
    shown = await chat.say(question)
    assert said in shown.text and re.search(letters, shown.text) and not HOSTEL.search(shown.text)
    assert "**" in shown.text
    _only_the_answer(shown)


async def test_LANG_04_a_price_gap_in_hindi(public_chat):
    chat = Chat()
    await _speaks(chat, "hi", "Deva")
    shown = await chat.say("कैंटीन में बिरयानी कितने की है?")
    assert "कीमत" in shown.text and "SR University" in shown.text and not re.search(r"₹|\d", shown.text)
    _only_the_answer(shown)


async def test_LANG_05_a_chosen_language_holds(public_chat):
    chat = Chat()
    await chat.say("Please reply in English")
    shown = await chat.say("Canteen lo non veg unda?")
    assert shown.text.startswith("Yes. The SRU canteen serves non-veg food")


async def test_LANG_06_follow_ups_stay_on_the_same_dish(public_chat):
    chat = Chat()
    assert (await chat.say("Does the canteen serve biriyani?")).text.startswith("Yes.")
    price = await chat.say("How much?")
    assert "price of **biryani**" in price.text
    often = await chat.say("Every day?")
    assert "every day" in often.text and "price" not in often.text
    assert often.name_asked and not often.offer and not often.phone_form        # the third message asks the name


async def test_a_follow_up_survives_not_now_but_not_a_new_topic(public_chat):
    chat = Chat()
    await chat.say("Do they serve biryani every Sunday in the canteen?")
    await chat.tap("Not now")
    assert "price of **biryani**" in (await chat.say("How much is it?")).text
    chat = Chat()
    await chat.say("Does the canteen serve biryani?")
    await chat.say("What is the B.Tech CSE fee?")
    assert "canteen" not in (await chat.say("How much?")).text


async def test_TALK_10_a_detour_keeps_the_estimate(public_chat):
    chat = Chat()
    await _to_the_board_step(chat)
    step = await chat.tap("TSBIE")
    before = await chat.state()
    assert before.get("fee_intake") or before.get("fee_eval")
    shown = await chat.say("Before that, do they serve non-veg in the canteen?")
    assert DISH in shown.text and not re.search(r"estimate|scholarship|board|marks", shown.text)
    _only_the_answer(shown)
    after = await chat.state()
    assert {k: after.get(k) for k in ("fee_intake", "fee_eval")} == {k: before.get(k) for k in ("fee_intake", "fee_eval")}
    shown = await chat.say("Okay, back to my estimate.")
    assert shown.text == f"Back to your **B.Tech CSE** estimate.\n\n{step.text}" and shown.types == step.types


async def test_TALK_11_the_request_gets_narrower(public_chat):
    chat = Chat()
    shown = await chat.say("What are the B.Tech CSE fees?")
    assert shown.phone_form
    await chat.tap("Not now", contact_action="phone_skipped")
    shown = await chat.say("Tell me about campus sports.")
    assert "badminton" in shown.text.lower() and "cricket" in shown.text.lower()
    assert shown.name_asked and not shown.phone_form and "fee" not in shown.text.lower()   # the third message
    await chat.give(name="Asha")
    shown = await chat.say("I only want badminton facilities.")
    assert "badminton" in shown.text and "Block 3" in shown.text and "cricket" not in shown.text.lower()
    assert not shown.phone_form and "fee" not in shown.text.lower() and not re.search("counsellor|call", shown.text, re.I)


async def test_the_library_is_answered_without_the_model(public_chat):
    shown = await Chat().say("Tell me about the library")
    assert "Central Library" in shown.text and "53,111" in shown.text and "Reading Hall" in shown.text
    assert not shown.phone_form


async def test_an_unlisted_detail_is_not_called_a_technical_problem(public_chat):
    shown = await Chat().say("Is the food in the canteen halal?")
    assert "SRU canteen serves veg and non-veg food" in shown.text
    assert "I don’t know whether it has **halal** food" in shown.text and "right now" not in shown.text


async def test_a_model_answer_about_the_wrong_place_is_not_shown(public_chat):
    public_chat.answers.append("The hostel mess serves four meals a day in the 4,000-seat dining hall.")
    shown = await Chat().say("Is the food in the canteen halal?")
    assert not HOSTEL.search(shown.text + shown.streamed) and "canteen" in shown.text


# ---- reading ------------------------------------------------------------------------------------------------------
def _read(question, *before):
    history = [{"role": "user", "text": q} for q in before]
    state = {}
    for i, q in enumerate(before):
        found = places.read(q, state, history[:i])
        state = {places.KEY: found.state(q)} if found else state
    return places.read(question, state, history)


@pytest.mark.parametrize("question", [
    "What is the mess fee?", "How much is the hostel with food?", "Does the canteen serve non-veg and what is the CSE fee?",
    "What is the price?", "How much?", "Every day?", "library science course", "Can I open a canteen on campus?",
    "Is the CSE lab open on Sunday?", "What are the college timings?", "Is it safe at night?", "I want egg donation details",
    "how many canteens are there", "who runs the canteen", "how much is the library fine", "Can I order a pizza at midnight"])
async def test_other_questions_are_left_alone(question):
    assert _read(question) is None


@pytest.mark.parametrize("question, said, never", [
    ("is there a canteen", "Yes, SRU has a canteen", "confirmed"),
    ("Is there a canteen inside the hostel?", "exactly where on campus the canteen is", "Yes"),
    ("What time is lunch?", "Lunch in the hostel mess is from **12:00 PM to 2:00 PM**", "canteen"),
    ("is the library open today", "**8:00 AM to 8:00 PM** on weekdays", "confirmed"),
    ("kiosk timings on Saturday", "whether those hours change on Saturdays", "canteen"),
    ("cafeteria menu", "hasn’t confirmed the menu at the Central Cafeteria", "biryani"),
    ("Is there veg biryani in the canteen?", "whether the canteen serves **veg biryani**", "Yes"),
    ("Is the reading hall open 24 hours", "**8:00 AM to 10:00 PM**", "Yes")])
async def test_unseen_wordings(question, said, never):
    text = _read(question).reply.text
    assert said in text and never not in text


async def test_an_expired_record_says_nothing_about_the_menu(monkeypatch):
    fact = fact_service.get_fact("fact.campus.food")
    monkeypatch.setattr(fact, "valid_until", (date.today() - timedelta(days=1)).isoformat())
    for question in ("Is non-veg food available in the canteen?", "How is the canteen?",
                     "Can hostel students order from the canteen at night?"):
        text = _read(question).reply.text
        assert "biryani" not in text and "midnight" not in text and "hasn’t confirmed" in text


@pytest.mark.parametrize("question, detail", [
    ("Do they serve biryani every Sunday in the canteen?", "Does the canteen serve biryani every Sunday?"),
    ("Canteen biryani entha?", "What is the current price of biryani at the canteen?"),
    ("Can a day scholar get a midnight delivery?", "Can day scholars order late-night delivery from the canteen?")])
async def test_the_missing_detail_is_one_complete_question(question, detail):
    assert _read(question).gap == detail


@pytest.mark.parametrize("question", ["How is the food at SRU?", "Is the hostel food good?"])
async def test_an_opinion_about_food_is_not_a_missing_fact(public_chat, question):
    """With the model down: what the university says about the food, and nobody is offered a call about a matter of taste."""
    shown = await Chat().say(question)
    assert "SR University describes the meals as healthy, hygienic and nutritious" in shown.text
    assert "hasn’t confirmed" not in shown.text and not shown.offer


# ---- one of two places --------------------------------------------------------------------------------------------------------
async def test_TALK_23_it_after_two_places_is_asked_not_guessed(public_chat):
    chat = Chat(gives_name=True)
    both = await chat.say("Where can I eat, the canteen or the Central Cafeteria?")
    assert "biryani" in both.text and "8:30 AM to 6:00 PM" in both.text and "hasn’t confirmed" not in both.text
    which = await chat.say("What time does it close?")
    assert which.text == "Do you mean the canteen or the Central Cafeteria?"
    assert which.chips == ["The canteen", "The Central Cafeteria"] and not which.offer
    canteen = await chat.say("I mean the canteen.")
    assert canteen.text == "SR University hasn’t confirmed what time the canteen counter closes."
    cafeteria = await chat.tap("The Central Cafeteria")
    assert "6:00 PM" in cafeteria.text and "canteen" not in cafeteria.text


async def test_both_places_named_in_the_question_are_both_answered(public_chat):
    shown = await Chat().say("What time do the canteen and the Central Cafeteria close?")
    assert "canteen" in shown.text and "6:00 PM" in shown.text and "Do you mean" not in shown.text


async def test_the_choice_is_in_the_students_language(public_chat):
    chat = Chat()
    await memory.update_profile(chat.session, preferred_language="te", preferred_script="Latn")
    await chat.say("Canteen mariyu Central Cafeteria lo food untunda?")
    shown = await chat.say("it eppudu close avutundi?")
    assert "canteen" in shown.text and "Central Cafeteria" in shown.text and "gurinchi adugutunnara" in shown.text


async def test_where_to_eat_names_the_places(public_chat):
    shown = await Chat().say("Where can I eat on campus?")
    assert all(place in shown.text for place in ("Central Cafeteria", "kiosks", "SRU canteen"))
    assert (await Chat().say("Where is the canteen?")).text.startswith("SR University hasn’t confirmed exactly where")
