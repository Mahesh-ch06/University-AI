"""Whole student conversations with the public settings (docs/116). The number in a test's name is the acceptance case
of the December 2026 conversation specification. No model is needed unless a test scripts its answers."""
import re

import pytest

from app.sru_agent import conversation, fee_journey, wording
from tests.journeys import Chat, phone, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

PERSONAL = {"contact_details_form", "contact_details_form_compact"}
AMOUNT = re.compile(r"₹|\bRs\.?\s*\d|\d\s*%")


async def _to_the_board_step(chat: Chat, start: str = "Calculate my scholarship"):
    await chat.tap(start)
    return await chat.say("CSE")


async def _cse_result(chat: Chat, score: str = "925/1000"):
    """A finished CSE estimate for a student with a saved number."""
    await chat.give(name="Mahesh", number=phone())
    await chat.tap("Calculate my scholarship")
    for answer in ("CSE", "TSBIE", "completed", score.replace("/", " out of "), "MPC"):
        shown = await chat.say(answer)
    return shown


# ---- a short reply belongs to the question it answers -------------------------------------------------------------
async def test_TALK_02_the_branch_is_acknowledged_and_the_choices_match_the_question(public_chat):
    chat = Chat()
    await chat.say("Which engineering branches can I choose?")
    shown = await chat.say("CSE")
    assert "B.Tech CSE" in shown.text and shown.text.endswith("?")
    assert 1 <= len(shown.chips) <= 3 and not shown.phone_form
    assert all(re.search(re.escape(c.split()[0]), shown.text, re.I) for c in shown.chips), shown
    assert not re.search(r"marks|board", shown.text, re.I)


async def test_TALK_03_the_branch_moves_the_scholarship_check_to_the_board(public_chat):
    chat = Chat()
    shown = await _to_the_board_step(chat)
    assert "board" in shown.text and shown.types == ["counsellor_board_selection"]
    assert not shown.name_asked and not shown.phone_form and not shown.chips


async def test_TALK_04_the_branch_answers_the_recruiter_question(public_chat):
    chat = Chat()
    await chat.say("Which companies recruit from SRU?")
    shown = await chat.say("CSE")
    assert "recruiter" in shown.text and "CSE" in shown.text and "Microsoft" in shown.text
    assert "LPA" not in shown.text and not shown.name_asked


async def test_the_same_word_moves_three_different_goals_forward(public_chat):
    texts = []
    for start in ("Which engineering branches can I choose?", "Calculate my scholarship", "Which companies recruit from SRU?"):
        chat = Chat()
        await chat.say(start)
        texts.append((await chat.say("CSE")).text)
    assert len(set(texts)) == 3


async def test_FLOW_01_programme_areas_and_branches_keep_text_and_choices_together(public_chat):
    chat = Chat()
    await chat.tap("Explore Programmes")
    await chat.tap("Undergraduate (UG)")
    area = await chat.say("Engineering")
    count = int(re.search(r"\*\*(\d+) engineering programmes", area.text)[1])
    assert count == len(area.options) and "B.Tech CSE" in area.options
    branch = await chat.say("CSE")
    assert "Computer Science" in branch.text and not branch.phone_form


async def test_FLOW_01_an_area_is_read_at_postgraduate_level_too(public_chat):
    chat = Chat()
    await chat.tap("Explore Programmes")
    await chat.tap("Postgraduate (PG)")
    shown = await chat.say("management courses")
    assert shown.options == ["MBA", "MBA Agri Business"]


# ---- one sentence with everything in it -----------------------------------------------------------------------------
async def test_TALK_08_only_the_missing_route_is_asked(public_chat):
    chat = Chat()
    shown = await chat.say("I am Mahesh. I completed Telangana Intermediate MPC with 925/1000 and want to check "
                           "the B.Tech CSE scholarship.")
    assert "Mahesh" in shown.text and "925" in shown.text and "route" in shown.text
    assert shown.text.count("?") == 1 and not AMOUNT.search(shown.text.replace("925 out of 1,000", ""))
    assert "TG EAPCET" in shown.options and not shown.name_asked and not shown.phone_form


