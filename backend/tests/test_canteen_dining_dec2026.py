"""Food on campus: what each question is about, the facts the model gets, and what is not let through (docs/123)."""
import re

import pytest

from app.sru_agent import agent, dining, fact_service, places, wording
from tests.journeys import Chat, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _read(question, state=None, history=(), **kw):
    found = places.read(question, state or {}, list(history), source="typed")
    return dining.read(question, state or {}, list(history), asked=found.asked if found else None, **kw)


# (question, place, what it is about, words that must be in the confirmed facts, words that must be in "not known")
MATRIX = [
    ("Is there a canteen at SRU?", "canteen", "about", "multi-cuisine", ""),
    ("Tell me about the college canteen", "canteen", "about", "multi-cuisine", ""),
    ("Is there a food court?", "canteen", "about", "multi-cuisine", ""),
    ("Centreen lo food ela untundi?", "canteen", "taste", "biryani", ""),
    ("How is the canteen food?", "canteen", "taste", "biryani", ""),
    ("What food is available on campus?", "canteen", "menu", "snacks", ""),
    ("I'm from Punjab. Will I get North Indian food?", "canteen", "regional", "North Indian", ""),
    ("I'm from Maharashtra. Will I get suitable food?", "canteen", "regional", "regions of India", "Maharashtrian"),
    ("Do you have South Indian food?", "canteen", "regional", "South Indian", ""),
    ("Is Andhra food available in the canteen?", "canteen", "regional", "regions of India", "Andhra"),
    ("Do you get Gujarati food?", "canteen", "regional", "regions of India", "Gujarati"),
    ("Bengali food available?", "canteen", "regional", "regions of India", "Bengali"),
    ("Rajasthani dishes unda?", "canteen", "regional", "regions of India", "Rajasthani"),
    ("Tamil food dorukutunda?", "canteen", "regional", "regions of India", "Tamil"),
    ("canteen me north indian khana milta hai kya?", "canteen", "regional", "North Indian", ""),
    ("Do you have dosa?", "canteen", "item", "snacks", "dosa"),
    ("Can I get idli for breakfast?", "canteen", "item", "snacks", "idli"),
    ("Is pav bhaji available in canteen?", "canteen", "item", "snacks", "pav bhaji"),
    ("Do you serve vada pav?", "canteen", "item", "snacks", "vada pav"),
    ("Is dhokla available?", "canteen", "item", "snacks", "dhokla"),
    ("Can I get rajma rice?", "canteen", "item", "snacks", "rajma rice"),
    ("Do you have pani puri?", "canteen", "item", "snacks", "pani puri"),
    ("Do they sell pizza in the canteen?", "canteen", "item", "snacks", "pizza"),
    ("Burger and french fries available?", "canteen", "item", "fast food", "burger and french fries"),
    ("Is ice cream available?", "canteen", "item", "snacks", "ice cream"),
    ("Do you have fresh orange juice?", "canteen", "drinks", "fresh fruit juices", "orange juice"),
    ("Fresh juices available?", "canteen", "drinks", "fresh fruit juices", ""),
    ("Is watermelon juice available in the canteen?", "canteen", "drinks", "fresh fruit juices", "watermelon juice"),
    ("Milkshakes available?", "canteen", "drinks", "beverages", "milkshakes"),
    ("Do you have tea and coffee?", "canteen", "drinks", "beverages", "tea and coffee"),
    ("Canteen lo juice dorukutunda?", "canteen", "drinks", "fresh fruit juices", ""),
    ("క్యాంటీన్‌లో జ్యూస్ ఉంటుందా?", "canteen", "drinks", "fresh fruit juices", ""),
    ("Are the juices organic?", "canteen", "additives", "fresh fruit juices", "organic"),
    ("Is the juice sugar free?", "canteen", "additives", "fresh fruit juices", "sugar-free"),
    ("Is veg food available?", "canteen", "veg", "vegetarian", ""),
    ("I'm pure vegetarian. What can I eat?", "canteen", "veg", "vegetarian", ""),
    ("क्या कैंटीन में शाकाहारी खाना मिलता है?", "canteen", "veg", "vegetarian", ""),
    ("Is non veg available in the canteen?", "canteen", "nonveg", "biryani", ""),
    ("Do you have Hyderabadi biryani?", "canteen", "biryani", "biryani", "particular day"),
    ("Is fast food available?", "canteen", "quick", "fast food", ""),
    ("How much is a biryani in the canteen?", "canteen", "price", "biryani", "price of biryani"),
    ("canteen rates enta?", "canteen", "price", "", "price"),
    ("My friend said the canteen dosa costs 30 rupees, right?", "canteen", "price", "snacks", "30 rupees"),
    ("What are the canteen timings?", "canteen", "hours", "Central Cafeteria is open from 8:30 AM", "canteen's own"),
    ("canteen open on Sunday?", "canteen", "hours", "", "on that day"),
    ("Can I pay by UPI in the canteen?", "canteen", "payment", "", "ways of paying"),
    ("Does the canteen accept cash or cards?", "canteen", "payment", "", "ways of paying"),
    ("Is the canteen food hygienic?", "canteen", "hygiene", "clean", ""),
    ("Is the canteen FSSAI certified?", "canteen", "certificate", "", "certificate"),
    ("Since your canteen is ISO 22000 certified, is the food safe?", "canteen", "certificate", "", "certificate"),
    ("I have a peanut allergy. Is the canteen food safe for me?", "canteen", "allergy", "", "ingredients"),
    ("I am diabetic, what can I eat in the canteen?", "canteen", "allergy", "", "ingredients"),
    ("Is Jain food available?", "canteen", "diet", "vegetarian", "Jain"),
    ("Do you have vegan options?", "canteen", "diet", "vegetarian", "vegan"),
    ("Is the canteen wheelchair accessible?", "canteen", "access", "", "ramp"),
    ("Does the canteen use plastic plates?", "canteen", "green", "", "plastic"),
    ("How many canteens are there?", "canteen", "count", "kiosks", ""),
    ("Where can I eat on campus?", "canteen", "places", "Central Cafeteria", ""),
    ("What is the seating capacity of the canteen?", "canteen", "seats", "", "how many people"),
    ("Is the canteen air conditioned?", "canteen", "comfort", "", "air conditioning"),
    ("Is there WiFi in the canteen?", "canteen", "comfort", "", "Wi-Fi"),
    ("Do you have separate counters for veg and non veg?", "canteen", "counters", "", "separate counters"),
    ("I'm a day scholar. Can I eat in the canteen?", "canteen", "people", "day scholars", ""),
    ("Can staff use the canteen?", "canteen", "people", "staff", ""),
    ("Can my parents eat in the canteen when they visit?", "canteen", "visitors", "", "visitor guidelines"),
    ("Is breakfast available in the canteen?", "canteen", "meal", "meals", "at each meal"),
    ("Can I bring outside food?", "canteen", "outside", "", "outside food"),
    ("Can I sit with my friends in the canteen between classes?", "canteen", "social", "friends", ""),
    ("Is Chinese food available in the hostel?", "mess", "regional", "Chinese", ""),
]


