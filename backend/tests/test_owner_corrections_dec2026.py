"""The five corrections the university gave on 24 Dec 2026, and passage headings that reached a student (docs/116)."""
import json
import re
import sqlite3
from pathlib import Path

import pytest

from app.sru_agent import (answer_check, citations, counsellor_updates, fact_service, fee_access, fees, focused_answers, language_turn, open_question,
                           programme_catalogue, standing, wording)
from app.services import guardrail_service
from app.sru_agent.response_builder import answer_citations
from tests.journeys import Chat, public_chat  # noqa: F401

one_loop = pytest.mark.asyncio(loop_scope="session")
INDEX = Path(__file__).resolve().parents[1] / "chroma_data" / "chroma.sqlite3"
CLOCK = re.compile(r"\d[:.]\d\d|\d ?[ap]\.?m\b", re.I)


def ask(message, state=None, history=(), **more):
    return standing.read(message, state or {}, list(history), source="typed", **more)


# ---- 1. admissions are open -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said", [
    "Are admissions open?", "Is admission open for 2027?", "When do admissions start?", "admissions open undha", "can i apply now",
    "admissions eppudu start avutayi", "admission kab shuru hoga", "అడ్మిషన్లు ఎప్పుడు మొదలవుతాయి?", "एडमिशन कब शुरू होंगे?",
    "Have admissions started?", "Is the application open now?", "Hi, I am a parent. Has the admission process begun for next year?",
    "क्या अभी एडमिशन चल रहे हैं?", "అడ్మిషన్లు జరుగుతున్నాయా?", "When will the admission process start?", "admissions chalu ayyaya", "still taking admissions?"])
def test_admissions_are_open_in_every_wording(said):
    text = ask(said).text
    assert "currently open" in text and "2027–28" in text and "start your application today" in text
    assert text.endswith("Which course are you interested in? I can help you with eligibility, scholarships and fees.")


@pytest.mark.parametrize("said", [
    "last date to apply", "What is the last date for admission?", "admission deadline", "When will admissions close?", "Did admissions close?",
    "एडमिशन की अंतिम तिथि क्या है", "So by which month should I finish applying?", "until when can I apply?", "eppudu varaku apply cheyyachu?",
    "kab tak apply kar sakte hain?", "what's the cut off date for applying", "up to when are applications accepted"])
def test_no_closing_date_is_made_up(said):
    text = ask(said).text
    assert text == ("Admissions are currently open. However, I don’t have a confirmed application closing date yet. "
                    "You can still start your application now.")


@pytest.mark.parametrize("said", [
    "What documents are needed for admission?", "How do I apply?", "What is the admission process?", "When should I join the hostel?", "what is the cutoff for CSE admission",
    "are admissions counsellors available", "is admission process online?", "by when should I pay the fee", "Is admission open for LLB?", "is the 2028 intake open?", "admission fee last date",
    "Is hostel admission open?", "PhD admissions open?", "When do classes start?", "last date to pay exam fee"])
def test_other_questions_keep_their_own_answer(said):
    assert ask(said) is None


def test_too_late_is_not_answered_yes():
    for said in ("Is it too late to apply?", "is it late to apply"):
        assert ask(said).text.startswith("Admissions are currently open")


def test_a_known_course_is_not_asked_again():
    shown = ask("Are admissions open?", {"active_program": "btech_cse"})
    assert "**B.Tech CSE**" in shown.text and "Which course" not in shown.text and shown.agreed == "B.Tech CSE eligibility"


@one_loop
async def test_the_course_after_admissions_goes_on_with_what_was_offered(public_chat):  # noqa: F811
    chat = Chat()
    await chat.send("Are admissions open?")
    shown = await chat.send("B.Tech CSE")
    assert shown.text == "**B.Tech CSE** it is! Shall we check eligibility first, or look at the scholarships or the fees?"
    assert shown.chips == ["Eligibility", "Scholarships", "Fees"]
    assert "**B.Tech CSE** eligibility" in (await chat.send("yes")).text


@one_loop
async def test_one_question_ends_the_telugu_answer(public_chat):  # noqa: F811
    chat = Chat()
    shown = await chat.send("admissions eppudu start avutayi")
    assert shown.text.count("?") == 1 and shown.text.endswith("fees vishayamlo nenu help chestanu.")
    assert "Mundu eligibility chuddama" in (await chat.send("CSE")).text