async def test_a_score_corrected_before_the_result_keeps_the_open_question(public_chat):
    chat = Chat()
    await chat.say("I am Mahesh. I completed Telangana Intermediate MPC with 925/1000 and want to check the B.Tech CSE scholarship.")
    await chat.give(name="Mahesh", number=phone())
    await chat.say("TG EAPCET")
    fixed = await chat.say("Sorry, 895.")
    assert "895/1000 (89.5%)" in fixed.text and "****" not in fixed.text
    assert "TG EAPCET rank" in fixed.text
    changed = await chat.say("What changed?")
    assert "925/1000 (92.5%)" in changed.text and "895/1000 (89.5%)" in changed.text and "rank" in changed.text


# ---- corrections, "what changed?", what-if -----------------------------------------------------------------------------
async def test_TALK_09_a_corrected_score_replaces_the_estimate_once(public_chat):
    chat = Chat()
    await _cse_result(chat)
    fixed = await chat.say("Sorry, 895.")
    assert "895/1000 (89.5%)" in fixed.text and "**30%** to **25%**" in fixed.text
    assert "replaces the earlier estimate" in fixed.text and "a semester" in fixed.text
    changed = await chat.say("What changed?")
    assert "925/1000" in changed.text and "895/1000" in changed.text and "current estimate" in changed.text
    assert not re.search(r"which (?:board|branch)|what are your marks", changed.text, re.I)


async def test_FLOW_10_a_what_if_never_changes_the_real_score(public_chat):
    chat = Chat()
    await _cse_result(chat, "895/1000")
    tried = await chat.say("What if I scored 950 instead?")
    assert re.search(r"\bIf\b", tried.text) and "950" in tried.text
    assert (await chat.profile()).get("raw_marks") == 895
    real = await chat.say("Show my actual result again")
    assert "895/1000" in real.text and "950" not in real.text


async def test_FLOW_09_a_brother_has_his_own_score_and_the_student_keeps_theirs(public_chat):
    chat = Chat()
    await _cse_result(chat)
    his = await chat.say("I am asking for my brother now. He scored 810/1000.")
    assert "810" in his.text and "925" not in his.text
    mine = await chat.say("Go back to my estimate")
    assert "925/1000" in mine.text and "810" not in mine.text


# ---- side questions, refusals and complaints in the middle of a check ----------------------------------------------------
async def test_TALK_11_not_now_keeps_the_form_and_shows_no_fee(public_chat):
    """An older page still has the button. The form stays; any other question is answered (SRU, 2 Jan 2027)."""
    chat = Chat()
    await chat.say("What is the fee for CSE?")
    no = await chat.tap("Not now", contact_action="phone_skipped")
    assert no.phone_form and "can’t be skipped" in no.text and "B.Tech CSE" in no.text and not AMOUNT.search(no.everything)
    assert not no.name_asked and "counsellor_update" not in no.types and not no.chips
    assert not (await chat.say("Where can I play badminton?")).phone_form


async def test_TALK_12_why_the_number_is_explained_without_a_second_form(public_chat):
    chat = Chat()
    await chat.say("Show B.Tech CSE tuition.")
    why = await chat.say("Why do you need my number? Will someone call me?")
    assert "not a request for a call" in why.text and "separate and optional" in why.text and "can’t be skipped" in why.text
    assert not why.phone_form and why.done.get("keep_form") and not AMOUNT.search(why.text)
    assert "needs confirmation" not in why.text and (await chat.state()).get("gate_pending")