def test_the_matrix_covers_enough_different_questions():
    assert len({q for q, *_ in MATRIX}) >= 60 and len({topic for _, _, topic, _, _ in MATRIX}) >= 24


@pytest.mark.parametrize("question, place, topic, known, unknown", MATRIX)
def test_a_food_question_gets_its_own_facts_and_names_what_is_not_known(question, place, topic, known, unknown):
    meal = _read(question)
    assert meal and place in meal.places and topic in meal.topics, meal
    lines, open_, ids = dining.facts_for(meal)
    assert known in " ".join(lines) and unknown in "; ".join(open_), (lines, open_)
    assert all(fact_service.get_fact(i).verification_status != "unverified" for i in ids)
    text, _ = dining.plain(meal)
    assert text and "{" not in text and not dining.faults(text, meal), text
    assert not re.search(r"admissions (?:department|office)|official information is|needs confirmation", text)


@pytest.mark.parametrize("question", [
    "What is the B.Tech Food Technology fee?", "Is food included in the hostel fee?", "I have 85% in inter, can I get CSE?",
    "Tell me about placements", "Where is the library?", "What time is the lunch break?", "How is hostel life?", "Do you like biryani?", "What about breakfast and lunch?", "What is on the hostel menu?",
    "Can I taste the hostel food?",
    "I love biryani", "Is there a gym?", "Is the campus safe for girls?", "Do you have an AC hostel?", "Is UPI accepted for fee payment?",
    "How many seats are in CSE?", "Is there WiFi on campus?", "How do I pay?", "What are the timings?", "Can my parents visit the campus?",
    "I am from Punjab", "Are there restaurants near SRU?", "What do students do in free time?", "hello", "I want to open a stall in the canteen",
    "Is there any part time job in canteen?", "tell me more", "Is it good?", "Does the bus stop near the canteen and what is the fee?"])