def test_another_year_says_what_is_open_now():
    text = focused_answers.read("Is the 2028 intake open?", [], source="typed").text
    assert text.startswith("Admissions are currently open for the **2027–28** academic year.") and "2028" in text


def test_the_answer_stops_when_the_fact_is_withdrawn(monkeypatch):
    monkeypatch.setattr(standing.fact_service, "get_fact", lambda key: None)
    assert ask("Are admissions open?") is None and standing.closing_line() is None
    assert answer_check.check("Admissions open in March.", sources=[])[0] == answer_check.INTAKE_GAP


@pytest.mark.parametrize("said", [
    "Admissions typically begin in July.", "SR University hasn’t confirmed when admissions open.", "I don't know whether admissions are open yet."])
def test_the_model_cannot_say_otherwise(said):
    out, problems = answer_check.check(said, sources=[])
    assert out.startswith("Admissions are currently open") and problems


def test_a_made_up_closing_month_becomes_the_owner_line():
    out, _ = answer_check.check("The last date for applications is usually in June.", sources=[])
    assert out == standing.closing_line()[0]


# ---- 2. online reviews ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said", [
    "why does google reviews show bad comments", "Google reviews are bad", "I saw negative reviews online", "google lo bad reviews unnayi",
    "गूगल पर रिव्यू खराब हैं", "గూగుల్ రివ్యూలు బాగోలేవు", "The reviews are terrible"])
def test_reviews_are_taken_seriously(said):
    text = ask(said).text
    assert text.startswith("I understand your concern. Reviews can reflect different individual experiences. I haven’t reviewed those specific comments")
    assert text.endswith("Are you concerned about placements, academics, hostel facilities or campus life?")


def test_the_name_is_used_when_it_is_known():
    assert ask("Google reviews are bad", name="Asha").text.startswith("Asha, I understand your concern.")


@pytest.mark.parametrize("said", ["complaints about hostel food?", "Can I give feedback?", "literature review format", "complaint box location",
                                  "Can I give a review of my campus visit?", "placement rating of companies",
                                  "my friend said hostel is bad", "what do students say about placements", "google says SRU is in Warangal", "are placements fake?"])
def test_other_reviews_keep_their_own_answer(said):
    assert ask(said) is None


@pytest.mark.parametrize(("said", "chip"), [
    ("reviews say hostel food is bad", "Hostel facilities"), ("I read some google reviews saying faculty don't come to class. Is it true?", "Academics"),
    ("reviews say placements are fake", "Placements at SRU"), ("Google reviews lo placements fake antunnaru", "Placements at SRU"),
    ("is it true what they say in reviews about faculty", "Academics")])
def test_a_review_about_one_subject_is_neither_defended_nor_agreed_with(said, chip):
    shown = ask(said)
    assert shown.text.startswith("I understand your concern. Reviews can reflect different individual experiences.")
    assert shown.text.endswith("Shall I also show you what is confirmed about it?") and shown.agreed == chip == shown.chips[0]
    assert not re.search(r"\b(?:strict\w*|monitor\w*|not true|wrong|best|excellent)\b", shown.text, re.I)


@pytest.mark.parametrize("said", ["I saw a reddit post saying SRU is worst", "people say sru is a scam college", "students complain on quora about sru"])
def test_talk_elsewhere_about_the_university_is_a_review(said):
    text = ask(said).text
    assert "I haven’t reviewed those specific comments" in text and text.endswith("academics, hostel facilities or campus life?")


def test_no_reason_is_made_up_for_a_review():
    history = [{"role": "user", "text": "Why are Google reviews bad?"}, {"role": "model", "text": ask("Why are Google reviews bad?").text}]
    first = ask("Then why would they write like that?", history=history)
    assert first.text.startswith("I can’t say why those comments were written or whether they are right")
    history += [{"role": "user", "text": "Then why would they write like that?"}, {"role": "model", "text": first.text}]
    then = ask("How do I know what is real?", history=history)
    assert "visit the campus" in then.text and then.agreed == "Plan a campus visit" and then.text != first.text
    assert ask("How do I know what is real?") is None and ask("Why should I join B.Tech CSE?", history=history) is None


