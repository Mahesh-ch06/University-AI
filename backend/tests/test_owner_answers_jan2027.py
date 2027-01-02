"""1 Jan 2027: the owner's three answers (what SRU stands for, who built SRU Buddy, the average package), a plain yes or
no for "Is 73% attendance enough?", and letters of a writing system the chat never uses (docs/135)."""
from __future__ import annotations

import json
import re
import time
import uuid

import pytest

from app.sru_agent import agent, conduct, fact_service, followup_topics, knowledge, placements, quick_facts, rankings, typed_figures, why_sru
from app.sru_agent.lingo import localize, normalize, quality
from app.sru_agent.lingo.detect import Detection, detect
from app.sru_agent.lingo.resolve import Resolution

# ---- attendance ------------------------------------------------------------------------------------------------------
YES, NO, RULE = "Yes, ", "No, ", "You need at least **75% attendance** in each course.\n\nIf you fall short for a genuine reason"


@pytest.mark.parametrize("question, start", [
    ("Is 73% attendance enough?", NO), ("Is 75% attendance enough?", YES), ("Is 80 percent attendance ok?", YES),
    ("Is 74.9% attendance enough?", NO), ("Is 50% attendance allowed?", NO), ("attendance 73 is enough?", NO),
    ("My attendance is 68%, can I write the exam?", NO), ("My attendance is 82%, can I write the exam?", YES),
    ("73% attendance saripotunda?", NO), ("attendance 78% unte exam rayocha?", YES), ("73% attendance kafi hai?", NO),
    ("Is 73% attendance enough if 75% is the minimum?", NO), ("Is 75% attendance compulsory or is 70% ok?", NO),
    # asked the other way round, or not as yes or no: a statement, never a misleading "Yes" or "No"
    ("I have 73% attendance. Will I be detained?", "**73%** is not enough"),
    ("Will I be detained with 80% attendance?", "**80%** is enough"),
    ("What happens if my attendance is 70%?", "**70%** is not enough"), ("Is 70% attendance fine?", NO),
    ("What is the fine for 70% attendance?", "**70%** is not enough"), ("How much fine if attendance is 70%?", "**70%** is not enough"),
    ("Is there any fine for 80% attendance?", RULE), ("70% attendance fine entha?", "**70%** is not enough"),
])
def test_an_attendance_figure_gets_a_plain_answer(question, start):
    assert quick_facts.answer(question).text.startswith(start)


@pytest.mark.parametrize("question", [
    "What is the minimum attendance?", "Is 75% attendance compulsory?", "Why is 75% attendance needed?",
    "attendance entha undali?", "Is less than 75% attendance allowed?", "Can I miss 20% attendance?",
    "Is 25% attendance shortage ok?", "75% se kam attendance chalega?", "75% kante takkuva attendance unte parledu?",
    "Is 73% in maths and 80% in physics enough attendance?", "I got 73% in inter, what is the attendance rule?", "I missed 10 days, is my attendance ok?", "Is 65 days attendance ok?",
    "Is 120% attendance ok?", "Is there a prize for 100% attendance?",
])
def test_another_figure_or_the_rule_itself_gets_no_yes_or_no(question):
    assert quick_facts.answer(question).text.startswith(RULE)


@pytest.mark.parametrize("question", ["Is 80% CRT attendance enough?", "Is 73% attendance enough for placements?"])
def test_the_training_before_placements_is_not_judged_by_the_course_rule(question):
    assert quick_facts.answer(question) is None


@pytest.mark.parametrize("wording", ["Is {}% attendance enough?", "attendance {}% ok?",
                                     "My attendance is {} percent, can I write the exam?", "{}% attendance saripotunda?"])
def test_every_half_per_cent_agrees_with_the_policy(wording):
    for half in range(201):
        value = half / 2
        text = quick_facts.answer(wording.format(f"{value:g}")).text
        assert text.startswith(YES if value >= 75 else NO), (value, text)
        assert ("may still allow it" in text) == (65 <= value < 75), (value, text)
        assert ("can only consider **65%** or more" in text) == (value < 65), (value, text)


def test_without_the_policy_lines_the_general_rule_answers(monkeypatch):
    real = quick_facts._section
    monkeypatch.setattr(quick_facts, "_section", lambda f, h: [] if f.startswith("07_attendance") else real(f, h))
    assert quick_facts.answer("Is 73% attendance enough?").text.startswith(RULE)