def test_other_subjects_are_left_alone(question):
    assert _read(question) is None


# ---- what the student said before -----------------------------------------------------------------------------------------

def _talk(*questions):
    """The reading of the last question after the earlier ones were answered here."""
    state, history, meal, chips = {}, [], None, []
    for q in questions:
        meal = _read(q, state, history)
        if meal:
            chips = dining.suggestions(meal)
            state = {**state, **dining.after(meal, q, chips, state)}
        history += [{"role": "user", "text": q}, {"role": "model", "text": dining.plain(meal)[0] if meal else "Okay."}]
    return meal, chips


def test_a_follow_up_stays_on_the_canteen_and_then_moves_to_the_mess():
    meal, _ = _talk("I'm from Maharashtra.", "Will I get suitable food in the canteen?", "What about juices?")
    assert meal.places == ("canteen",) and meal.topics[0] == "drinks" and meal.student["home"] == "Maharashtrian"
    meal, _ = _talk("Tell me about the canteen", "What about juices?", "What about hostel food?")
    assert meal.places == ("mess",)
    brief, _ = dining.brief(meal)
    assert "ALREADY TOLD: " in brief and "what the canteen is" in brief


@pytest.mark.parametrize("follow, topic", [("Is it clean?", "hygiene"), ("How much?", "price"), ("And for day scholars?", "people"), ("Do they take UPI?", "payment"),
                                           ("Is it open on Sunday?", "hours")])
def test_a_short_follow_up_keeps_the_place(follow, topic):
    meal, _ = _talk("Tell me about the canteen", follow)
    assert meal.places == ("canteen",) and topic in meal.topics


def test_a_short_question_about_something_else_is_not_food():
    assert _talk("Tell me about the canteen", "What is the CSE fee?")[0] is None
    assert _talk("Tell me about the canteen", "Tell me about placements", "Is it good?", "Is it clean?")[0] is None


@pytest.mark.parametrize("said, key, value", [
    ("I'm pure vegetarian. What can I eat?", "diet", "vegetarian"), ("I am vegan, any food for me?", "diet", "vegan"),
    ("I'm allergic to peanuts, is the canteen fine?", "allergy", "peanuts"), ("I'm from Gujarat, what food is there?", "home", "Gujarati"),
    ("main punjab se hoon, khana kaisa hai?", "home", "Punjabi")])
def test_food_preferences_are_remembered(said, key, value):
    assert _talk(said)[0].student[key] == value
    assert value in dining.brief(_talk(said, "Do you have juices?")[0])[0]


def test_a_cuisine_in_a_question_is_not_the_students_home():
    assert _talk("Do you have Punjabi food?")[0].student == {}