# ---- 3. a missing detail has a name -----------------------------------------------------------------------------------
@pytest.mark.parametrize(("asked", "office"), [
    ("Is there a swimming coach?", "Admissions Office (833 100 3030)"), ("Do hostel rooms have balconies?", "hostel office"),
    ("Which companies hire MBA interns in May?", "placement cell"), ("How long does revaluation take?", "examination office"),
    ("Does the bus have AC?", "transport department (transport@sru.edu.in)")])
def test_a_gap_says_what_is_missing_and_who_knows(asked, office):
    out = counsellor_updates.name_missing(f"The campus has 150 acres.\n\n{counsellor_updates.MISSING}", asked)
    assert out.startswith("The campus has 150 acres.") and f"“{asked.rstrip('?')}”" in out and office in out
    assert counsellor_updates.MISSING not in out


@one_loop
async def test_the_nameless_sentence_never_reaches_a_student(public_chat):  # noqa: F811
    public_chat.answers.append(f"The campus has a gymnasium beside Block 1. {counsellor_updates.MISSING}")
    shown = await Chat().send("Is there a personal trainer for beginners at the gym and is it free on Sundays")
    assert "needs confirmation" not in shown.text and "gymnasium" in shown.text


# ---- 4. money worries -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("said", [
    "We cannot afford the fees", "The fees are too high for my family", "I don't have enough money", "we are poor", "My father can't pay the fees",
    "SRU is very expensive", "fees chala ekkuva, dabbulu levu", "maa parents katta leru", "paise nahi hai", "fees bahut zyada hai",
    "ఫీజు చాలా ఎక్కువ, కట్టలేము", "पैसे नहीं हैं", "फीस बहुत ज्यादा है", "financial problem at home",
    "too costly for me", "budget is a problem", "my dad is a daily wage worker", "we are not rich", "can I get any help with fees", "maa daggara antha dabbu ledu"])
def test_a_money_worry_is_heard_in_every_language(said):
    assert fee_access.worries_about_cost(said)


@pytest.mark.parametrize("said", ["How much is the B.Tech fee?", "CSE fees entha", "फीस कितनी है", "ఫీజు ఎంత", "What is the highest package?", "my budget is 2 lakhs",
                                  "is the college rich in facilities", "help with admission"])
def test_a_price_question_is_not_a_worry(said):
    assert not fee_access.worries_about_cost(said)


@one_loop
async def test_the_ways_to_pay_less_then_the_course(public_chat):  # noqa: F811
    chat = Chat()
    shown = await chat.send("My family cannot afford the fees")
    assert shown.text.startswith("I understand that managing education expenses can be challenging.")
    for line in ("**Scholarships** based on your academic performance.", "**Special concessions** based on your eligibility.",
                 "**Education loans** through banks, subject to approval."):
        assert line in shown.text
    assert shown.text.endswith("Which course are you planning to join? I’ll help you explore the financial assistance you may qualify for.")
    assert "₹" not in shown.text and "contact_details_form" not in shown.types
    assert "scholarship" in (await chat.send("yes")).text.lower()


@one_loop
async def test_a_course_after_a_worry_told_as_a_statement(public_chat):  # noqa: F811
    chat = Chat()
    await chat.send("My father is a farmer and we can't pay this much")
    shown = await chat.send("B.Tech CSE")
    assert shown.text.startswith("What marks or entrance rank do you have?") and "**B.Tech CSE**" in shown.text


@one_loop
async def test_a_worry_beside_ai_and_ml_is_heard_first(public_chat):  # noqa: F811
    chat = Chat()
    shown = await chat.send("I want AI & ML. But honestly my parents are worried about money.")
    assert "Scholarships" in shown.text and "Education loans" in shown.text and shown.text.endswith("Which one are you considering?")
    shown = await chat.send("B.Tech CSE AIML")
    assert shown.text.startswith("What marks or entrance rank do you have?")


@pytest.mark.parametrize("said", ["What is the bank account number for the fee payment?", "fee kattadaniki UPI id cheppandi",
                                  "IFSC code for university fee", "google pay number for fee payment", "फीस के लिए बैंक खाता नंबर?"])
def test_no_account_is_given_and_no_number_is_asked(said):
    text = ask(said).text
    assert standing.FEE_PORTAL in text and "I don’t have a confirmed bank account number or UPI ID" in text and "833 100 3030" in text