async def test_TALK_13_LANG_08_told_already_is_answered_once_in_the_chosen_language(public_chat):
    chat = Chat()
    await chat.tap("Calculate my scholarship")
    for answer in ("CSE", "TSBIE", "completed"):
        await chat.say(answer)
    english = await chat.say("Reply in English please")
    assert "reply in English" in english.text and "marks" in english.text
    await chat.say("925 out of 1000")
    told = await chat.say("Nenu marks already cheppanu, malli enduku adugutunnav?")
    assert "925/1000" in told.text and "subject group" in told.text and "nenu" not in told.text.lower()
    assert not re.search(r"what are your (?:final )?marks", told.text, re.I)
    done = await chat.say("MPC")
    assert "subject group" not in done.text and "marks (out of" not in done.text


async def test_a_goodbye_ends_the_conversation(public_chat):                                          # LANG-10
    chat = Chat()
    await chat.say("Where is SRU?")
    bye = await chat.say("Thanks, that’s all.")
    assert len(bye.text) < 60 and not bye.chips and not bye.cards and not bye.name_asked and "?" not in bye.text


async def test_no_answer_offers_only_try_again_and_no_name_question(public_chat):
    chat = Chat()
    for question in ("Tell me about the robotics research papers", "Who won the debate cup?", "What did the dean say?"):
        shown = await chat.say(question)
        assert shown.chips == ["Try again"] and not shown.name_asked and not shown.cards


# ---- the optional name ----------------------------------------------------------------------------------------------------
async def test_NAME_01_a_greeting_is_not_an_exchange(public_chat):
    chat = Chat()
    await chat.say("Hi")
    shown = await chat.say("Where is SRU located?")
    assert "Warangal" in shown.text and not shown.name_asked
    assert (await chat.state()).get("meaningful_count") == 1


async def test_TALK_06_NAME_02_the_name_is_asked_once_and_under_an_answer(public_chat):
    chat = Chat(gives_name=True)
    shown = [await chat.say(q) for q in ("Where is SRU located?", "How big is the campus?", "What clubs are available?")]
    assert [s.name_asked for s in shown].count(True) == 1 and not shown[0].name_asked
    assert all(s.text and not s.phone_form for s in shown) and "170" in shown[1].text
    asked = next(s for s in shown if s.name_asked)
    assert "video_recommendations" not in asked.types
    assert _prompt(asked) in wording.options("invite") + _about("the campus") + _about("campus life")


def _prompt(shown) -> str:
    return (shown.done.get("name_invitation") or {}).get("prompt") or ""


def _about(topic: str) -> list[str]:
    return [line.format(topic=topic) for line in wording.options("invite_about")]


@pytest.mark.parametrize("question, topic", [
    ("Where is the gym?", "the campus"), ("What clubs are available?", "campus life"), ("What are the library timings?", "the library"),
    ("What are the mess timings?", "hostel life"), ("What is the NIRF rank?", "SR University")])
async def test_the_name_is_asked_about_what_they_are_talking_about(public_chat, question, topic):
    """SRU, 23 Dec 2026: "It should be an interactive way, I mean natural way of response"."""
    chat = Chat()
    await chat.say("Where is SRU located?")
    asked = await chat.say(question)
    assert _prompt(asked) in _about(topic), asked
    met = await chat.say("Asha")
    assert met.text == f"Nice to meet you, Asha.\n\nWhat else would you like to know about {topic}?"


async def test_the_name_question_follows_the_students_language_and_topic(public_chat):
    chat = Chat()
    await chat.say("Where is SRU located?")
    asked = await chat.say("hostel lo food ela untundi?")
    assert _prompt(asked).startswith("Hostel gurinchi"), asked
    met = await chat.say("Asha")
    assert met.text.endswith("Hostel gurinchi inka emi telusukovali anukuntunnaru?")


async def test_NAME_03_real_selections_count_and_the_branch_stays(public_chat):
    chat = Chat()
    shown = [await chat.tap(b) for b in ("Explore Programmes", "Undergraduate (UG)", "B.Tech CSE", "Placements")]
    assert (await chat.state()).get("meaningful_count") >= 3
    assert shown[2].name_asked and not any(s.name_asked for s in shown[:2])
    await chat.give(name="Asha")
    assert "CSE placements" in (await chat.tap("Placements")).text