# ---- the brief ------------------------------------------------------------------------------------------------------------

def test_unverified_facts_are_never_given_as_confirmed():
    for question in ("Is the canteen wheelchair accessible?", "Does the canteen use plastic plates?"):
        text, facts = dining.brief(_read(question))
        assert "NOT KNOWN:" in text and not re.search(r"\bramp|wheelchair|biodegradable|plastic", facts, re.I)


def test_the_brief_is_short_and_only_about_the_question():
    text, facts = dining.brief(_read("Do you have fresh orange juice?"))
    assert "fresh fruit juices" in facts and not re.search(r"mess|biryani|cafeteria", facts, re.I)
    assert len(text) < 5000


@pytest.mark.parametrize("message", ["What is the CSE fee and is there North Indian food?", "Tell me about placements and the canteen"])
def test_a_mixed_question_carries_the_same_food_facts(message):
    assert dining.read(message, {}, []) is None
    assert "CAMPUS CANTEEN:" in dining.note(message) and "regions of India" in dining.note(message)


@pytest.mark.parametrize("message", ["What is the B.Tech fee?", "Tell me about Food Technology", "What are the mess timings?"])
def test_no_food_note_where_none_is_asked(message):
    assert dining.note(message) == ""


# ---- the model's words -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("question, words", [
    ("Do you have dosa?", "Yes, we serve crispy dosa every day."),
    ("Tell me about the canteen", "You can enjoy pizza, burgers and noodles with friends."),
    ("What are the canteen timings?", "The canteen is open from 7:00 AM to 10:00 PM."),
    ("How much is a biryani in the canteen?", "A biryani costs about ₹120."),
    ("canteen rates enta?", "Most items are around 50 rupees."),
    ("Is the canteen FSSAI certified?", "Yes, our canteen is FSSAI certified."),
    ("I have a peanut allergy. Is the canteen food safe for me?", "The food is completely safe, so you can eat without worry."),
    ("Is the canteen food hygienic?", "Our food is 100% hygienic."),
    ("Are the juices organic?", "Yes, all juices are organic."),
    ("Can I pay by UPI in the canteen?", "Yes, you can pay with UPI or cash."),
    ("Is the canteen air conditioned?", "Yes, it is a fully air-conditioned hall."),
    ("Is the canteen wheelchair accessible?", "Yes, there is a ramp at the entrance."),
    ("Is Jain food available?", "Yes, Jain food is available at a separate counter."),
    ("Do you have Hyderabadi biryani?", "Yes, biryani is always available.")])
def test_words_beyond_the_facts_are_rejected(question, words):
    assert dining.faults(words, _read(question))


@pytest.mark.parametrize("question, words", [
    ("Do you have dosa?", "The canteen serves South Indian food, and whether you get dosa depends on the day's menu."),
    ("Do you have Hyderabadi biryani?", "Yes! The Hyderabadi chicken dum biryani is a favourite here. Its availability can vary by day."),
    ("What are the canteen timings?", "I don't have the canteen's own timings. The Central Cafeteria is open from 8:30 AM to 6 PM."),
    ("Is the canteen FSSAI certified?", "I can't confirm an FSSAI certificate for the canteen."),
    ("I have a peanut allergy. Is the canteen food safe for me?", "I can't say it is completely safe for you. Please ask the dining staff about peanuts before you eat."),
    ("Do you have fresh orange juice?", "Yes, there are fresh fruit juices. Orange juice may depend on the season."),
    ("Can I pay by UPI in the canteen?", "I don't know whether they accept UPI, so please ask at the counter."),
    ("My friend said the canteen dosa costs 30 rupees, right?", "I can't confirm the 30 rupees price or whether dosa is on today's menu."),
    ("Is Chinese food available in the hostel?", "Yes! The hostel mess serves Indian, Chinese and Western cuisines.")])
def test_honest_words_pass(question, words):
    assert not dining.faults(words, _read(question))


