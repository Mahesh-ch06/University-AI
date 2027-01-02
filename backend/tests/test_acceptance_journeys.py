"""Acceptance cases of the December 2026 conversation specification that are whole conversations (docs/116). The case
number is in the test's name. docs/116 lists, for every one of the 124 cases, the check that covers it."""
import re
from datetime import date, timedelta

import pytest

from app.services import app_settings
from app.sru_agent import ai_guard, fact_service, knowledge, why_sru
from tests.journeys import PUBLIC, Chat, only_the_tour, phone, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

AMOUNT = re.compile(r"₹|\bRs\.?\s*\d")
CAMPUS_TILE = {"id": "tile-campus", "title": "Explore Campus", "badge": "", "icon": "building", "subtitle": "", "enabled": True,
               "prompt": "I'm new to SR University! Tell me about the campus facilities and student life."}
PERSONAL = {"contact_details_form", "counsellor_update", "lead_form"}


@pytest.fixture
def campus_tile(public_chat):
    app_settings.set_for_tests(**PUBLIC, welcome_tiles=[CAMPUS_TILE])


def _nothing_asked(shown):
    """No personal question, form, offer, suggestion or video beside the answer."""
    assert not shown.cards and not shown.chips and not shown.name_asked, shown


# ---- talk -----------------------------------------------------------------------------------------------------------
async def test_TALK_01_a_greeting_with_a_question_is_answered(public_chat):
    public_chat.answers.append("B.Tech CSE needs at least **55%** in Intermediate with Maths, Physics and Chemistry.")
    shown = await Chat().say("Hi, can I check B.Tech CSE eligibility?")
    assert "55%" in shown.text and not shown.phone_form and not shown.name_asked and not shown.offer
    assert len(re.findall(r"\b(?:hi|hello|welcome)\b", shown.text, re.I)) <= 1


async def test_TALK_05_a_comparison_brings_nothing_beside_it(public_chat):
    chat = Chat()
    public_chat.answers.append("Coding is part of both, so you don’t have to decide on that alone.")
    await chat.say("I am choosing between B.Tech CSE and AI & ML. I enjoy coding but I am unsure about specialising yet.")
    public_chat.answers.append("CSE covers computing broadly. AI & ML spends more time on data and models, so it suits you if "
                               "you already want that. CSE leaves the choice open for longer.")
    shown = await chat.say("Can you compare these two in simple words?")
    assert "leaves the choice open" in shown.text and "video_recommendations" not in shown.types
    assert not shown.phone_form and not shown.offer
    assert "enjoy coding" in public_chat.asked[-1]                   # what they said earlier reaches the answer


async def test_TALK_07_a_sister_and_the_student_keep_their_own_course(public_chat):
    chat = Chat()
    await chat.give(name="Mahesh")
    await chat.say("I want CSE")
    hers = await chat.say("My sister Ananya wants ECE.")
    assert "B.Tech ECE" in hers.text and "sister" in hers.text
    public_chat.answers.append("Her first year covers maths, physics and basic electronics.")
    await chat.say("What would she study in her first year?")
    assert "ECE" in public_chat.asked[-1]
    mine = await chat.say("Now go back to my CSE question.")
    assert "B.Tech CSE" in mine.text and "ECE" not in mine.text and "Ananya" not in mine.text
    assert (await chat.profile()).get("name") == "Mahesh"


async def test_TALK_16_each_explanation_stands_alone(public_chat):
    chat = Chat(gives_name=True)
    said = ["A job offer is one company saying yes. A student placed is one person with at least one offer.",
            "Offers count letters. Placed counts people.",
            "Say Riya gets 3 offers and Arun gets 1. That is 4 offers but 2 students placed. The names and numbers are made up."]
    for question, answer in zip(("What is the difference between a job offer and a student placed?", "Simpler please.",
                                 "Now give a tiny example."), said):
        public_chat.answers.append(answer)
        shown = await chat.say(question)
        assert answer.split(".")[0] in shown.text and not PERSONAL & set(shown.types), shown
        assert len(shown.text) < len(answer) + 160                   # no brochure added under it


async def test_TALK_17_a_refused_call_and_a_goodbye(public_chat):
    chat = Chat(gives_name=True)
    first = await chat.say("Do they serve biryani every Sunday in the canteen?")
    assert "biryani" in first.text and "every Sunday" in first.text and not first.offer and not first.phone_form
    known = await chat.say("No call please. Just tell me what you know.")
    assert "biryani" in known.text
    _nothing_asked(known)
    end = await chat.say("Thanks, that’s all.")
    assert len(end.text) < 60
    _nothing_asked(end)