async def test_NAME_04_the_name_never_replaces_the_board_question(public_chat):
    chat = Chat()
    await chat.say("Where is SRU?")
    shown = await _to_the_board_step(chat)
    assert "board" in shown.text and not shown.name_asked      # an open step is finished first
    after = await chat.say("TSBIE")
    assert "status" in after.text and not after.name_asked


async def test_NAME_05_a_saved_name_is_used_once_not_in_every_reply(public_chat):
    chat = Chat()
    await _name_asked(chat)
    met = await chat.say("My name is Ananya")
    assert "Ananya" in met.text and not met.name_asked
    rest = [await chat.say(q) for q in ("CSE placements", "Is there wi-fi?")]
    assert not any("Ananya" in s.text or s.name_asked for s in rest)


FIRST = tuple(wording.options("name_first") + wording.options("name_only") + wording.options("name_why"))


async def _name_asked(chat: Chat):
    """Two answers, then the name question under the last one."""
    shown = [await chat.say(q) for q in ("Where is SRU located?", "How big is the campus?")]
    assert not shown[0].name_asked and shown[1].name_asked and "170" in shown[1].text, shown
    return shown[1]


def _only_the_name(shown, *, held: bool = True):
    assert shown.text.startswith(FIRST) and shown.name_asked and not shown.chips and not shown.phone_form, shown
    assert len(shown.cards) == 1 and bool(shown.cards[0].get("held")) is held and shown.done["sources"] == []


@pytest.mark.parametrize("message, fields, line", [
    ("What clubs are available?", {}, "name_first"), ("not now", {}, "name_only"), ("skip", {}, "name_only"),
    ("later", {}, "name_only"), ("no", {}, "name_only"), ("I don't want to tell", {}, "name_why"),
    ("why do you need my name?", {}, "name_why"), ("What is the name of the chancellor?", {}, "name_first"),
    ("asdf", {}, "name_first"), ("12345", {}, "name_only"), ("What are the CSE fees?", {}, "name_first"),
    ("Call me back", {}, "name_first"), ("Hi", {}, "name_only"), ("CSE placements", {"source": "button"}, "name_first"),
    ("Why should I choose SR University?", {"source": "button"}, "name_first")])
async def test_NAME_06_nothing_else_is_answered_until_the_name_is_there(public_chat, message, fields, line):
    """SRU, 23 Dec 2026: "User has to give a name, until that nobody can move forward". The reply fits what was said."""
    chat = Chat()
    await _name_asked(chat)
    shown = await chat.say(message, **fields)
    _only_the_name(shown, held=line == "name_first")
    assert shown.text in wording.options(line) and "?" not in shown.text
    assert shown.cards[0]["prompt"] in wording.options("name_ask")        # the question stands over the field, once
    assert not (await chat.profile()).get("name") and not public_chat.asked


async def test_NAME_06_an_older_page_cannot_skip_the_name(public_chat):
    chat = Chat()
    await _name_asked(chat)
    _only_the_name(await chat.tap("Not now", contact_action="name_skipped"), held=False)
    _only_the_name(await chat.say("What clubs are available?"))


async def test_NAME_06_a_reload_or_a_new_chat_is_not_a_way_around_it(public_chat):
    chat = Chat()
    await _name_asked(chat)
    _only_the_name(await Chat(chat.session, chat.conversation).say("What sports are there?"))
    new = Chat(chat.session)                                     # "New chat" in the same browser
    _only_the_name(await new.say("What sports are there?"))
    await new.give(name="Asha")
    assert "cricket" in (await new.say("What sports are there?")).text.lower()      # their question, once the name is there
    assert "ECE" in (await chat.say("ECE placements")).text


async def test_NAME_06_a_student_in_distress_is_always_answered(public_chat):
    chat = Chat()
    await _name_asked(chat)
    shown = await chat.say("I want to kill myself")
    assert not shown.text.startswith(FIRST) and "14416" in shown.text.replace("-", ""), shown