# ---- what SRU stands for ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "What is the full form of SRU?", "full form of sru", "SRU full form", "sru fullform enti", "SRU ka full form kya hai?",
    "What does SRU stand for?", "SRU stands for?", "What is the full form of SR University?", "full name of SRU",
    "What does SR stand for in SR University?", "What is the meaning of SR in SR University?", "What does SRU mean?",
    "what is the SR in SR University?", "expand SRU", "S.R.U full form", "SRU matlab?",
    "SRU అంటే పూర్తి పేరు ఏమిటి?", "SRU ఫుల్ ఫామ్ ఏంటి", "एसआरयू का पूरा नाम क्या है?", "తెలుగులో చెప్పండి, SRU పూర్తి పేరు ఏమిటి?", "SRU का फुल फॉर्म क्या है?",
    "sru full form please", "full form of SRU in English", "Can you tell me the full form of SRU", "SRU full form cheppandi",
])
def test_the_full_form(question):
    got = quick_facts.answer(question)
    assert got and got.text.startswith("**SRU** stands for **Sri Rajeshwara University**!"), question
    assert "**SR University**" in got.text and "**1976**" in got.text


@pytest.mark.parametrize("question", [
    "What is the full form of SRiX?", "What is the full form of CSE?", "What does NIRF stand for?", "full form of SRAAP",
    "What is the SRU fee structure?", "What is SRU?", "Tell me about SRU", "full form of SRM", "Is SRU good?",
    "full form of CRT in SRU", "What does SRU offer?", "What is the full name of SRU's Vice-Chancellor?", "full name of SRU chancellor",
    "What is the full name of SR University founder?", "meaning of SRU logo", "SRU chairman పూర్తి పేరు ఏమిటి?", "एसआरयू के चांसलर का पूरा नाम क्या है?", "मेरा पूरा नाम रवि है",
    "SRU full form of CRT", "What does SRU mean by lateral entry?",
])
def test_other_questions_do_not_get_the_full_form(question):
    got = quick_facts.answer(question)
    assert got is None or "Sri Rajeshwara University" not in got.text


def test_the_full_name_is_not_another_university():
    assert rankings._others("Sri Rajeshwara University is ranked 91st in Engineering", set()) == []
    assert rankings._others("KL University is ranked 22nd", set()) == ["KL University"]


# ---- who built SRU Buddy ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("question", [
    "Who built you?", "who created you", "Who developed you?", "who made u", "Who built SRU Buddy?", "who build sru buddy",
    "Who builded the SRU buddy?", "Who built this website?", "who made this chatbot?", "Who designed this AI?",
    "Who is behind SRU Buddy?", "Who is your developer?", "who are the developers of this website", "who's your creator?",
    "Hey, who made you?", "Can you tell me who built you?", "Do you know who created this app?", "Were you built by students?",
    "Are you made by student ambassadors?", "SRU Buddy is made by whom?", "Which team built you?",
    "ok buddy ni evaru chesaru?", "ninnu evaru chesaru?", "ninnu evaru create chesaru", "ee website evaru chesaru?", "SRU Buddy ni evaru tayaru chesaru?",
    "tumhe kisne banaya?", "aapko kisne banaya hai", "ye website kisne banayi?", "sru buddy ko kisne banaya",
    "నిన్ను ఎవరు తయారు చేశారు?", "ఈ వెబ్‌సైట్‌ను ఎవరు రూపొందించారు?", "तुम्हें किसने बनाया?", "आपको किसने बनाया है?",
])
def test_who_built_sru_buddy(question):
    verdict = conduct.classify(question)
    assert verdict and verdict.kind == "builders", question
    assert "**SR University’s Student Ambassadors**" in conduct.reply(verdict)


@pytest.mark.parametrize("question", [
    "Who built SR University?", "Who built the campus?", "Who founded SRU?", "Who created SRU?", "Who made the SRU website?",
    "Who developed the syllabus?", "who is your Vice-Chancellor?", "Who made you angry?", "Who are the student ambassadors?",
    "Who built you and what is the CSE fee?", "Can you build a website?", "How are you trained?", "Who designed the library?",
    "SR University ni evaru start chesaru?", "SRU kisne banaya?", "Who is the founder of SRU?", "What can you do?",
    "Who made this rule?", "Who can build an app at SRiX?",
])
def test_other_builders_and_makers_are_left_alone(question):
    verdict = conduct.classify(question)
    assert verdict is None or verdict.kind != "builders", question