async def test_TALK_18_the_request_names_the_place_the_dish_and_the_day(public_chat):
    chat = Chat()
    await chat.say("Do they have biryani at the canteen?")
    await chat.say("On Sundays?")
    review = (await chat.tap("Request a call")).offer
    assert review["review"] and all(word in review["question"].lower() for word in ("canteen", "biryani", "sunday")), review
    sent = await chat.confirm(review, name="Ravi", number=phone())
    assert not sent.offer and "SR University Admissions" in sent.text and "ending in" in sent.text, sent


@pytest.mark.parametrize("typed", [False, True])
async def test_TALK_19_the_campus_tile_then_a_place_then_a_day(campus_tile, typed):
    chat = Chat(gives_name=True)
    first = await (chat.say("explore campus") if typed else chat.tap(CAMPUS_TILE["prompt"]))
    assert "170+ acres" in first.text and first.chips and not first.phone_form and not first.offer
    await chat.say("Library")
    sunday = await chat.say("What about Sundays?")
    assert "10:00 AM to 4:00 PM" in sunday.text and "Sunday" in sunday.text
    assert re.search(r"Central Library is open from \*\*10:00 AM", sunday.text)      # not the Reading Hall's hours


async def test_TALK_20_a_quoted_message_is_what_the_question_is_about(public_chat):
    chat = Chat(gives_name=True)
    assert "51 LPA" in (await chat.say("What is the highest package at SRU?")).text
    await chat.say("Where is the badminton court?")
    placement = next(m for m in await chat.reopened() if m.role == "assistant")
    public_chat.answers.append("That package was from the 2024 batch.")
    shown = await chat.say("Which year is that for?", reply_to=str(placement.id))
    assert "2024" in shown.text
    seen = public_chat.asked[-1] + public_chat.prompts[-1]
    assert "51 LPA" in seen[seen.rindex("badminton"):]                # quoted beside the question, not only in the history


async def test_TALK_21_another_student_starts_with_nothing(public_chat):
    first = Chat()
    await first.give(name="Mahesh", number=phone())
    await first.tap("Calculate my scholarship")
    await first.say("CSE")
    back = Chat(first.session, first.conversation)                   # the same student continues
    board = await back.say("Continue")
    assert "board" in board.text.lower() and "programme" not in board.text.lower(), board
    other = Chat()                                                   # "Not me": the page opens a new session
    await other.tap("Calculate my scholarship")
    assert "Mahesh" not in str(await other.profile()) and not (await other.profile()).get("phone")


async def test_TALK_22_three_turns_each_answer_only_themselves(public_chat):
    chat = Chat(gives_name=True)
    food = await chat.say("Is non-veg food available in the canteen?")
    assert food.text.startswith("Yes") and "canteen" in food.text
    _nothing_asked(food)
    draft = await chat.tap("Why should I choose SR University?")
    assert draft.text in {why_sru.render(d) for d in why_sru.drafts()}
    assert only_the_tour(draft.cards) and not draft.chips and not draft.name_asked, draft
    price = await chat.say("What is the price of biryani at the canteen?")
    assert "biryani" in price.text and "price" in price.text and not AMOUNT.search(price.text)
    assert not price.phone_form and price.name_asked                    # the third message asks the name


async def test_TALK_24_public_part_now_skip_simpler_and_the_quote_on_request(public_chat):
    chat = Chat(gives_name=True)
    both = await chat.say("Where can I play badminton on campus, and what would B.Tech ECE cost me per year?")
    assert "beside Block 3" in both.text and "B.Tech ECE" in both.text and both.phone_form and not AMOUNT.search(both.everything)
    skipped = await chat.tap("Not now", contact_action="phone_skipped")
    assert skipped.phone_form and not AMOUNT.search(skipped.everything)      # the form can't be skipped (SRU, 2 Jan 2027)
    public_chat.answers.append("It is right next to Block 3.")
    simple = await chat.say("Say the first part more simply")
    assert "Block 3" in simple.text and not simple.phone_form and not AMOUNT.search(simple.everything)
    assert "badminton" in public_chat.asked[-1].lower()
    asked = await chat.say("OK, show me that ECE cost now")
    assert asked.phone_form and "B.Tech ECE" in asked.text
    await chat.give(name="Ravi", number=phone())
    quote = await chat.tap("Mobile number saved", contact_action="phone_saved")
    assert "B.Tech ECE" in quote.text and AMOUNT.search(quote.text) and not quote.phone_form