@pytest.mark.parametrize("said", ["Which bank gives an education loan?", "What is the B.Tech CSE fee?", "How do I open a bank account on campus?",
                                  "Is there an ATM or bank on campus?"])
def test_other_bank_questions_keep_their_answer(said):
    assert ask(said) is None


@one_loop
async def test_the_account_question_opens_no_phone_form(public_chat):  # noqa: F811
    shown = await Chat().send("What is the bank account number for the fee payment?")
    assert not shown.phone_form and standing.FEE_PORTAL in shown.text


@one_loop
async def test_the_course_and_then_the_marks_are_used(public_chat):  # noqa: F811
    chat = Chat()
    first = await chat.send("My family cannot afford the fees")
    course = await chat.send("ECE")                                 # the three options stand just above
    assert "What marks or entrance rank do you have?" in course.text and "**Scholarships**" in first.text and "Scholarships" not in course.text
    chat = Chat()
    shown = await chat.send("I like CSE but we cannot afford it")
    assert "Which course" not in shown.text and "What marks or entrance rank do you have?" in shown.text and "**B.Tech CSE**" in shown.text
    step = await chat.send("870 marks")
    assert "B.Tech CSE" in step.text and "870" in step.text and "Which course" not in step.text


# ---- 5. the bus -------------------------------------------------------------------------------------------------------
BUS = ("SR University provides bus transportation facilities for students across several locations. Bus schedules and transportation charges can be "
       "confirmed with the transport department at the time of joining.\n\nWhich location would you be travelling from?")


@pytest.mark.parametrize("said", [
    "bus timings", "What time does the bus leave?", "bus fee", "How much is the bus fee per year?", "Is there a bus facility?", "bus undha",
    "bus eppudu vastundi", "बस का समय क्या है", "బస్సు ఛార్జీ ఎంత", "I need transport", "When does the evening bus return?", "transport charges", "bus fare?"])
def test_no_bus_time_or_fee_and_the_place_is_asked(said):
    assert ask(said).text == BUS


@pytest.mark.parametrize("said", ["Is there a bus from Hanamkonda?", "bus routes", "Does the bus run on Saturday?", "B.Tech CSE fee and bus fee",
                                  "Where is the bus stop?", "RTC bus timings"])
def test_routes_and_days_keep_their_answer(said):
    assert ask(said) is None


@pytest.mark.parametrize(("said", "meaning"), [
    ("Hanamkonda", "Is there a bus from Hanamkonda?"), ("I am from Nizamabad", "Is there a bus from Nizamabad?"),
    ("Karimnagar nunchi", "Is there a bus from Karimnagar?"), ("Hanumakonda", "Is there a bus from Hanamkonda?"), ("no thanks", None),
    ("What about placements?", None)])
def test_the_place_is_understood_as_the_answer(said, meaning):
    history = [{"role": "user", "text": "bus timings"}, {"role": "model", "text": BUS}]
    assert open_question.about_the_bus(said, history) == meaning


@one_loop
async def test_the_bus_fee_needs_no_number(public_chat):  # noqa: F811
    chat = Chat()
    shown = await chat.send("What is the bus fee?")
    assert shown.text == BUS and not shown.types
    town = await chat.send("Karimnagar")
    assert "**Karimnagar**" in town.text and "at the time of joining" in town.text and not CLOCK.search(town.text)


@one_loop
@pytest.mark.parametrize("said", [
    "What are the bus timings and the bus fee?", "bus timings and fee", "What is the bus fee? And what time does it leave?",
    "How much is the bus fee and when should I pay it?", "bus fee, bus timings"])
async def test_two_bus_questions_in_one_message_need_no_number(said, public_chat):  # noqa: F811
    shown = await Chat().send(said)
    assert shown.text == BUS and not shown.types


@one_loop
@pytest.mark.parametrize(("said", "asked"), [("What is the hostel fee and the bus fee?", "the hostel fee"),
                                             ("bus timings and CSE fee", "the B.Tech CSE fee details")])
async def test_beside_the_bus_only_the_other_fee_waits_for_the_number(said, asked, public_chat):  # noqa: F811
    shown = await Chat().send(said)
    assert "at the time of joining" in shown.text and f"To see **{asked}**" in shown.text and shown.types == ["contact_details_form"]