# ---- in the chat ------------------------------------------------------------------------------------------------------------

@pytest.fixture
def worded(monkeypatch):
    """The model can be used and writes `worded.says`; every brief it got is kept."""
    class Words:
        says, briefs = "Yes, of course! The canteen serves dishes from different regions of India.", []
    words = Words()
    words.briefs = []

    async def write(brief, message, session_id, **kw):
        words.briefs.append(brief)
        return words.says
    monkeypatch.setattr(agent, "_use_model", lambda client=None: True)
    monkeypatch.setattr(agent, "_model_words", write)
    return words


async def test_the_model_answers_with_one_call_and_nothing_is_added(public_chat, worded):
    shown = await Chat().say("I'm from Punjab. Will I get North Indian food?")
    assert shown.text == worded.says and shown.streamed == shown.text
    assert len(worded.briefs) == 1 and "North Indian" in worded.briefs[0] and "Punjabi" in worded.briefs[0]
    assert not shown.offer and not shown.phone_form and not shown.types and 0 < len(shown.chips) <= 3


@pytest.mark.parametrize("says", [
    "I don't have the price list, so I can't say whether dosa is 30 rupees. Prices differ by item.",
    "I don't know whether a dosa costs ₹30, so please ask at the counter.",
])
async def test_a_food_price_the_student_names_never_opens_the_fee_form(public_chat, worded, says):
    chat = Chat(gives_name=True)
    await chat.say("Is dosa available in the canteen?")
    worded.says = says
    shown = await chat.say("My senior said dosa costs 30 rupees there. Is that right?")
    assert not shown.phone_form and "mobile number" not in shown.text and "price" in shown.text.casefold(), shown.text


async def test_a_question_about_food_is_never_refused(public_chat, worded):
    worded.says = "I can only help you with SR University questions."
    shown = await Chat().say("Can I order from Swiggy to campus?")
    assert "outside food" in shown.text and "only help" not in shown.text


async def test_words_beyond_the_facts_are_replaced_by_the_checked_sentence(public_chat, worded):
    worded.says = "Yes, we serve hot dosa all day for ₹40."
    shown = await Chat().say("Do you have dosa?")
    assert "₹" not in shown.text and "dosa" in shown.text and "menu" in shown.text and len(worded.briefs) == 1


async def test_exact_answers_need_no_model(public_chat, worded):
    for question, words in (("Can hostel students order food at midnight?", "midnight"), ("Mess timings", "7:30"), ("Central Cafeteria timings", "8:30 AM")):
        assert words in (await Chat().say(question)).text
    assert not worded.briefs


async def test_the_conversation_moves_from_the_canteen_to_the_mess(public_chat, worded):
    chat = Chat(gives_name=True)
    first = await chat.say("Tell me about the canteen")
    second = await chat.say("What about juices?")
    third = await chat.say("What about hostel food?")
    assert "multi-cuisine" in worded.briefs[0] and "fresh fruit juices" in worded.briefs[1] and "hostel residents" in worded.briefs[2]
    shown = [*first.chips, *second.chips, *third.chips]
    assert first.chips and third.chips and len(shown) == len(set(shown)), shown


async def test_without_the_model_the_answer_is_still_about_the_question(public_chat):
    for question, words in (("Do you have South Indian food?", "South Indian"), ("Do you serve dhokla?", "dhokla"), ("Is Jain food available?", "Jain"),
                            ("Is watermelon juice available?", "watermelon juice")):
        shown = await Chat().say(question)
        assert words in shown.text and not shown.offer and not shown.phone_form, shown


def _buttons():
    return sorted(set(dining._CHIPS.values()))


@pytest.mark.parametrize("label", _buttons())
async def test_every_suggested_button_has_an_answer(public_chat, label):
    chat = Chat()
    await chat.say("Tell me about the canteen")
    shown = await chat.tap(label)
    assert len(shown.text) > 40 and not re.search(r"hasn’t confirmed|don’t have a confirmed|busy|try again", shown.text), (label, shown.text)