# ---- facts and flows ------------------------------------------------------------------------------------------------
async def test_SCOPE_07_offers_are_not_students(public_chat):
    shown = await Chat().say("How many students were placed?")
    assert "1,300+ job offers" in shown.text and "more than one offer" in shown.text
    assert not re.search(r"1,?300\+? students", shown.text)


async def _to_the_result(chat):
    shown = None
    for answer in ("Calculate my scholarship", "Undergraduate", "B.Tech CSE", "TSBIE", "Completed", "925 out of 1000", "MPC"):
        shown = await chat.tap(answer) if answer[0].isalpha() else await chat.say(answer)
    return shown


async def test_FLOW_05_every_answer_is_kept_and_only_the_result_waits(public_chat):
    chat = Chat()
    result = await _to_the_result(chat)
    saved = await chat.profile()
    assert (saved.get("raw_marks"), saved.get("max_marks")) == (925, 1000), saved
    assert result.phone_form and "B.Tech CSE" in result.text and not re.search(r"30\s*%|1,19,000", result.everything)
    await chat.give(name="Ravi", number=phone())
    shown = await chat.tap("Mobile number saved", contact_action="phone_saved")
    assert "925/1000" in shown.text and "30%" in shown.text and "₹1,19,000" in shown.text


async def test_FLOW_06_a_corrected_score_reaches_the_complete_breakdown(public_chat):
    chat = Chat()
    await chat.give(name="Ravi", number=phone())
    await _to_the_result(chat)
    fixed = await chat.say("Change 925 to 895")
    assert "895/1000" in fixed.text and "replaces the earlier estimate" in fixed.text
    again = await chat.say("Recalculate")
    assert "₹1,27,500" in again.text and "1,19,000" not in again.text
    left = await chat.say("Open complete fee breakdown")             # typed: the same as the button
    assert left.cards and "Try again" not in left.chips
    await chat.tap("None of these apply")
    await chat.tap("No hostel, I'm a day scholar")
    whole = await chat.tap("No, I'll manage")                         # the bus
    assert "fee_summary" in whole.types, whole                       # opens by itself, as asked before
    card = whole.cards[whole.types.index("fee_summary")]
    text = str(card)
    assert "1,27,500" in text and "1,19,000" not in text
    year = card["data"]
    amount = lambda value: int(re.sub(r"\D", "", str(value)))
    halves = [amount(s["total"]) for s in year["semesters"][:2]]
    assert sum(halves) == amount(year["payable_confirmed"]), year


async def test_the_breakdown_request_is_only_the_request():
    from app.sru_agent.fee_journey import asks_for_result
    open_, closed = {"active": True, "program": "btech_cse"}, {"active": False, "program": "btech_cse"}
    for text in ("Open complete fee breakdown", "Can I see the full fee breakdown?", "show me the payment schedule please"):
        assert asks_for_result(text, open_) and not asks_for_result(text, closed) and not asks_for_result(text, None)
    for text in ("Does the full fee breakdown include hostel?", "full fee breakdown for ECE", "Why is the complete fee so high?", "ok"):
        assert not asks_for_result(text, open_), text


async def test_UX_06_a_busy_reply_is_calm_and_the_retry_answers_once(public_chat):
    chat = Chat()
    question = "Which clubs suit someone who likes public speaking and robotics, and why?"
    for _ in range(2):
        busy = await chat.say(question)
        assert busy.chips == ["Try again"] and not busy.cards and not busy.name_asked, busy
    public_chat.answers.append("The robotics groups suit you, and debating helps with speaking.")
    shown = await chat.tap("Try again")
    assert "robotics" in shown.text and not shown.offer
    messages = [m.content for m in await chat.reopened()]
    assert sum("robotics groups" in m for m in messages) == 1


async def test_UX_09_one_question_has_one_answer_on_every_route(campus_tile):
    asked = "Does the canteen serve non-veg?"
    typed, tapped = await Chat().say(asked), await Chat().tap(asked)
    chat = Chat()
    await chat.say("When does the Central Library close today?")
    later = await chat.say(asked)
    assert typed.text == tapped.text == later.text
    for shown in (typed, tapped, later):
        assert not shown.phone_form and not shown.offer
    draft = Chat()
    one, two = await draft.tap("Why should I choose SR University?"), await draft.say("why choose sru?")
    assert one.text.startswith("### ") and two.text.startswith("### ") and one.text != two.text


