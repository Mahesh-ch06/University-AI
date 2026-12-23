"""Faults found when about 500 student questions were asked with the real model (23 Dec 2026).

Each test covers the kind of fault, with other wording than the question it was found with where that is possible."""
import json
import re

import pytest

from app.sru_agent import (
    answer_check,
    citations,
    counsellor_format,
    details_forms,
    fee_access,
    fees,
    focused_answers,
    guidance,
    interaction,
    open_question,
    places,
    postprocess,
    quick_facts,
    wording,
)
from app.sru_agent.lingo import detect
from tests.journeys import Chat, public_chat  # noqa: F401

one_loop = pytest.mark.asyncio(loop_scope="session")      # these share the database pool with the other chat tests


# ---- a reply loses only its wrong sentence, and keeps the way it was written -------------------------------------------

PASSAGES = [
    {"id": "[campus:1]", "text": "SRU buses operate Monday through Friday and cover Kazipet, Hanamkonda and Warangal."},
    {"id": "[agri:1]", "text": "The School of Agriculture and its B.Sc. (Hons.) Agriculture programme are accredited by ICAR."},
]


def test_a_removed_sentence_leaves_the_rest_as_it_was_written():
    text = ("Here is what SRU offers:\n\n- **Library:** It has 53,111 books. It closes at 3:00 AM.\n"
            "- **Gym:** It stands beside Block 1.\n\nWhat would you like to see first?")
    kept = citations.without(text, {"It closes at 3:00 AM."})
    assert kept == text.replace(" It closes at 3:00 AM.", "")


def test_a_list_item_goes_with_its_only_sentence():
    kept = citations.without("Two facts:\n\n1. The gym is beside Block 1.\n2. The library closes at 3:00 AM.",
                             {"The library closes at 3:00 AM."})
    assert kept == "Two facts:\n\n1. The gym is beside Block 1."


def test_a_sentence_that_leans_on_a_removed_one_goes_too():
    kept = citations.without("SRU has 40 blocks. This is the highest in India. The gym is beside Block 1.", {"SRU has 40 blocks."})
    assert kept == "The gym is beside Block 1."


@pytest.mark.parametrize("name", ["J.P. Morgan", "Dr. Rao", "B.Sc. (Hons.) Agriculture", "M.Sc. Physics"])
def test_a_name_with_a_dot_is_not_the_end_of_a_sentence(name):
    text = f"SRU mentions {name} on its site. The gym is beside Block 1."
    assert citations.without(text, {"The gym is beside Block 1."}) == f"SRU mentions {name} on its site."


@pytest.mark.parametrize("claim, right", [
    ("SRU buses run on Wednesday.", True), ("No, buses do not operate on Saturday.", True), ("SRU buses run on Sunday.", False)])
def test_days_inside_and_outside_a_stated_range(claim, right):
    assert citations.supports(claim, PASSAGES[0]["text"])[0] is right


def test_the_place_of_a_passage_in_the_list_is_never_shown():
    assert citations.strip_markers("Sports are played near Block 3 [10].") == "Sports are played near Block 3."


def test_the_gap_is_named_only_when_the_student_asked_about_it():
    cite = {"kept": "ECE covers circuits and signals.", "supported_claims": ["ECE covers circuits and signals."],
            "contradicted": [("The course began in 2001.", "", "year")]}
    assert guidance.conflict_reply("What do I study in ECE?", cite, "") == "ECE covers circuits and signals."


# ---- amounts ----------------------------------------------------------------------------------------------------------

def test_an_amount_nobody_asked_for_goes_without_a_note_about_fees():
    out, problems = answer_check.check("The canteen serves chicken biryani. A plate is ₹98,765.", said="Is biryani available?")
    assert problems and "₹" not in out and "biryani" in out
    assert "confirm" not in out.lower()


def test_an_empty_list_number_is_not_left_behind():
    out, _ = answer_check.check("1. The gym is beside Block 1.\n2. ₹98,765 is the deposit.", said="Tell me about the gym")
    assert not re.search(r"(?m)^\s*\d\.\s*$", out)


@pytest.mark.parametrize("question, expected", [
    ("How much for all 4 years?", "full_course_total"), ("What is the yearly tuition?", "tuition_first_year")])
def test_a_wrong_amount_is_replaced_by_the_calculators_own(question, expected):
    fee = fees.calculate_fee("btech_cse")
    line = counsellor_format.engine_line(fee, question)
    assert fee[expected] in line
    out, problems = answer_check.check("The total is ₹98,76,543.", fee_result=fee, said=question, exact=line)
    assert problems and out == line and "98,76,543" not in out


def test_the_calculators_line_needs_a_finished_estimate():
    assert counsellor_format.engine_line(None) == "" and counsellor_format.engine_line({"status": "error"}) == ""


def test_the_offer_stays_when_its_value_is_held_back():
    kept, removed = fee_access.withhold("- A free laptop worth ₹85,000, for a JEE Main rank in the top 20,000.\n- Tuition ₹3,40,000 a year.")
    assert removed and "free laptop, for a JEE Main rank in the top 20,000" in kept and "₹" not in kept


@pytest.mark.parametrize("message", ["What about the year 2026?", "How many years?", "I got 98%", "and the duration?"])
def test_a_message_with_its_own_subject_is_not_taken_for_a_price(message):
    history = [{"role": "user", "text": "Tell me about MBA"}]
    assert open_question.about_money(message, {}, history, waiting=None, answers_step=False) is None