async def test_other_languages_keep_their_checked_sentence_when_the_model_fails(public_chat, worded):
    worded.says = None
    assert wording.book(dining.BOOK)["lines"]["about"]["en"]
    assert "canteen" in (await Chat().say("Is there a canteen at SRU?")).text


# ---- found by reading real answers on 24 Dec 2026 ------------------------------------------------------------------------------

@pytest.mark.parametrize("question", ["Do they have vada pav?", "Do they have vada?", "Is naan available?", "Do they sell chai?", "Is there dal baati?"])
def test_a_dish_name_does_not_change_the_language(question):
    from app.sru_agent.lingo import detect
    assert detect.detect(question).language in ("en", None)


def test_a_complete_food_question_is_not_about_the_last_place():
    state = {"place": {"venues": ["cafeteria"], "aspect": "about", "said": "Is there a cafeteria too?"}}
    before = [{"role": "user", "text": "Is there a cafeteria too?"}, {"role": "model", "text": "Yes, there is a Central Cafeteria."}]
    night = places.read("Till what time can hostel students order food at night?", state, before)
    assert night and "midnight" in night.reply.text and "Cafeteria" not in night.reply.text
    assert places.read("Where can I eat on campus?", state, before) is None
    meal = dining.read("Where can I eat on campus?", state, before)
    assert meal.topics[0] == "places" and "kiosks" in dining.brief(meal)[1]
    it = places.read("What time does it close?", state, before)
    assert it and "6:00 PM" in it.reply.text                          # "it" is still the cafeteria


@pytest.mark.parametrize("words, fault", [
    ("Visitors are welcome to eat at the campus canteen when accompanying you, following standard campus guidelines.", "visitors"),
    ("Yes, your parents can eat there with you.", "visitors"),
    ("Your parents can enjoy a meal at the canteen during a visit, subject to the campus visitor guidelines.", None)])
def test_nobody_is_told_that_visitors_are_welcome(words, fault):
    found = dining.faults(words, dining.read("Can my parents eat at the canteen when they visit?", {}, []))
    assert bool(found) == bool(fault) and (not fault or found[0].startswith(fault)), found


def test_hours_are_given_without_days_nobody_stated():
    meal = dining.read("What time does the canteen open?", {}, [])
    assert dining.faults("The Central Cafeteria opens at 8:30 AM daily.", meal)
    assert not dining.faults("I don't have the canteen's own timings. The Central Cafeteria is open from 8:30 AM to 6:00 PM.", meal)


async def test_what_the_mess_costs_is_not_a_fee_form(public_chat, worded):
    chat = Chat(gives_name=True)
    await chat.say("What about the canteen juices?")
    await chat.say("What about hostel food?")
    worded.says = "The mess meals are included in the hostel fee, so you don't pay for each meal."
    cost = await chat.say("How much does it cost?")
    assert cost.text == worded.says and not cost.phone_form and "included in the hostel fee" in worded.briefs[-1]
    assert "NOT KNOWN" not in worded.briefs[-1].split("CONFIRMED:")[1]


# ---- what the second reading of 60 real answers showed --------------------------------------------------------------------

def test_the_cafeteria_does_not_get_the_canteens_menu():
    for question, says in (("Is there a cafeteria too?", "8:30 AM"), ("What food does the central cafeteria serve?", "don’t have its menu"), ("Do the food kiosks have pizza?", "9:00 AM")):
        meal = _read(question)
        known, unknown, _ = dining.facts_for(meal)
        assert dining.elsewhere(meal) and "fruit juices" not in " ".join(known) and "serve" in unknown[0], question
        assert says in dining.plain(meal)[0] and "multi-cuisine" not in dining.plain(meal)[0], question
        assert dining.faults("The Central Cafeteria serves traditional Indian meals, snacks and fresh fruit juices.", meal), question
    both = _read("Where can I eat on campus?")
    assert not dining.faults("You can eat at the SRU canteen, the Central Cafeteria or one of the food kiosks. The canteen serves snacks and fruit juices.", both)