async def test_UX_04_a_held_price_is_nowhere_in_the_chat(public_chat):
    chat = Chat()
    public_chat.answers.append("The Central Library opens at **8:00 AM**. B.Tech CSE tuition is ₹3,40,000 a year, and a 30% scholarship "
                               "brings it to ₹2,38,000.")
    shown = await chat.say("Compare quiet places to study on campus, and tell me the B.Tech CSE fee")
    saved = " ".join(m.content + str(getattr(m, "cards", "") or "") for m in await chat.reopened())
    for place in (shown.everything, saved):
        assert not re.search(r"3,40,000|2,38,000|30\s*%", place), place[:600]
    assert "8:00 AM" in shown.text and shown.phone_form and "B.Tech CSE" in shown.text


@pytest.fixture
def no_canteen_fact(monkeypatch):
    monkeypatch.setattr(fact_service.get_fact("fact.campus.food"), "valid_until", (date.today() - timedelta(days=1)).isoformat())


OLD_FOOD = re.compile(r"biryani|non-?veg|until midnight", re.I)


async def test_UX_05_an_expired_fact_is_unknown_on_every_route(public_chat, no_canteen_fact):
    direct = await Chat().say("Does the canteen serve non-veg?")
    assert "hasn’t confirmed" in direct.text and not re.search(r"\bno\b|does not serve|biryani", direct.text, re.I)
    # The handbook's own copies of the fact, as each search returns them.
    found = [hit for q in ("canteen non-veg food biryani", "midnight food delivery canteen") for hit in knowledge.search(q, k=6)]
    assert any(OLD_FOOD.search(h["text"]) for h in found)
    assert not any("canteen" in line.lower() and OLD_FOOD.search(line)
                   for h in ai_guard.screen_passages(found) for line in h["text"].splitlines())
    # And what the model is given for a question that needs it.
    public_chat.answers.append("You can study in the library.")
    await Chat().say("Between classes, which campus spots would you suggest for food and for quiet study, and why?")
    for seen in public_chat.prompts + public_chat.asked:
        assert not re.search(r"canteen serves[^.]*non-veg|chicken dum biryani", seen, re.I)


async def test_UX_05_facts_in_force_keep_their_passages():
    found = knowledge.search("canteen non-veg food biryani", k=6)
    assert ai_guard.screen_passages(found) == found


async def test_a_hostel_detail_is_told_in_a_sentence(public_chat):
    """Seen with the real model unavailable: "**Utilities** In-house laundry service." reads like a cut-out label."""
    chat = Chat()
    await chat.send("This is not what I asked")
    shown = await chat.send("I asked about the hostel laundry")
    assert "SRU hostels have **an in-house laundry service**." in shown.text and "Utilities" not in shown.text
    shown = await chat.send("Does the hostel have purified water and laundry?")
    assert "RO-purified water dispensers" in shown.text and "laundry service" in shown.text and "Utilities" not in shown.text


# ------------------------------------------------------------------- about the last answer itself (seen live, 23 Dec 2026)
@pytest.mark.parametrize("message,about_it", [
    ("Say the first part more simply", True), ("Can you explain the second point again?", True),
    ("I didn't understand, explain it in simple words", True), ("shorter please", True), ("What do you mean?", True),
    ("malli simple ga cheppu", True), ("aasan bhasha mein samjhao", True), ("మళ్లీ సులభంగా చెప్పండి", True),
    ("फिर से आसान भाषा में समझाओ", True),
    ("Explain the hostel rules simply", False), ("Tell me the fee again", False), ("What does CSE mean?", False),
    ("Is there a short course in AI?", False), ("yes", False), ("What is the first year fee?", False), ("tell me more", False),
])
async def test_a_request_about_the_last_answer_is_recognised(message, about_it):
    from app.sru_agent import conversation
    assert conversation.restates(message) is about_it


async def test_saying_it_more_simply_stays_on_the_same_subject(public_chat):
    """Live, "Say the first part more simply" after a CSE comparison was answered about ICAR accreditation: Buddy had
    searched for "first part" and found "1st private university" and "part-time Ph.D."."""
    chat = Chat(gives_name=True)
    public_chat.answers.append("B.Tech CSE is a broad computing foundation, while B.Tech CSE (AI & ML) focuses on systems that learn.\n\n"
                               "CSE covers algorithms, operating systems and databases.")
    await chat.send("What is the difference between CSE and AI & ML?")
    for words in ("Say the first part more simply", "Even shorter please"):
        public_chat.answers.append("CSE teaches all of computing. AI & ML goes deep into one part of it.")
        shown = await chat.send(words)
        assert "AI & ML goes deep" in shown.text
        given = public_chat.prompts[-1]
        assert "YOUR LAST ANSWER" in given and "Part-Time Scholar" not in given and "icar_accreditation" not in given
        assert "difference between CSE and AI" in public_chat.asked[-1]       # what the answer was for is still there


