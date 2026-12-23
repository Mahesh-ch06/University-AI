"""Whole student conversations with the public settings (docs/116). The number in a test's name is the acceptance case
of the December 2026 conversation specification. No model is needed unless a test scripts its answers."""
import re

import pytest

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
async def test_TALK_11_after_not_now_the_fee_is_left_alone(public_chat):
    chat = Chat()
    await chat.say("What is the fee for CSE?")
    no = await chat.tap("Not now", contact_action="phone_skipped")
    assert not no.phone_form and not no.name_asked and "counsellor_update" not in no.types
    assert no.chips == ["↩️ Continue my fee estimate"]


async def test_TALK_12_why_the_number_is_explained_without_a_second_form(public_chat):
    chat = Chat()
    await chat.say("Show B.Tech CSE tuition.")
    why = await chat.say("Why do you need my number? Will someone call me?")
    assert "not a request for a call" in why.text and "separate and optional" in why.text and "Not now" in why.text
    assert not why.phone_form and why.done.get("keep_form") and not AMOUNT.search(why.text)
    assert "needs confirmation" not in why.text and (await chat.state()).get("gate_pending")


async def test_TALK_13_told_already_is_answered_once_in_the_chosen_language(public_chat):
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


async def test_a_goodbye_ends_the_conversation(public_chat):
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


async def test_NAME_02_the_name_is_asked_once_and_under_an_answer(public_chat):
    chat = Chat()
    shown = [await chat.say(q) for q in ("Where is SRU located?", "How big is the campus?", "What clubs are available?")]
    assert [s.name_asked for s in shown].count(True) == 1 and not shown[0].name_asked
    assert all(s.text and not s.phone_form for s in shown) and "170" in shown[1].text
    asked = next(s for s in shown if s.name_asked)
    assert "video_recommendations" not in asked.types
    assert (asked.done.get("name_invitation") or {}).get("prompt") == "By the way, what should I call you?"


async def test_NAME_03_real_selections_count_and_the_branch_stays(public_chat):
    chat = Chat()
    shown = [await chat.tap(b) for b in ("Explore Programmes", "Undergraduate (UG)", "B.Tech CSE", "Placements")]
    assert (await chat.state()).get("meaningful_count") >= 3
    assert not any(s.name_asked for s in shown[:3])
    assert "CSE placements" in shown[-1].text


async def test_NAME_04_a_skipped_name_leaves_the_board_question(public_chat):
    chat = Chat()
    await chat.say("Where is SRU?")
    await chat.say("How big is the campus?")
    shown = await _to_the_board_step(chat)
    assert "board" in shown.text and not shown.name_asked
    skipped = await chat.tap("Not now", contact_action="name_skipped")
    assert skipped.types.count("counsellor_board_selection") <= 1 and not skipped.phone_form
    after = await chat.say("TSBIE")
    assert "status" in after.text


async def test_NAME_05_a_saved_name_is_used_once_not_in_every_reply(public_chat):
    chat = Chat()
    for question in ("Where is SRU located?", "How big is the campus?", "What clubs are available?"):
        await chat.say(question)
    met = await chat.say("My name is Ananya")
    assert "Ananya" in met.text and not met.name_asked
    rest = [await chat.say(q) for q in ("CSE placements", "Is there wi-fi?")]
    assert not any("Ananya" in s.text or s.name_asked for s in rest)


async def test_NAME_06_a_refused_name_is_not_asked_again_even_after_a_reload(public_chat):
    chat = Chat()
    shown = [await chat.say(q) for q in ("Where is SRU located?", "How big is the campus?", "What clubs are available?")]
    assert any(s.name_asked for s in shown)
    no = await chat.tap("Not now", contact_action="name_skipped")
    assert not no.phone_form
    again = Chat(chat.session, chat.conversation)
    later = [await again.say(q) for q in ("CSE placements", "Is there wi-fi?", "What sports are there?", "ECE placements")]
    assert not any(s.name_asked or s.phone_form for s in later)


async def test_NAME_07_no_personal_question_on_the_turn_that_refuses_the_number(public_chat):
    chat = Chat()
    await chat.say("What is the average package?")
    gate = await chat.say("How much is the fee for CSE?")
    assert gate.phone_form and not AMOUNT.search(gate.text)
    no = await chat.tap("Not now", contact_action="phone_skipped")
    assert not no.name_asked and not no.cards and no.chips == ["↩️ Continue my fee estimate"]
    assert not (await chat.say("CSE placements")).name_asked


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
    shown = [await chat.say(q) for q in ("Where is SRU?", "How big is the campus?", "What clubs are available?")]
    assert any(s.name_asked for s in shown)
    for said in ("ECE", "I am asking for my daughter", "Actually I mean EEE"):
        last = await chat.say(said)
        assert not (await chat.profile()).get("name"), said
    assert "EEE" in last.text and "ECE" not in last.text.replace("EEE", "")


# ---- placements: the figure that was asked for, for the branch that was asked about ------------------------------------------
async def test_TALK_15_a_missing_median_is_said_plainly(public_chat):
    chat = Chat()
    await chat.say("How are CSE placements?")
    shown = await chat.say("I mean the median for CSE. Just the median.")
    assert "median" in shown.text and "CSE" in shown.text and "can’t yet confirm" in shown.text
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
    chat = Chat()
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