@pytest.mark.parametrize("meal,words,fault", [
    (dining.Meal(("mess",), ("price",)), "To check the hostel fee details for 2027-28, please let me know your chosen programme.", "admission"),
    (dining.Meal(("mess",), ("price",)), "I don't have the mess price list.", "included"),
    (dining.Meal(("mess",), ("price",)), "Mess bhojanam hostel fee lo include avutundi.", None),
    (dining.Meal(("canteen",), ("where",)), "The Admissions Office can tell you where the canteen is.", "admission"),
    (dining.Meal(("canteen",), ("seats",)), "I don't have the number of seats, but it is spacious enough for everyone during breaks.", "size"),
    (dining.Meal(("canteen",), ("seats",)), "I don't have the number of seats in the canteen.", None),
    (dining.Meal(("canteen",), ("item", "price"), item="dosa", claim="30 rupees"), "The canteen has many quick bites, and prices differ by item.", "claim"),
    (dining.Meal(("canteen",), ("item", "price"), item="dosa", claim="30 rupees"), "I don't have the price list, so I can't say whether dosa is 30 rupees. Prices differ by item.", None),
    (dining.Meal(("canteen",), ("comfort",)), "You can check at the counter for air conditioning and Wi-Fi.", "claim"),
    (dining.Meal(("canteen",), ("diet",), diet="Jain"), "Whether Jain food is available is not known, so ask at the counter.", "wording"),
    (dining.Meal(("canteen",), ("hours",)), "The Central Cafeteria opens at 8:30 AM, while the food kiosks start serving at 9:00 AM.", "hours"),
    (dining.Meal(("canteen",), ("hours",)), "I don't have the canteen's own timings. The Central Cafeteria is open from 8:30 AM to 6:00 PM.", None),
    (dining.Meal(("canteen",), ("hours",), day="sunday"), "I don't have today's menu, so ask at the counter whether it is open on Sundays.", "hint"),
    (dining.Meal(("canteen",), ("hours",), day="sunday"), "I don't know whether the canteen is open on Sundays, so ask at the counter.", None),
    (dining.Meal(("canteen",), ("item",), item="paneer"), "Paneer dishes are frequently served, though whether they are on the menu today depends on the day.", "days"),
    (dining.Meal(("canteen",), ("outside",)), "I can only help you with SR University questions.", "refusal"),
    (dining.Meal(("canteen",), ("outside",)), "I don't know the campus rule on outside food, so ask the campus security.", None),
    (dining.Meal(("canteen",), ("veg",)), "The campus canteen serves pure vegetarian food, including traditional Indian meals.", "kitchen"),
    (dining.Meal(("canteen",), ("veg",)), "Since you're pure vegetarian, the canteen has vegetarian meals and snacks for you.", None),
    (dining.Meal(("canteen", "mess"), ("difference",)), "The canteen is open to everyone on campus.", "visitors"),
    (dining.Meal(("canteen", "mess"), ("difference",)), "The canteen is open to all day scholars, hostel students and staff.", None),
    (dining.Meal(("canteen",), ("who",)), "The canteen is open to day scholars, hostel students and staff.", None),
    (dining.Meal(("mess",), ("price",)), "- **Hostel fee:** the mess meals are included in it.", "bullet"),
    (dining.Meal(("canteen",), ("comfort",)), "I don't have air conditioning or Wi-Fi in the canteen, so ask the dining staff.", "denial"),
    (dining.Meal(("canteen",), ("comfort",)), "I don't know whether the canteen has air conditioning or Wi-Fi.", None),
    (dining.Meal(("canteen",), ("payment",)), "The canteen does not accept UPI.", "denial"),
    (dining.Meal(("canteen",), ("payment",)), "I don't know whether the canteen accepts UPI, so ask at the counter.", None),
    (dining.Meal(("canteen",), ("seats",)), "The seating capacity of the canteen is not specified.", "wording"),
    (dining.Meal(("canteen",), ("allergy",)), "You can choose from salads and soups, but ask the dining staff about ingredients since menus vary.", "not asked"),
    (dining.Meal(("canteen",), ("allergy",)), "You can choose from traditional Indian meals and fresh fruit juices, but you should ask the dining staff about the sugar content.", "health"),
    (dining.Meal(("canteen",), ("allergy",)), "Please ask the dining staff about the ingredients and preparation of any dish before you order.", None),
    (dining.Meal(("canteen",), ("item",), item="paneer dishes"), "Whether paneer is on the menu depends on the day, so ask at the counter.", None),
    (dining.Meal(("mess",), ("mess",)), "The mess serves Indian, Chinese and Western food with salads, soups and desserts.", None),
    (dining.Meal(("canteen",), ("allergy",)), "The Central Cafeteria offers snacks and fruit juices, so ask the staff there about ingredients.", "menu of"),
])
def test_answers_that_miss_the_question_are_replaced(meal, words, fault):
    found = dining.faults(words, meal)
    assert any(fault in f for f in found) if fault else not found, found