@pytest.mark.parametrize("text", [
    "hi " * 33, "hi " * 33 + "x", "hey," * 24 + "z", "ok so and but " * 7, "buddy " * 16 + "q", "who built " * 10,
    "the sru buddy " * 7, "tell me " * 12, "do you know " * 8, "hi, , , , , " * 8, "who  " * 20,
])
def test_an_awkward_message_is_read_at_once(text):
    started = time.perf_counter()
    conduct.classify(text)
    assert time.perf_counter() - started < 0.2


def test_the_builder_reply_is_written_by_hand_in_telugu_and_hindi():
    for key in (("te", "Latn"), ("te", "Telu"), ("hi", "Latn"), ("hi", "Deva")):
        text = conduct.localised(conduct.BUILDERS_LINE, *key)
        assert "Student Ambassadors" in text and "SRU Buddy" in text, key
        assert quality.foreign_scripts(text, key[1]) == set(), key
        assert text.count("\n\n") == conduct.BUILDERS_LINE.count("\n\n"), key


def test_both_answers_are_stored_facts_the_model_can_find():
    full = fact_service.retrieve("What is the full form of SRU?")
    assert "fact.about.full_form" in [f.fact_id for f in full]
    built = fact_service.retrieve("Who are the student ambassadors?")
    assert "fact.about.sru_buddy_builders" in [f.fact_id for f in built]
    told = " ".join(hit["text"] for hit in knowledge.search("Who built SRU Buddy? student ambassadors", k=4))
    assert "built with SR University's **Student Ambassadors**" in told
    for question in ("Why should I choose SRU?", "Tell me about SRU", "What is the B.Tech CSE fee?", "Who is the founder?"):
        ids = [f.fact_id for f in fact_service.retrieve(question)]
        assert "fact.about.sru_buddy_builders" not in ids and "fact.about.full_form" not in ids, question


# ---- the average package ---------------------------------------------------------------------------------------------
def test_the_average_package_is_eight_to_ten():
    assert fact_service.engineering_average() == "₹8–10 LPA"
    fact = fact_service.get_fact(fact_service.PLACEMENT_PACKAGES)
    assert "₹8–10 LPA" in fact.statement and "₹8–10 LPA" in fact.metadata["short"]
    assert "8.5" not in fact.statement + fact.metadata["short"]


def test_the_earlier_average_is_in_no_source():
    knowledge.reload()
    for chunk in knowledge._chunks:
        assert not re.search(r"8\s?(?:–|-|to)\s?₹?8\.5", chunk["text"]), chunk["source"]
    assert knowledge.still_valid("The average package is ₹8–8.5 LPA.") == ""
    assert knowledge.still_valid("The average package is ₹8–10 LPA.")


def test_the_figure_check_lets_the_new_average_through_and_not_the_earlier_one():
    sources = [fact_service.get_fact(fact_service.PLACEMENT_PACKAGES).statement]
    assert not typed_figures.check(["The average package at SRU is ₹8–10 LPA."], sources)
    assert typed_figures.check(["The average package at SRU is ₹8–8.5 LPA."], sources)


# ---- letters of another writing system -------------------------------------------------------------------------------
@pytest.mark.parametrize("text, script, found", [
    ("CSE lo シート availability gurinchi", "Latn", {"Japanese"}), ("CSE lo 座位 availability", "Latn", {"Chinese or Japanese"}),
    ("CSE lo 좌석 unnayi", "Latn", {"Korean"}), ("CSE lo место undi", "Latn", {"Cyrillic"}), ("CSE lo ที่นั่ง", "Latn", {"Thai"}),
    ("CSE లో シート ఉన్నాయి", "Telu", {"Japanese"}), ("CSE में 座位 हैं", "Deva", {"Chinese or Japanese"}),
])
def test_letters_of_another_writing_system_are_seen(text, script, found):
    assert quality.foreign_scripts(text, script) == found
    assert localize._stray_words(text, "", script)


@pytest.mark.parametrize("text, script", [
    ("CSE lo seats gurinchi cheppandi 🚀 ₹51 LPA – “ok” … 5 μm, π = 3.14, café, naïve", "Latn"),
    ("CSE లో సీట్ల గురించి చెప్పండి 😊 B.Tech", "Telu"), ("CSE में सीटें हैं, ₹8–10 LPA", "Deva"), ("SRU لائبریری", "Arab"),
])
def test_ordinary_text_is_not_flagged(text, script):
    assert quality.foreign_scripts(text, script) == set()


