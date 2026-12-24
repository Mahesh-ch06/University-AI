"""Faults found when about 500 student questions were asked with the real model (23 Dec 2026).

Each test covers the kind of fault, with other wording than the question it was found with where that is possible."""
import json
import re

import pytest

from app.sru_agent import (
    answer_check,
    citations,
    counsellor_format,
    counsellor_updates,
    details_forms,
    fee_access,
    fee_intake,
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
    assert not reply.text.startswith("Yes") and "I don’t have a confirmed bus from **Nizamabad** yet" in reply.text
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


# ---- the second reading of the answers (24 Dec 2026) ----------------------------------------------------------------------

def test_lists_keep_counting_and_an_empty_note_goes():
    text = "Do this:\n\n1. Register online.\n2. Fill in your details.\n3. Pay ₹999 [P1a2b].\n4. Submit the form.\n\n> [!NOTE]\n> It closes on 3 May."
    left = citations.without(text, {"Pay ₹999.", "It closes on 3 May."})
    assert "3. Submit the form." in left and "4." not in left and "[!NOTE]" not in left
    assert fee_access.renumbered("1. a\n2. b\n\nText\n\n1. c\n2. d") == "1. a\n2. b\n\nText\n\n1. c\n2. d"


@pytest.mark.parametrize("sentence, expected", [
    ("The provided passages do not mention pets.", "SR University hasn’t confirmed anything about pets."),
    ("The handbook does not specify the closing time.", "SR University hasn’t confirmed the closing time."),
    ("The available documents don't state whether guests may stay.", "SR University hasn’t confirmed whether guests may stay."),
])
def test_what_is_missing_is_named(sentence, expected):
    assert counsellor_updates.polish(sentence) == expected


def test_a_note_stays_a_note_when_its_sentence_is_replaced():
    text = "Apply on the portal.\n\n> [!NOTE]\n> The available sources do not specify a date. You can check it with the Admissions Office."
    assert "> [!NOTE]\n> SR University hasn’t confirmed a date. You can" in counsellor_updates.polish(text)


def test_a_nameless_gap_under_a_complete_answer_goes_for_one_question_only():
    text = "The hostel has separate blocks for boys and girls. This information is not in the provided sources."
    alone = counsellor_updates.polish(text, "Are the hostels separate?", single=True)
    assert alone == "The hostel has separate blocks for boys and girls."
    assert counsellor_updates.needs_update(counsellor_updates.polish(text, "Are the hostels separate, and is there a pool?", single=False))
    whole = counsellor_updates.polish("This information is not in the provided sources.", "Can I do an internship abroad?", single=True)
    assert whole == "SR University hasn’t confirmed whether you can do an internship abroad."


def test_the_fee_card_is_named_once():
    text = "The four-year tuition is **₹14,99,000** as per 2027-28 fees, as per Admissions Office."
    assert postprocess.said_once(text) == "The four-year tuition is **₹14,99,000** as per the Admissions Office’s 2027-28 fees."


@pytest.mark.parametrize("message", ["my father cannot afford high fees, I got 870 marks", "it is too costly for us, I have 82%"])
def test_marks_in_a_worry_are_not_a_price(message):
    assert fee_access.worries_about_cost(message)
    assert not fee_access.worries_about_cost(message + ", is it 3 lakh?")


@pytest.mark.parametrize("message, basis", [
    ("How is the scholarship decided?", True), ("On what basis is the scholarship given at SRU?", True), ("scholarship criteria", True),
    ("How is my scholarship calculated?", False), ("How much scholarship will I get?", False), ("How is the hostel?", False),
])
def test_the_basis_of_a_scholarship_is_not_an_amount(message, basis):
    assert fee_access.asks_how_scholarships_are_decided(message) is basis


@one_loop
async def test_how_a_scholarship_is_decided_needs_no_number(public_chat):  # noqa: F811
    shown = await Chat().say("How is the scholarship decided?")
    assert not shown.phone_form and "JEE Main percentile" in shown.text and "TG EAPCET rank" in shown.text
    assert not re.search(r"\d", shown.text)


@one_loop
async def test_a_misspelt_scholarship_question_keeps_its_figures_back(public_chat):  # noqa: F811
    public_chat.answers = ["Merit scholarships run from 10% to 40% of tuition."]
    shown = await Chat().say("scolarship detials")
    assert shown.phone_form and "40%" not in shown.text


@one_loop
async def test_giving_the_name_does_not_end_the_subject(public_chat):  # noqa: F811
    chat = Chat(gives_name=True)
    await chat.say("Is biryani available in the canteen?")
    await chat.say("Which biryani?")
    shown = await chat.say("What is the price?")
    assert not shown.phone_form and "biryani" in shown.text and "canteen" in shown.text


def test_only_the_name_turn_is_left_out():
    met = wording.line("met", name="Asha", english=True)[0]
    history = [{"role": "user", "text": "What is the bus timing?"}, {"role": "model", "text": "It runs on weekdays."},
               {"role": "user", "text": "Name saved"}, {"role": "model", "text": f"{met}\n\nWhat next?"}]
    assert [h["text"] for h in wording.without_introductions(history)] == ["What is the bus timing?", "It runs on weekdays."]
    kept = [{"role": "user", "text": "I am Asha. How are placements?"}, {"role": "model", "text": f"{met}\n\nThey are ..."}]
    assert wording.without_introductions(kept) == kept


@pytest.mark.parametrize("message, town", [
    ("Does it come to Kazipet station?", "Kazipet"), ("will the bus stop at Karimnagar bus stand", "Karimnagar"),
    ("Does it come to the campus?", None), ("Does it cost more?", None),
])
def test_where_the_bus_goes_is_asked_about_the_bus(message, town):
    history = [{"role": "user", "text": "Is there a bus from Hanamkonda?"}, {"role": "model", "text": "Yes."},
               {"role": "user", "text": "What time does it start?"}, {"role": "model", "text": "Ask the office."}]
    assert open_question.about_the_bus(message, history) == (f"Is there a bus from {town}?" if town else None)
    assert open_question.about_the_bus(message, history[:0]) is None


def test_the_model_is_told_not_to_guess_admission_dates_or_reviews():
    assert "are not the dates admissions open or close" in citations.UNSTATED_RULE
    assert "never guess why one is good or bad" in citations.UNSTATED_RULE


def test_scores_given_earlier_need_no_source():
    history = [{"role": "user", "text": "I finished intermediate with 870 marks in MPC, is the fee 2,50,000?"}]
    own = fee_intake.own_scores(history).split()
    assert "870" in own and "87" in own and "250000" not in own


def test_the_question_itself_is_searched_when_the_chat_was_about_placements():
    from types import SimpleNamespace
    from app.sru_agent import handbook_context, knowledge
    question = "What is IEP?"
    placements = "[placements] SRU's highest package is 51 LPA with 3,500 internships."
    found = handbook_context.recover_for_turn(question, placements, None, SimpleNamespace(repeat=False, multi=False, asks=[question]))
    assert found.startswith(placements) and "3 years of study in India + 1 year in the USA" in found
    query = handbook_context._contextual_query("Are internships compulsory?", active_topic="placements")
    assert any("full-semester industry internship" in hit["text"].lower() for hit in knowledge.search(query, k=3))


# ---- 24 Dec 2026: what the third reading still found -----------------------------------------------------------------
@pytest.mark.parametrize("said", [
    "Admissions for the upcoming academic year typically begin around July and August, following the results.",
    "Applications usually open in March.",
    "The university starts admissions in May every year.",
])
def test_the_month_admissions_open_is_never_made_up(said):
    semester = "* **Odd Semester**: July/August to November/December. Classes begin in July."
    out, problems = answer_check.check(said, sources=[semester])
    assert out.startswith("Admissions are currently open at SR University for the **2027–28** academic year.") and problems
    assert not re.search(r"\b(?:March|May|July|August)\b", out)


def test_a_month_from_a_source_and_other_months_stay():
    source = "Applications for 2027-28 open in March and close in June."
    said = "Applications open in March. The odd semester runs from July to December."
    assert answer_check.check(said, sources=[source]) == (said, [])
    kept = "The odd semester runs from July to December, and you may apply online."
    assert answer_check.check(kept, sources=[]) == (kept, [])


def test_nobody_guesses_why_online_reviews_are_bad():
    said = ("Online reviews for any institution often reflect individual personal experiences, such as hostel complaints.\n"
            "SR University is ranked 91st in Engineering in NIRF 2025.")
    out, problems = answer_check.check(said, sources=[])
    assert out == answer_check._reviews_line() + "\nSR University is ranked 91st in Engineering in NIRF 2025." and problems
    kept = "I haven’t read the reviews. Which part worries you?"
    assert answer_check.check(kept, sources=[]) == (kept, [])


@pytest.mark.parametrize(("asked", "gap"), [
    ("When do admissions start?", "when admissions start"),
    ("Where can I park my bike?", "where you can park your bike"),
    ("What is the last date to apply?", "the last date to apply"),
    ("when is the convocation", "when the convocation is"),
    ("How many days do refunds take?", "how many days refunds take"),
])
def test_a_gap_names_what_was_asked(asked, gap):
    assert counsellor_updates.polish(counsellor_updates.MISSING, asked, single=True) == f"SR University hasn’t confirmed {gap}."


def test_a_gap_is_not_named_after_a_question_that_was_partly_answered():
    text = f"The hostel has AC rooms.\n{counsellor_updates.MISSING}"
    assert "AC rooms" in counsellor_updates.polish(text, "What are the hostel rooms and timings?", single=False)
    assert "hasn’t confirmed the hostel rooms" not in counsellor_updates.polish(text, "What are the hostel rooms and timings?")


def test_a_statement_gets_no_line_about_something_unnamed():
    text = f"A separate SRU entrance exam is not required for B.Tech admission.\n{counsellor_updates.MISSING}"
    out = counsellor_updates.polish(text, "She also wrote EAMCET, rank near 30000")
    assert out == "A separate SRU entrance exam is not required for B.Tech admission."


@pytest.mark.parametrize("asked", ["Can I get any help with money?", "Is there financial help for students?", "any support for expenses"])
def test_help_with_money_is_about_support(asked):
    assert fee_access.worries_about_cost(asked)


def test_the_bus_answer_does_not_speak_of_sections():
    facts = json.loads((quick_facts.__file__ and __import__("pathlib").Path(quick_facts.__file__).parent
                        / "knowledge_base" / "verified_facts.json").read_text())
    bus = next(f for f in json.loads(json.dumps(facts))["facts"] if f["fact_id"] == "fact.campus.transport")
    assert "section" not in bus["statement"] and not re.search(r"\d[:.]\d\d|\d ?[AP]M", json.dumps(bus))


# ---- faults of the third reading, 24 Dec 2026 --------------------------------------------------------------------------

@pytest.mark.parametrize("asked", ["What is IEP?", "what's MBA", "What is B.Tech ECE?", "what is cse"])
def test_what_a_course_is_stays_a_question_of_its_own(asked):
    state = {open_question.KEY: "Which companies recruit from SRU?"}
    assert open_question.resolve(asked, state, waiting=None, answers_step=False) is None


@pytest.mark.parametrize("asked", ["what about ECE?", "and ECE", "what is it for ECE?", "ECE"])
def test_a_course_name_alone_still_goes_on_with_the_last_question(asked):
    state = {open_question.KEY: "Which companies recruit from SRU?"}
    whole = open_question.resolve(asked, state, waiting=None, answers_step=False)
    assert whole and "ECE" in whole and "recruit" in whole


@one_loop
async def test_the_iep_question_reaches_the_model_as_it_was_asked(public_chat):  # noqa: F811
    chat = Chat()
    public_chat.answers.append("SR University has not published details on internships abroad.")
    await chat.send("Can I do an internship abroad?")
    public_chat.answers.append("The International Engineering Programme starts at SRU and finishes in the USA.")
    shown = await chat.send("What is IEP?")
    assert public_chat.asked[-1].rstrip().endswith("What is IEP?")
    assert "finishes in the USA" in shown.text


def test_a_total_is_never_called_tuition():
    fee = fees.calculate_fee("B.Tech CSE")
    said = "The full-course tuition for B.Tech CSE is **₹14,99,000** for all four years."
    out, problems = answer_check.check(said, fee_result=fee, said="How much for 4 years total?")
    assert out == ("The full-course total for B.Tech CSE is **₹14,99,000** for all four years. "
                   "That covers tuition and the university’s other charges.") and problems


@pytest.mark.parametrize("said", [
    "Tuition is ₹3,40,000 a year.",
    "Semester 1 tuition is ₹1,70,000.",
    "The four years come to ₹14,99,000, including tuition and examination fees.",
    "Tuition starts at ₹3,40,000 a year, and the four years come to ₹14,99,000.",
])
def test_a_right_fee_sentence_is_left_alone(said):
    assert answer_check.check(said, fee_result=fees.calculate_fee("B.Tech CSE"), said="total fee?") == (said, [])


@pytest.mark.parametrize(("asked", "gap"), [
    ("Does Google come?", "whether Google comes"),
    ("Does SRU have a swimming pool?", "whether it has a swimming pool"),
    ("Do companies visit for civil?", "whether companies visit for civil"),
    ("does the bus go", None),
    ("Does it come?", None),
])
def test_a_does_question_names_its_gap(asked, gap):
    out = counsellor_updates.polish(counsellor_updates.MISSING, asked, single=True)
    assert out == (f"SR University hasn’t confirmed {gap}." if gap else counsellor_updates.MISSING)


def test_bus_times_are_never_referred_to_a_programme_notice():
    gap = guidance.helpful_gap("I asked about bus timings", "")
    assert "transport department" in gap and "programme and batch" not in gap


@one_loop
async def test_an_entrance_exam_does_not_lead_to_attendance(public_chat):  # noqa: F811
    public_chat.answers.append("You can still apply for B.Tech admission. An entrance exam is not required.")
    shown = await Chat().send("I have not written any entrance exam")
    assert "attendance" not in shown.text.lower()


STORY = ("Hello, I am from Nizamabad, I finished my intermediate with 870 marks in MPC and I also wrote EAMCET but the rank is not "
         "good, my father is a farmer and we want a good college which is not too costly and also near, please guide me")


@pytest.mark.parametrize(("said", "state", "unasked"), [
    ("He also wrote EAMCET, rank around 25000", {"active_topic": "eligibility"}, True),
    ("Is CSE possible for me?", {}, True),
    ("yes", {"active_topic": "eligibility"}, False),
    ("and what if he gets 95 percent", {"active_topic": "scholarship"}, False),
    ("How much is the fee for CSE?", {}, False),
])
def test_the_number_form_is_only_for_a_price_somebody_asked_for(said, state, unasked):
    from app.sru_agent import agent
    assert agent._tells_without_price(said, state) is unasked


@one_loop
async def test_a_fee_tool_nobody_asked_for_brings_no_form():
    from app.sru_agent import tools
    ctx = {"session_id": "s", "profile": {}, "fee_needs_phone": True, "no_price_asked": True, "message": STORY}
    out = await tools.run_tool("calculate_fee", {"program": "cse", "percent": 87}, ctx)
    assert out["status"] == "not_needed" and "₹" not in str(out) and not ctx.get("fee_phone_asked")
    ctx["no_price_asked"] = False
    assert (await tools.run_tool("calculate_fee", {"program": "cse", "percent": 87}, ctx))["status"] == "needs_mobile_number"


@one_loop
async def test_a_worry_about_money_is_answered_while_the_number_form_is_open(public_chat):  # noqa: F811
    chat = Chat()
    assert (await chat.send("What is the B.Tech CSE fee?")).types == ["contact_details_form"]
    shown = await chat.send("Can I get any help with money?")
    assert "Scholarships" in shown.text and "Education loans" in shown.text and "contact_details_form" not in shown.types


def test_no_form_is_mentioned_when_none_is_there():
    from app.sru_agent import details_forms as forms
    text = ("Your 870 marks meet the 55% needed for B.Tech.\n\n1. **Send your details:** Complete the form with your 10-digit mobile "
            "number.\n2. **Pick a branch:** Compare CSE and ECE.\n\nPlease fill in the form below so we can go on.")
    out = forms.without_absent_form(text, [])
    assert out == "Your 870 marks meet the 55% needed for B.Tech.\n\n1. **Pick a branch:** Compare CSE and ECE."
    assert forms.without_absent_form(text, [{"type": "contact_details_form"}]) == text
    kept = "Submit your application through the online form with your details at https://admission.sru.edu.in/."
    assert forms.without_absent_form(kept, []) == kept


def test_nothing_weak_is_said_about_another_university():
    assert "Never say another university is weaker" in citations.UNSTATED_RULE