def test_the_number_of_buses_is_named_as_missing():
    assert "I don’t have a confirmed number of buses yet" in ask("How many buses does the university have?").text
    assert ask("How many bus stops are there from Hanamkonda?") is None or "number of buses" not in ask("How many bus stops are there from Hanamkonda?").text


def test_a_daily_journey_is_about_the_bus_and_a_distance_is_not():
    assert open_question.about_the_bus("How will I come to college daily from Hanamkonda?", []) == "Is there a bus from Hanamkonda?"
    assert open_question.about_the_bus("How far is SRU from Hanamkonda?", []) is None


def test_the_next_bus_question_gets_only_its_own_point():
    asked = "Is there bus facility?"
    history = [{"role": "user", "text": asked}, {"role": "model", "text": ask(asked).text}]
    assert open_question.about_the_bus("How much is it?", history) == "How much is the bus fee?"
    assert open_question.about_the_bus("What time does the library open?", history) is None
    assert ask("How much is the bus fee?", history=history).text == "The transport department confirms the bus charge at the time of joining."


@pytest.mark.parametrize("said", [
    "Buses leave their starting points at 7:30 AM and reach the campus at 8:50 AM.", "The bus departs campus at 5:00 PM or 5:40 PM.",
    "Yes, there is a bus from Hanamkonda. It leaves at 7.30 am.", "* **Buses**: morning pick-up at 7:30 AM\n* **Return:** 5:40 PM departure from campus"])
def test_a_bus_time_from_the_model_is_taken_out(said):
    out, problems = answer_check.check(said, said="bus timings", sources=[said])
    assert not CLOCK.search(out) and "at the time of joining" in out and problems


def test_other_times_stay_beside_the_bus():
    said = "Classes run from 9:00 AM to 5:00 PM. University buses run Monday to Friday. Breakfast is from 7:30 AM to 8:30 AM."
    assert answer_check.check(said, said="class timings and bus days", sources=[said]) == (said, [])


def test_no_source_holds_a_bus_time_or_an_old_fee_line():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    bus = fact_service.get_fact("fact.campus.transport")
    assert not CLOCK.search(json.dumps([bus.statement, bus.metadata]))
    for file in (root / "data" / "handbook").glob("*.md"):
        for line in file.read_text(encoding="utf-8").splitlines():
            if re.search(r"\bbus(?:es)?\b", line, re.I):
                assert not CLOCK.search(line) and "every 20 minutes" not in line and "at admission" not in line, (file.name, line)
    assert fees.transport_fee_notice().endswith("at the time of joining.")


# ---- the same words in every reviewed language ------------------------------------------------------------------------
def test_every_line_is_there_in_every_language():
    book = wording.book(standing.BOOK)
    for key, lines in book["lines"].items():
        assert set(lines) == set(book["languages"]), key
        fields = {code: set(re.findall(r"{(\w+)}", text)) for code, text in lines.items()}
        assert len({frozenset(f) for f in fields.values()}) == 1, key
        assert not any(CLOCK.search(t) or "₹" in t for t in lines.values()), key


@one_loop
@pytest.mark.parametrize(("said", "part"), [
    ("admissions eppudu start avutayi", "admissions ippudu open lo unnayi"), ("fees chala ekkuva, dabbulu levu", "education loans"),
    ("bus eppudu vastundi", "Meeru ye place nunchi vastaru?"), ("paise nahi hai, fees bahut zyada hai", "Aap kaunsa course join karna chahte hain?")])
async def test_the_answer_comes_in_the_language_of_the_question(public_chat, said, part):  # noqa: F811
    assert part in (await Chat().send(said)).text


# ---- passage headings and ids -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("tag", [
    "[10. Sports & Recreation Facilities | id: P1ab7]", "[10. Sports & Recreation Facilities | source: 01_campus.md | id: P1ab7]", "[Sports, id: P1ab7]",
    "(id: P1ab7)", "[10. Sports & Recreation Facilities]", "【P1ab7】", "[P1ab7]", "[source: P1ab7]"])
def test_no_heading_or_id_is_shown(tag):
    said = f"Cricket, Football, and Basketball {tag}. There is also a gymnasium beside Block 1 {tag}."
    out = citations.strip_markers(said)
    assert "P1ab7" not in out and "Recreation Facilities" not in out and "[" not in out and "【" not in out
    assert out.startswith("Cricket, Football, and Basketball") and "gymnasium beside Block 1" in out