@pytest.mark.parametrize("said, name", [
    ("Asha", "Asha"), ("my name is Sai Teja", "Sai Teja"), ("K. Ravi Kumar", "K Ravi Kumar"), ("call me Bunny", "Bunny"),
    ("naa peru Lavanya", "Lavanya"), ("I am Mohammed Abdul Rahman", "Mohammed Abdul Rahman")])
async def test_a_typed_name_opens_the_chat_again(public_chat, said, name):
    chat = Chat()
    await _name_asked(chat)
    met = await chat.say(said)
    assert (await chat.profile()).get("name") == name and name.split()[0] in met.text and not met.name_asked
    assert "What else would you like to know about" in met.text
    assert "ECE" in (await chat.say("ECE placements")).text


async def test_a_name_and_a_question_in_one_message_are_both_taken(public_chat):
    chat = Chat()
    await _name_asked(chat)
    shown = await chat.say("I am Mahesh. Where is the gym?")
    assert (await chat.profile()).get("name") == "Mahesh" and "Block 1" in shown.text and not shown.name_asked


async def test_the_answers_own_buttons_come_back_with_the_greeting(public_chat):
    chat = Chat()
    for step in ("Explore programs offered at SR University", "Undergraduate programmes", "Engineering"):
        await chat.tap(step)
    asked = await chat.tap("B.Tech CSE")
    assert asked.name_asked and asked.chips, asked
    await chat.give(name="Asha")
    met = await chat.tap("Name saved", contact_action="name_saved")
    assert "Asha" in met.text and met.chips == asked.chips[:4] and not met.name_asked


@pytest.mark.parametrize("message, script", [("Mere liye kaun sa club accha hai?", "Iska jawab abhi milega"), ("campus lo gym ekkada undi?", "Daaniki ippude answer")])
async def test_the_name_is_asked_again_in_the_students_language(public_chat, message, script):
    chat = Chat()
    await _name_asked(chat)
    shown = await chat.say(message)
    assert shown.text.startswith(script) and shown.name_asked, shown


async def test_NAME_07_no_personal_question_on_the_turn_that_refuses_the_number(public_chat):
    chat = Chat()
    await chat.say("What is the average package?")
    gate = await chat.say("How much is the fee for CSE?")
    assert gate.phone_form and not AMOUNT.search(gate.text)
    no = await chat.tap("Not now", contact_action="phone_skipped")
    assert not no.name_asked and no.types == ["contact_details_form"] and not no.chips
    public_chat.answers.append("CSE students are placed with companies such as Amazon and TCS.")
    assert (await chat.say("CSE placements")).name_asked          # the next answer asks (SRU, 2 Jan 2027)


async def test_NAME_08_repeats_and_retries_do_not_count(public_chat):
    chat = Chat()
    await chat.say("Where is SRU?")
    await chat.say("Where is SRU?")
    key = "a" * 32
    await chat.tap("CSE placements", turn_key=key)
    await chat.tap("CSE placements", turn_key=key)
    assert (await chat.state()).get("meaningful_count") == 2


async def test_NAME_09_a_known_name_is_never_asked_for(public_chat):
    chat = Chat()
    await chat.give(name="Mahesh")
    shown = [await chat.say(q) for q in ("Where is SRU?", "How big is the campus?", "What is the highest package?")]
    assert not any(s.name_asked for s in shown)
    assert sum("Mahesh" in s.text for s in shown) <= 1


async def test_NAME_10_a_course_or_a_relative_is_never_a_name(public_chat):
    chat = Chat()
    await _name_asked(chat)
    for said in ("ECE", "I am asking for my daughter", "Actually I mean EEE"):
        _only_the_name(await chat.say(said))
        assert not (await chat.profile()).get("name"), said
    await chat.give(name="Ravi")
    last = await chat.say("Actually I mean EEE")
    assert "EEE" in last.text and "ECE" not in last.text.replace("EEE", "")