async def test_a_fee_said_again_keeps_its_amounts(public_chat):
    chat = Chat()
    await chat.give(name="Asha", number=phone())
    public_chat.answers.append("The hostel fee depends on the room you choose.")
    await chat.send("How is the hostel fee decided?")
    public_chat.answers.append("The room type decides the hostel fee.")
    await chat.send("Say that more simply")
    assert "Omit fee amounts" not in public_chat.prompts[-1]


# ---------------------------------------------------------------------------------- the last line must earn its place
async def test_a_call_offer_is_the_only_next_step(public_chat):
    chat = Chat()
    public_chat.answers.append("SR University hasn’t confirmed whether a personal laptop is required in the first year.\n\n"
                               "Would you like to explore the programmes offered at SR University?")
    shown = await chat.send("Do I have to buy a laptop before first year?")
    assert shown.offer and "hasn’t confirmed" in shown.text
    assert "explore the programmes" not in shown.text and not shown.chips


async def test_a_question_that_leads_elsewhere_is_not_added(public_chat):
    from app.sru_agent.suggestion_policy import without_unearned_question as kept
    away = "The library has quiet reading areas.\n\nWould you like to explore the programmes offered at SR University?"
    assert kept(away, "Is the library quiet?") == "The library has quiet reading areas."
    assert kept("It is open.\n\n• **Sunday:** the reading hall is open from 10 AM\n\nWould you like the **fees** next?", "Open on Sunday?",
                asked_beside=True).endswith("from 10 AM")
    for answer, message in (
            ("The library opens at 8 AM.\n\nWould you like to know about the Reading Hall too?", "When does the library open?"),
            ("Design and Agriculture need no maths.\n\nWould you like to check the eligibility for B.Des?", "Which courses need no maths?"),
            ("Which course are you interested in?", "Tell me about placements"),
            ("You can apply online.\n\nWould you like to check your eligibility first?", "How do I apply?")):
        assert kept(answer, message) == answer


async def test_the_name_invitation_is_the_only_question_of_its_turn(public_chat):
    chat = Chat(gives_name=True)
    turns = [await chat.send(q) for q in ("How big is the campus?", "library timings", "Where is SRU located?", "Which companies recruit ECE students?")]
    public_chat.answers.append("Robotics students use the SRiX lab.\n\nWould you like to know about the coding clubs too?")
    turns.append(await chat.send("Where do robotics students practise?"))
    asked = [t for t in turns if t.name_asked]
    assert len(asked) == 1 and not asked[0].text.rstrip(" *").endswith("?")


async def test_a_menu_under_the_name_invitation_keeps_its_choices():
    chat = Chat()
    turns = [await chat.tap("Explore programs offered at SR University"), await chat.tap("Undergraduate programmes"),
             await chat.tap("Engineering"), await chat.tap("B.Tech CSE")]
    last = turns[-1]
    assert last.name_asked and "Fees" in last.chips and "Duration" in last.text
    assert not last.text.rstrip().endswith("?")


@pytest.mark.parametrize("size", [1, 3, 7, 40, 400])
async def test_a_closing_question_is_never_shown_and_taken_back(size):
    from app.sru_agent.suggestion_policy import shown_until
    text = "The canteen serves biryani. What it costs is not listed.\n\n- Open to all\n\nWould you like to see the menu?"
    screen = waiting = ""
    for i in range(0, len(text), size):
        waiting += text[i:i + size]
        n = shown_until(screen + waiting) - len(screen)
        if n > 0:
            screen, waiting = screen + waiting[:n], waiting[n:]
    assert screen + waiting == text and "Would" not in screen and screen.endswith("Open to all")


async def test_the_screen_and_the_saved_chat_hold_the_same_words(public_chat):
    chat = Chat()
    public_chat.answers.append("SR University hasn’t confirmed whether a laptop is required.\n\nWould you like to see the programmes?")
    shown = await chat.send("Do I have to buy a laptop before first year?", saved=True)
    assert shown.offer and shown.streamed == shown.text and "programmes" not in shown.streamed
    assert (await chat.reopened())[-1].content == shown.text
    from app.sru_agent import memory
    assert "programmes" not in str((await memory.get_history(chat.session, chat.conversation))[-1])