def test_links_and_ordinary_brackets_stay():
    said = "Apply at [the 2027 portal](https://admission.sru.edu.in/) [optional] and see [1. How to apply](https://sru.edu.in/a)."
    assert citations.strip_markers(said) == said


def test_a_heading_is_never_streamed_half_written():
    said = "Outdoor: cricket and football [10. Sports & Recreation Facilities | id: P1ab7]. Indoor: chess."
    shown = ""
    for n in range(1, len(said) + 1):
        shown = said[:citations.safe_stream_cut(said[:n], n)]
        assert "[10" not in citations.strip_markers(shown) and "Recreation" not in citations.strip_markers(shown), shown


def test_the_id_in_a_heading_still_proves_its_sentence():
    claims = citations.claims("The gym is beside Block 1 [10. Sports & Recreation Facilities | id: P1ab7].")
    assert claims == [("The gym is beside Block 1.", ["p1ab7"])]


# ---- 8. what a course is only the place of ----------------------------------------------------------------------------
@pytest.mark.parametrize(("said", "about_a_course"), [
    ("Is there a dress code for MBA?", False), ("Is there any bond in CSE?", False), ("Is there a library for MBA students?", False),
    ("Is there MBA?", True), ("Is there a course in agriculture?", True), ("Is there a weekend MBA?", True), ("Do you have B.Tech CSE?", True),
    ("Is there an AI specialisation in CSE?", True), ("Is there internship in BBA?", False), ("Is there AI in ECE?", True),
    ("Is there finance in MBA?", True), ("Is there cyber security in CSE?", True), ("Is there agriculture in SRU?", True)])
def test_something_asked_about_a_course_is_not_the_course(said, about_a_course):
    assert programme_catalogue.is_availability_question(said) is about_a_course


def test_the_old_answer_about_a_varying_last_date_is_gone():
    held = sqlite3.connect(INDEX).execute("select count(*) from embedding_metadata where string_value like '%last date may vary%'").fetchone()[0]
    assert held == 0


# ---- what the second run of these questions on the real model showed -----------------------------------------------------
BUS_CHAT = [{"role": "user", "text": "Is there a college bus?"}, {"role": "model", "text": BUS}]


@pytest.mark.parametrize("said", ["Is there a swimming pool? And what does it cost?", "how much is the laundry", "what time does the canteen open?",
                                  "how much is a biryani", "స్విమ్మింగ్ పూల్ ఖర్చు ఎంత?", "how much for CSE"])
def test_another_price_after_the_bus_is_not_the_bus_fee(said):
    assert open_question.about_the_bus(said, BUS_CHAT) is None


@pytest.mark.parametrize("said, means", [
    ("And how much is it per month?", "How much is the bus fee?"), ("What time will I reach home in the evening?", "What are the bus timings?"),
    ("morning enni gantalaku vastundi?", "What are the bus timings?"), ("किराया कितना है?", "How much is the bus fee?"),
    ("ఎన్ని గంటలకు వస్తుంది?", "What are the bus timings?")])
def test_a_ride_question_after_the_bus_is_about_the_bus(said, means):
    assert open_question.about_the_bus(said, BUS_CHAT) == means


def test_a_town_without_a_confirmed_bus_is_named_and_not_asked_again():
    asked = "Is there college bus from Khammam?"
    text = focused_answers.read(asked, [], source="typed").text
    assert "I don’t have a confirmed bus from **Khammam** yet" in text and "Hanamkonda" in text and "transport@sru.edu.in" in text
    chat = [{"role": "user", "text": asked}, {"role": "model", "text": text}]
    assert open_question.about_the_bus("What about from Nizamabad?", chat) == "Is there a bus from Nizamabad?"
    assert open_question.about_the_bus("And Karimnagar?", chat) == "Is there a bus from Karimnagar?"
    for other in ("Does it come on time?", "Does it run on Saturday?", "What about placements?", "What about sports?", "and laundry?", "How about ragging?"):
        assert open_question.about_the_bus(other, chat) is None
    later = standing.read("Roughly what time do buses start in the morning, just an estimate?", {}, chat, source="typed").text
    assert "?" not in later and "at the time of joining" in later