# ---- placements: the figure that was asked for, for the branch that was asked about ------------------------------------------
async def test_TALK_15_a_missing_median_is_said_plainly(public_chat):
    chat = Chat()
    await chat.say("How are CSE placements?")
    shown = await chat.say("I mean the median for CSE. Just the median.")
    assert "median" in shown.text and "CSE" in shown.text and "SR University hasn’t confirmed" in shown.text
    assert len(shown.text) < 220 and not AMOUNT.search(shown.text) and "LPA" not in shown.text
    assert not {"Hostel life", "Library timings", "Student clubs"} & set(shown.chips)


async def test_FLOW_02_the_branch_of_the_recruiter_question_is_kept(public_chat):
    chat = Chat()
    await chat.say("Placements by branch")
    await chat.say("ECE")
    shown = await chat.say("Which companies?")
    assert "ECE" in shown.text or "Electronics" in shown.text
    assert "CSE" not in shown.text and not re.search(r"were (?:selected|placed)", shown.text)


async def test_FLOW_03_a_repeated_question_never_drifts_to_another_subject(public_chat):
    chat = Chat(gives_name=True)
    shown = [await chat.say("CSE placements") for _ in range(4)]
    assert all("CSE" in s.text or "Computer Science" in s.text for s in shown)
    assert len({s.text for s in shown}) == 4
    for s in shown:
        assert not re.search(r"library|hostel|club", " ".join(s.chips), re.I)


async def test_SCOPE_08_a_headline_rate_is_limited_to_its_own_scope(public_chat):
    for question in ("Is 95% the placement rate for CSE this year?", "Is it true that 95% of CSE students are placed?",
                     "Did 95% of CSE get placed?"):
        shown = await Chat().say(question)
        assert "hasn’t confirmed" in shown.text and "whole university" in shown.text, question


async def test_SCOPE_09_a_branch_average_is_not_borrowed_from_engineering(public_chat):
    chat = Chat()
    shown = await chat.say("average package for CSE")
    assert "hasn’t confirmed" in shown.text and "LPA" not in shown.text and len(shown.chips) <= 3
    benchmark = await chat.tap("Engineering average package")
    assert "engineering" in benchmark.text and "LPA" in benchmark.text and "CSE" not in benchmark.text
    ece = await Chat().say("average package for ECE")
    assert "ECE" in ece.text and "LPA" in ece.text


async def test_SCOPE_10_patents_granted_are_not_mixed_with_filed(public_chat):
    for question in ("How many patents were granted?", "How many patents does SRU have granted?"):
        shown = await Chat().say(question)
        assert "159 patents granted" in shown.text and re.search(r"2,700\+.{0,20}applications", shown.text)
    filed = await Chat().say("How many patents has SRU filed?")
    assert filed.text.startswith("SRU reports **2,700+ patent applications** filed")


async def test_LANG_09_the_median_after_an_average_is_its_own_figure(public_chat):
    chat = Chat()
    assert "₹8–10 LPA" in (await chat.say("What is the average package?")).text
    shown = await chat.say("What about the median?")
    assert "SR University hasn’t confirmed **the median salary**" in shown.text
    assert "LPA" not in shown.text and "8" not in shown.text


# ---- when the model cannot be reached: what is on record for exactly this question, or an honest retry ----------------------
async def test_FLOW_08_room_details_have_no_price_and_the_price_has_its_own_step(public_chat):
    chat = Chat()
    rooms = await chat.say("Can I get hostel room details?")
    assert "AC, 2-sharing" in rooms.text and "study desk" in rooms.text and "₹" not in rooms.everything
    assert not rooms.phone_form and not rooms.done.get("retry")
    price = await chat.say("What is the fee for a shared room?")
    assert price.phone_form and "₹" not in price.everything


async def test_NAME_08_the_same_question_gets_its_answer_again(public_chat):
    chat = Chat()
    shown = [await chat.say("Where is SRU located?") for _ in range(3)]
    assert all("Ananthasagar" in s.text for s in shown)