@pytest.mark.parametrize("before, message, expected", [
    ("Tell me about MBA", "How much?", "MBA fee: How much?"),
    ("What is the B.Tech CSE fee?", "per year or per semester?", "B.Tech CSE fee: per year or per semester?"),
    ("Tell me about placements", "average kitna hai", "Placement package: average kitna hai")])
def test_a_bare_price_question_keeps_its_subject(before, message, expected):
    history = [{"role": "user", "text": before}]
    assert open_question.about_money(message, {}, history, waiting=None, answers_step=False) == expected


def test_comparing_fees_does_not_name_the_course_of_the_last_question():
    state = {"active_program": "btech_civil"}
    assert "Civil" not in details_forms.fee_topic("which one has the lowest fee", state)
    assert "Civil" in details_forms.fee_topic("what is the fee", state)


# ---- places and travel --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("message", ["Which biryani?", "What kind of biryani do you have?"])
def test_which_dish_is_not_answered_with_yes(message):
    history = [{"role": "user", "text": "Is biryani available?"}]
    answer = places.read(message, {}, history)
    assert answer and "Hyderabadi chicken dum biryani" in answer.reply.text and not answer.reply.text.startswith("Yes")


@pytest.mark.parametrize("message", ["Hanamkonda nundi", "from Karimnagar?"])
def test_a_town_after_a_bus_question_asks_for_that_bus(message):
    full = open_question.about_the_bus(message, [{"role": "user", "text": "bus facility unda"}])
    town = re.search(r"Hanamkonda|Karimnagar", message)[0]
    reply = focused_answers.read(full, [], source="typed")
    assert town in reply.text and reply.text.startswith("Yes") and "Monday through Friday" in reply.text
    assert open_question.about_the_bus(message, [{"role": "user", "text": "Where is SRU?"}]) is None


def test_a_town_off_the_listed_routes_is_not_promised_a_bus():
    reply = focused_answers.read("Is there a bus from Nizamabad?", [], source="typed")
    assert not reply.text.startswith("Yes") and "unconfirmed" in reply.text
    both = focused_answers.read("Do the buses come to Karimnagar or Nizamabad?", [], source="typed")
    assert "unconfirmed" in both.text


# ---- courses, ranks and signs --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("message, way", [
    ("Is there a weekend MBA?", "weekend"), ("Do you have part time M.Tech?", "part-time"), ("Is there an online MBA?", "online")])
def test_a_course_in_an_unconfirmed_form_is_not_confirmed(message, way):
    answer = quick_facts._offered_answer(message)
    assert not answer.text.startswith("Yes") and "can’t confirm a" in answer.text and way in answer.text


@one_loop
async def test_first_in_india_leads_with_the_ranks_sru_has(public_chat):  # noqa: F811
    shown = await Chat().say("Is SRU number one in India?")
    first = shown.text.split(". ")[0]
    assert "91st" in first and "101–150" in first and "isn’t" not in first and "first overall" in shown.text


def test_formula_signs_become_plain_text():
    assert postprocess.plain_signs(r"a CGPA of $\ge 3.50$ in $\text{Year 1}$ \o/") == r"a CGPA of ≥ 3.50 in Year 1 \o/"
    assert postprocess.plain_signs("between $500 and $600") == "between $500 and $600"


# ---- language ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, code", [
    ("ammayilaku hostel unda", "te"), ("campus chudachu na", "te"), ("hostel enna rules irukku", "ta"), ("hostel kaisa hai", "hi")])
def test_languages_written_in_english_letters(text, code):
    assert detect.detect(text).language == code


# ---- the conversation itself ----------------------------------------------------------------------------------------------

@one_loop
async def test_only_dots_get_a_short_line_and_no_facts(public_chat):  # noqa: F811
    chat = Chat()
    shown = await chat.say("...")
    assert wording.from_book(shown.text) and not shown.cards
    after = await chat.say("ok")
    assert wording.from_book(after.text) and "?" not in after.text


@one_loop
async def test_already_said_owns_the_repetition(public_chat):  # noqa: F811
    chat = Chat(gives_name=True)
    await chat.say("What clubs are there?")
    shown = await chat.say("You already told me that")
    assert "repeated myself" in shown.text
    assert interaction.told_already("I already told you my marks") and not interaction.says_repeated("I already told you my marks")


@pytest.mark.parametrize("message", ["do you share my number with others?", "Who can see my phone number?"])
@one_loop
async def test_who_sees_the_number(public_chat, message):  # noqa: F811
    shown = await Chat().say(message)
    assert "admissions team" in shown.text and "info@sru.edu.in" in shown.text
    assert "third part" not in shown.text


@one_loop
async def test_a_worry_about_cost_is_not_met_with_a_phone_form(public_chat):  # noqa: F811
    shown = await Chat().say("we want a good college that is not too costly, please guide me")
    assert not shown.phone_form and "scholarship" in shown.text.lower() and "₹" not in shown.text


@one_loop
async def test_the_step_itself_has_no_button_back_to_it(public_chat):  # noqa: F811
    from app.sru_agent import agent, fee_journey
    done = {"answer": "Which programme level interests you?", "cards": [{"type": "counsellor_choice"}],
            "_chips_raw": [fee_journey.RESUME], "_chips_options": False}
    done = await agent._checked_chips(done, "how", "answer-faults", None)
    assert fee_journey.RESUME not in json.dumps(done, ensure_ascii=False)