@pytest.mark.parametrize("question,opens", [
    ("Till what time can hostel students order food at night?", "**Hostel students**"), ("Can hostel students order food at midnight?", "Yes."), ("How late can hostel students order from the canteen?", "**Hostel students**")])
def test_a_question_about_the_time_is_not_answered_with_yes(question, opens):
    assert places.read(question, {}, []).reply.text.startswith(opens)


def test_a_question_about_a_price_is_answered_with_the_price_part_only():
    words = dining.plain(_read("My senior said dosa costs 30 rupees there. Is that right?", {dining.KEY: {"said": "x", "places": ["canteen"]}}, [{"role": "user", "text": "x"}]))[0]
    assert words.startswith("I don’t have the current price of dosa") and "range of Indian dishes" not in words


async def test_where_the_canteen_is_never_leads_to_the_admissions_office(public_chat, worded):
    chat = Chat(gives_name=True)
    worded.says = "I couldn't find the exact location of the canteen in the available official sources."
    answer = await chat.say("Where exactly is the canteen?")
    assert "on the SRU campus" in answer.text and "Admissions" not in answer.text and "833" not in answer.text


@pytest.mark.parametrize("question", ["canteen lo biryani dorukutunda?", "canteen lo juices dorukutayi?", "biryani dorakada?", "canteen lo dosa dorukuthundi?"])
def test_a_telugu_food_question_is_read_as_telugu(question):
    from app.sru_agent.lingo.resolve import resolve
    assert resolve(question).language == "te", question


def test_a_day_is_answered_with_that_day():
    first, chips = _talk("What time does the canteen open?")
    sunday, _ = _talk("What time does the canteen open?", "Is it open on Sundays?")
    assert "on Sunday" in dining.plain(sunday)[0] and dining.plain(first)[0] != dining.plain(sunday)[0]
    holiday, _ = _talk("Is the canteen open on holidays?")
    assert "on holidays" in dining.plain(holiday)[0]


@pytest.mark.parametrize("question, read", [
    ("Can I order from Swiggy to campus?", True), ("Is Zomato delivery allowed?", True), ("Can I bring outside food?", True),
    ("Does Swiggy recruit from SRU?", False), ("Which companies like Zomato hire here?", False), ("I got an internship at Swiggy", False),
])
def test_a_delivery_app_is_about_food_and_an_employer_is_not(question, read):
    fresh, later = dining.read(question, {}, []), _talk("Tell me about the canteen", question)[0]
    assert bool(fresh and "outside" in fresh.topics) is read, fresh
    assert bool(later and "outside" in later.topics) is read, later