def test_the_same_admissions_answer_is_not_given_twice():
    first = ask("Are admissions open?").text
    again = standing.read("Someone told me admissions open only in May, is that true?", {},
                          [{"role": "user", "text": "Are admissions open?"}, {"role": "model", "text": first}], source="typed").text
    assert again != first and "2027–28" in again and "don’t have to wait" in again


def test_a_gap_that_is_taken_out_leaves_no_empty_bullet():
    reply = ("To apply online, keep your personal details, programme choice and marks ready.\n- **Registration:** Register on the admission portal.\n"
             f"- **Scores:** Keep your scorecards ready for merit scholarships.\n- {counsellor_updates.MISSING}")
    assert counsellor_updates.polish(reply, "What do I need to keep ready?", single=True).endswith("merit scholarships.")


@one_loop
async def test_a_bus_answer_is_not_followed_by_sports_or_a_call(public_chat):  # noqa: F811
    chat = Chat()
    shown = await chat.send("How will I come to college daily from Hanamkonda?")
    assert "Hanamkonda" in shown.text and "?" not in shown.text
    shown = await chat.send("What time will I reach home in the evening?")
    assert "at the time of joining" in shown.text and "hostel" not in shown.text


@one_loop
async def test_the_closing_date_brings_no_call_offer_in_any_language(public_chat):  # noqa: F811
    for said in ("What is the last date to apply?", "आखिरी तारीख कब है?"):
        shown = await Chat().send(said)
        assert not [c for c in shown.cards if c.get("type") == counsellor_updates.CARD], said


# ---- found by reading 144 more answers (24 Dec 2026) --------------------------------------------------------------------
_PAGE = ("[Campus | source: 01.md | id: P1ab7]\n* **UG Students**: 4 books for a month, minimum 75% attendance in Agriculture "
         "and Computer Science programmes.\n")


@pytest.mark.parametrize("asked,course,minimum", [
    ("elgibility for agri", "B.Sc. (Hons.) Agriculture", 50),
    ("Tell me the CSE eligibility, placements and how to apply", "B.Tech Computer Science & Engineering (CSE)", 55),
])
def test_a_true_minimum_stays_when_the_wrong_page_is_named(asked, course, minimum):
    said = "For {} students a minimum of {}% in 10+2 or Intermediate is needed. [P1ab7] Meeting this minimum makes you eligible to apply."
    right = answer_citations(said.format(course, minimum), [], _PAGE, said=asked)
    assert "kept" not in right and not right["contradicted"]
    wrong = answer_citations(said.format(course, 45), [], _PAGE, said=asked)
    assert "45" not in wrong["kept"] and "Meeting this" not in wrong["kept"]


def test_what_leans_on_a_removed_sentence_goes_with_it():
    gone = "Write to someone within 7 days."
    text = gone + "\n\n> [!NOTE]\n> So writing to the email address above is required.\n\n- It is open daily.\n- Two."
    assert citations.without(text, {gone}) == "- It is open daily.\n- Two."


def test_a_source_mark_after_the_full_stop_belongs_to_that_sentence():
    assert citations.claims("One is true. [P1ab7] Two is too. [P2cd8]") == [("One is true.", ["p1ab7"]), ("Two is too.", ["p2cd8"])]


def test_a_list_counts_from_one_after_a_fee_line_went():
    text = "Do this:\n1. **Fee:** The tuition fee is ₹1,70,000 a semester.\n2. **Apply:** Fill in the form.\n3. **Wait:** The office checks it."
    assert guardrail_service.strip_unasked_fee_mentions(text) == "Do this:\n1. **Apply:** Fill in the form.\n2. **Wait:** The office checks it."


@one_loop
async def test_delete_my_data_says_where_to_write(public_chat):  # noqa: F811
    for said, part in (("delete my data", "can’t delete them from this chat"), ("naa data delete cheyyandi", "rayandi")):
        shown = await Chat().send(said)
        assert "@sru.edu.in" in shown.text and part in shown.text and "[!NOTE]" not in shown.text, shown.text


def test_the_bus_for_one_semester_only_is_answered_from_its_rule():
    for said in ("What if I use bus only for one semester", "can i stop using the bus mid year"):
        assert standing.read(said, {}, [], source="typed") is None
    assert "at the time of joining" in ask("how much is the bus fee for one semester").text