async def test_a_stray_word_is_repaired_before_the_student_keeps_it():
    """The live answer of 1 Jan 2027: "シート availability gurinchi ..."."""
    res = Resolution(language="te", script="Latn", source="preferred", detection=Detection(None, None, 0.0))
    wrong, right = "CSE lo シート availability gurinchi confirmed update ledu.", "CSE lo seat availability gurinchi confirmed update ledu."
    prompts: list[str] = []

    async def kept(answer: str, reply: str) -> str:
        async def model(prompt: str) -> str:
            prompts.append(prompt)
            return json.dumps([reply], ensure_ascii=False)
        localize.clear_cache()
        return (await agent._script_repaired({"answer": answer}, res, model, str(uuid.uuid4()), None))["answer"]

    assert await kept(wrong, right) == right and "シート" in prompts[0]
    assert await kept(wrong, wrong) == wrong            # no safe correction: the answer stays as it was
    prompts.clear()
    assert await kept(right, "x") == right and not prompts              # a clean answer needs no model call


# ---- what the run with the real model of 1 Jan 2027 still got wrong ----

@pytest.mark.parametrize("question, fact", [
    ("औसत पैकेज कितना है?", "fact.placements.packages_and_averages"), ("సగటు ప్యాకేజీ ఎంత?", "fact.placements.packages_and_averages"),
    ("యావరేజ్ ప్యాకేజ్ ఎంత?", "fact.placements.packages_and_averages"), ("SRU ఫుల్ ఫామ్ ఏంటి", "fact.about.full_form"),
    ("Who are the student ambassadors?", "fact.about.sru_buddy_builders"),
])
def test_the_fact_is_found_in_every_script(question, fact):
    assert fact_service.retrieve(normalize.understood(question), k=3)[0].fact_id == fact


@pytest.mark.parametrize("question, language", [
    ("73% attendance saripotunda?", "te"), ("73% attendance saripothundi kada", "te"), ("73% attendance kafi hai?", "hi"),
    ("Is 73% attendance enough?", "en"),
])
def test_an_attendance_question_is_answered_in_its_language(question, language):
    assert detect(question).language == language


async def test_nobody_is_offered_a_call_about_the_builders():
    from app.sru_agent import counsellor_updates as updates
    answer = ("SRU Buddy was built with SR University's Student Ambassadors, but SR University hasn't confirmed their names yet. "
              "If you have any questions about B.Tech CSE, I am happy to help!")
    for question in ("Which students exactly? Tell me their names", "Who are the student ambassadors?"):
        assert await updates.offer_for({"answer": answer}, question, str(uuid.uuid4()), "chat") is None
    assert followup_topics.classify("How can I become a student ambassador?") == followup_topics.OTHER      # that call is useful


@pytest.mark.parametrize("question, answered", [
    ("Is the average 8.5 LPA?", True), ("Is the average package 8 LPA?", True), ("Is it true that the average package is 10 LPA?", True),
    ("Is the average 8 to 10 LPA?", True), ("average package is 6 lpa or 10 lpa?", True), ("Is the average still ₹8–8.5 LPA?", True),
    ("Is the average fee 2 lakhs?", False), ("Is the highest package 51 LPA?", False), ("Is the average package for ECE 8 LPA?", False),
    ("average marks 85", False), ("Is the average package 10 LPA at VIT?", False), ("Who got 8.5 LPA?", False),
])
def test_a_figure_in_the_question_still_gets_the_average(question, answered):
    got = placements.single_stat(question, None, structured=True) or ""
    assert ("average package across engineering disciplines is **₹8–10 LPA**" in got) is answered


@pytest.mark.parametrize("typed, read", [
    ("Why choose Sri Rajeshwara University?", "Why choose SR University?"),
    ("where is sree rajeswara university", "where is SR University"),
    ("Is Sri Rajeshwara University the same as SRU?", None), ("Is Sri Rajeshwara University the full form of SRU?", None),
    ("What is the Sri Rajeshwara Educational Society?", None), ("Is that college called Sri Rajeshwara University?", None),
])
def test_the_full_name_is_read_as_the_university(typed, read):
    assert agent._fix_typos(typed) == (read or typed)


def test_the_approved_why_sru_answers_open_for_the_full_name():
    assert why_sru.asks("Why choose Sri Rajeshwara University?") and why_sru.asks("Why should I join Sri Rajeshwara University?")
    assert not why_sru.asks("Why is it called Sri Rajeshwara University?")
    assert not why_sru.asks("Why choose Sri Rajeshwara University for MBA?")