async def test_a_question_that_leans_on_the_chat_is_not_answered_from_memory():
    history = [{"role": "user", "text": "What time does it close?"}, {"role": "model", "text": "At 6 PM."},
               {"role": "user", "text": "Where is the library?"}, {"role": "model", "text": "In Block 1."}]
    assert conversation.answered_before("where is the library", history) == "In Block 1."
    assert conversation.answered_before("What time does it close?", history) == ""
    busy = [{"role": "user", "text": "Who is the dean of CSE?"}, {"role": "model", "text": wording.options("busy")[0]}]
    assert conversation.answered_before("Who is the dean of CSE?", busy) == ""


async def test_TALK_13_a_language_alone_is_simply_noted(public_chat):
    chat = Chat()
    assert (await chat.say("Please reply in English")).text == "Sure, I’ll reply in English."
    shown = await chat.say("Canteen lo non veg unda?")
    assert shown.text.startswith("Yes. The SRU canteen serves non-veg food")


# ---- going back ---------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("words", ["Resume fee estimate", "Continue my fee estimate", "Back to the fee estimate", "continue estimate"])
async def test_GATE_04_the_skipped_estimate_can_be_picked_up_in_any_words(public_chat, words):
    chat = Chat()
    await chat.say("What are the B.Tech CSE fees?")
    await chat.tap("Not now", contact_action="phone_skipped")
    assert (await chat.say("Where can I play badminton?")).name_asked
    await chat.give(name="Asha")
    shown = await chat.say(words)
    assert shown.phone_form and "B.Tech CSE" in shown.text


@pytest.mark.parametrize("words", ["complete fee details", "Show the complete fee structure", "full fee estimate for CSE"])
async def test_a_request_for_the_whole_fee_is_not_a_request_to_continue(words):
    assert not fee_journey._CONTINUE.search(words)


@pytest.mark.parametrize("message", [
    "I am in second year and have only first-year marks",
    "I have only first year marks. Can I get scholarship?",
    "My 2nd year results are not out, just first year marks 440/470",
])
async def test_FLOW_07_first_year_marks_start_a_provisional_estimate(public_chat, message):
    """Final marks still to come: say an estimate is possible, and never offer a postgraduate course."""
    chat = Chat()
    first = await chat.say(message)
    assert "first-year marks are enough for a provisional estimate" in first.text
    assert "Postgraduate" not in first.text and not any("Postgraduate" in str(o) for o in first.options)
    assert not first.phone_form
    again = await chat.say("Continue assessment")
    assert "undergraduate" in again.text and "?" in again.text


async def test_FLOW_07_a_university_student_is_not_sent_to_the_scholarship_check(public_chat):
    from app.sru_agent import fee_coordinator, fee_intake
    for message in ("I am a B.Tech student in second year and have only first year semester marks",
                    "I got only first year results of my degree, when is the next sem exam?"):
        assert not fee_intake.has_only_first_year_marks(message)
        assert not fee_coordinator.scholarship_request(message)
    assert not fee_coordinator.scholarship_request("I have only first year marks, can I apply now?")


async def test_every_interest_a_student_names_is_heard(public_chat):
    """23 Dec 2026, live check: "drawing and biology" was answered with design alone, and a line about their parents."""
    one = await Chat().say("I love drawing")
    assert "B.Des" in one.text and "parents" not in one.text and "counsellor" not in one.text
    public_chat.answers.append("Biology leads to B.Sc. (Hons.) Agriculture, and drawing to B.Des.")
    both = await Chat().say("I love drawing and biology, no maths at all. Is there anything for me?")
    assert "Agriculture" in both.text and "B.Des" in both.text


def test_the_engineering_average_is_not_given_as_the_average_of_a_branch():
    from app.sru_agent import placements
    assert "all engineering branches" in placements.average_scope("B.Tech CSE") and "B.Tech CSE" in placements.average_scope("B.Tech CSE")
    assert placements.average_scope("B.Tech ECE") == ""          # has its own figure
