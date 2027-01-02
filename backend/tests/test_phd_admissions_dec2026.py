"""The Ph.D. information SR University sent on 29 Dec 2026 (docs/125): what is answered, from which facts, with which
office and form, and what waits for a mobile number. The chats are made up and the model is offline or scripted."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.sru_agent import agent, fact_service, fee_access, fees, interaction, phd
from tests.journeys import Chat, phone, public_chat  # noqa: F401

pytestmark = pytest.mark.asyncio(loop_scope="session")

BACKEND = Path(__file__).resolve().parents[1]
CHANCELLOR_FORM = "https://sraap.in/cphd/student_login.php"
REGULAR_FORM = "https://sraap.in/phd/student_login.php"
PHD_OFFICE, PDF_OFFICE = "9618027788", "8008826673"
HELPLINE = re.compile(r"833[\s-]?100[\s-]?(?:3030|4040)|admissions? (?:office|helpline)", re.I)
FEE_AMOUNTS = ("60,000", "35,000", "₹5,000", "₹1,000 ", "₹1,000\n")


def answer(question: str) -> phd.Ask:
    found = phd.read(question)
    assert found, question
    assert not HELPLINE.search(found.reply.text), question
    assert found.reply.sources and all(fact_service.get_fact(s["document_id"]) for s in found.reply.sources)
    return found


# ------------------------------------------------------------------------------------------------- what is read
@pytest.mark.parametrize("question, kinds", [
    ("PhD eligibility", ["eligibility"]), ("Who can apply for PhD?", ["eligibility"]), ("phd ke liye kaun apply kar sakta hai", ["eligibility"]),
    ("పీహెచ్‌డీ కి ఎవరు అప్లై చేయొచ్చు?", ["eligibility"]), ("Ph.D fee structure", ["fees"]), ("पीएचडी की फीस कितनी है?", ["fees"]),
    ("How much stipend do PhD scholars get?", ["fellowship"]), ("How much is the PhD fellowship?", ["fellowship"]), ("पीएचडी में स्टाइपेंड कितना मिलता है?", ["fellowship"]),
    ("How to apply for PhD?", ["apply"]), ("PhD application link", ["apply"]), ("PhD entrance exam pattern", ["test"]), ("PhD syllabus for mathematics", ["syllabus"]),
    ("What is the duration of PhD?", ["duration"]), ("PhD last date to apply", ["dates"]), ("How many PhD seats are there?", ["seats"]),
    ("I have GATE, do I need to write the PhD entrance exam?", ["exempt"]), ("Who should I contact for PhD?", ["contact"]), ("phd kosam evarini contact cheyali", ["contact"]),
    ("Which subjects can I do a PhD in?", ["subjects"]), ("Tell me about PhD", ["overview"]), ("Why should I do my PhD at SRU?", ["research"]),
    ("What are the phases of the PhD?", ["phases"]), ("Can I do a part time PhD while working?", ["part_time"]), ("Is work experience needed for PhD?", ["experience"]),
    ("What documents are required for PhD admission?", ["documents"]),
])
def test_the_question_is_read(question, kinds):
    assert list(answer(question).kinds) == kinds


@pytest.mark.parametrize("question", [
    "B.Tech CSE fees", "Can I do a PhD after B.Tech, and what is the B.Tech CSE fee?", "Is there a hostel fee for PhD scholars?", "Which plagiarism software is used for PhD theses?",
    "How many coursework credits are needed for a PhD?", "How many faculty have a PhD?", "Is SRU's PhD approved by UGC?", "Can I get the brochure pdf?", "What is the syllabus pdf for CSE?", ""])
def test_another_subject_is_left_to_the_rest_of_the_chat(question):
    assert phd.read(question) is None


# ------------------------------------------------------------------------------------------------- the facts
def test_the_two_fellowships_and_their_own_forms():
    both = answer("PhD fellowship").reply.text
    assert "₹40,000 a month" in both and "₹1,00,000 a month" in both and CHANCELLOR_FORM in both and REGULAR_FORM in both
    one = answer("chancellor fellowship").reply.text
    assert all(w in one for w in ("full-time", "CSE & AI", "strong coding skills", "AI/ML applications", CHANCELLOR_FORM)) and REGULAR_FORM not in one
    # the link follows the fellowship it belongs to
    assert one.index("own form") < one.index(CHANCELLOR_FORM) < one.index("Regular Fellowship")


@pytest.mark.parametrize("question", ["Can I get 1 lakh stipend for PhD in mechanical?", "Chancellor fellowship for PhD in agriculture"])
def test_the_chancellors_fellowship_is_not_promised_to_other_subjects(question):
    text = answer(question).reply.text
    assert "only for a full-time Ph.D. in **CSE & AI**" in text and "₹40,000 a month" in text and CHANCELLOR_FORM not in text


def test_part_time_scholars_are_not_promised_a_fellowship():
    assert "no fellowship listed for the part-time Ph.D." in answer("Is there a stipend for part time PhD?").reply.text
    text = answer("part time phd").reply.text
    assert "NOC" in text and "only for full-time scholars" in text and REGULAR_FORM in text and CHANCELLOR_FORM not in text


def test_the_old_fellowship_amounts_and_link_are_gone_everywhere():
    pages = [*(BACKEND / "data" / "handbook").glob("*.md"), *(BACKEND / "app/sru_agent/knowledge_base").glob("*.md")]
    regulations = (BACKEND / "data/handbook/03_phd_and_research_regulations.md").read_text(encoding="utf-8")
    assert "50,000" not in regulations and "25,000" not in regulations and "admission.sru.edu.in" not in regulations
    assert CHANCELLOR_FORM in regulations and REGULAR_FORM in regulations and PHD_OFFICE in regulations and PDF_OFFICE in regulations
    assert not [p.name for p in pages if re.search(r"Ph\.D\. fee[^.\n]{0,80}Admissions Office", p.read_text(encoding="utf-8"))]
    for prompt in ("rag.md", "system.md"):
        said = (BACKEND / "prompts" / prompt).read_text(encoding="utf-8")
        assert PHD_OFFICE in said and PDF_OFFICE in said


@pytest.mark.parametrize("question, said", [
    ("I have 60% in M.Tech, can I do a PhD?", "above the **55%**"), ("I have 55% in MSc, am I eligible for PhD?", "exactly the **55%**"),
    ("I got 52% in my MBA, can I join PhD?", "category relaxation"), ("I have 45% in M.Sc, can I apply for PhD?", "is below it"),
    ("Can I do a PhD directly after B.Tech with 80%?", "meets that mark"), ("Can I do a PhD directly after B.Tech with 70%?", "below that mark"),
])
def test_marks_are_compared_with_the_rule(question, said):
    assert said in answer(question).reply.text


def test_the_entrance_test_and_the_syllabus_links():
    text = answer("PhD entrance exam").reply.text
    assert "100 multiple-choice questions" in text and "2 hours" in text and "no negative marking" in text and "CSIR, NET, GATE" in text
    listed = answer("PhD syllabus").reply.text
    assert listed.count("https://sru.edu.in/wp-content/uploads/2026/11/") == 4
    assert "Mathematics-CSAI.pdf" in answer("syllabus for PhD in maths").reply.text


@pytest.mark.parametrize("question", ["What is the last date for PhD?", "How many PhD seats are there?", "Documents for PhD admission"])
def test_what_is_not_known_is_said_and_the_phd_office_is_named(question):
    text = answer(question).reply.text
    assert PHD_OFFICE in text and "I don't have" in text and not re.search(r"\b20\d\d\b", text)


def test_post_doctoral_fellowships_have_their_own_office_and_a_pdf_file_is_a_file():
    for question in ("post doctoral fellowship", "PDF office number", "How to apply for postdoc?", "pdf fellowship details"):
        found = answer(question)
        assert found.area == phd.POSTDOC and PDF_OFFICE in found.reply.text and PHD_OFFICE not in found.reply.text
    assert phd.about("Send me the syllabus pdf") is None and phd.about("PhD syllabus pdf") == phd.AREA


# ------------------------------------------------------------------------------------------------- the fee waits, the pay does not
def test_a_fellowship_is_public_and_a_fee_is_not():
    public, cut = fee_access.withhold(answer("PhD fellowship").reply.text)
    assert "₹40,000" in public and "₹1,00,000" in public and not cut
    held, cut = fee_access.withhold(answer("PhD fees").reply.text)
    assert cut and not any(a in held for a in FEE_AMOUNTS)
    # in another language the amounts are recognised by their value
    said = "Full-time scholars ki nelaki ₹40,000 vastundi. Semester ki ₹60,000 kattali."
    public, cut = fee_access.withhold(said, phd.pay())
    assert "₹40,000" in public and "60,000" not in public and cut


async def test_the_fee_opens_the_mobile_form_and_is_shown_after_the_number(public_chat):
    chat = Chat()
    shown = await chat.say("What is the PhD fee?")
    assert "Ph.D. fee" in shown.text and not any(a in shown.text for a in FEE_AMOUNTS)
    assert "contact_details_form" in shown.types
    name = await chat.say(phone())
    assert "Ph.D. fee" in name.text and not any(a in name.text for a in FEE_AMOUNTS)      # the name is still missing
    shown = await chat.say("Asha Verma")
    assert all(a in shown.text for a in ("₹60,000", "₹35,000", "₹1,000", "₹5,000")) and "B.Tech" not in shown.text


async def test_the_fellowship_is_answered_without_a_number(public_chat):
    shown = await Chat().say("phd stipend entha")
    assert "₹40,000" in shown.text and "contact_details_form" not in shown.types


async def test_a_question_about_both_answers_the_pay_and_holds_the_fee(public_chat):
    chat = Chat()
    shown = await chat.say("What is the PhD fee and the stipend?")
    assert "₹40,000" in shown.text and "contact_details_form" in shown.types and not any(a in shown.text for a in FEE_AMOUNTS)
    await chat.say(phone())
    assert "₹60,000" in (await chat.say("Asha Verma")).text


async def test_after_skipping_the_form_the_chat_is_still_about_the_phd(public_chat):
    chat = Chat(gives_name=True)
    await chat.say("PhD fees")
    shown = await chat.tap("Skip", contact_action="phone_skipped")
    assert not any(a in shown.text for a in FEE_AMOUNTS)
    assert "55%" in (await chat.say("eligibility")).text
    assert PHD_OFFICE in (await chat.say("contact number")).text


# ------------------------------------------------------------------------------------------------- the conversation
async def test_short_follow_ups_stay_with_the_phd(public_chat):
    chat = Chat(gives_name=True)
    for said, wanted in [("Tell me about PhD", "Ph.D."), ("how to apply", REGULAR_FORM), ("eligibility", "55%"), ("syllabus for mathematics", "Mathematics-CSAI.pdf"),
                         ("contact number", PHD_OFFICE), ("stipend", "₹40,000")]:
        assert wanted in (await chat.say(said)).text, said


async def test_a_short_question_is_not_taken_as_the_name_and_is_answered_after_it(public_chat):
    chat = Chat()
    for said in ("Tell me about PhD", "how to apply", "entrance test"):
        shown = await chat.say(said)
    # The name is asked here (docs/113). The page keeps the question and sends it again after the name.
    assert "Nice to meet you" not in shown.text and [c.get("held") for c in shown.cards] == [True]
    assert "Ravi" in (await chat.say("Ravi Kumar")).text
    shown = await chat.say("entrance test")
    assert "100 multiple-choice" in shown.text


@pytest.mark.parametrize("before, then, wanted", [
    ("What is the contact number?", "for phd admissions", "PhD office number"), ("Is there an entrance test?", "for PhD", "PhD entrance test"),
    ("What is the fee?", "PhD", "PhD fees"), ("B.Tech CSE fees", "what about phd?", "PhD fees"), ("How to apply?", "phd", "How to apply for PhD"),
    ("Tell me about placements", "phd", None), ("B.Tech CSE fees", "PhD", None), ("Hostel fee", "and for phd?", None),
])
def test_for_phd_repeats_the_question_before(before, then, wanted):
    assert phd.follow_up(then, {}, [{"role": "user", "text": before}]) == wanted


@pytest.mark.parametrize("before, then, wanted", [
    ("Can I do a part time PhD?", "Will I get any stipend then?", "no fellowship listed for the part-time Ph.D."),
    ("PhD stipend", "Is it the same for part time?", "no fellowship listed for the part-time Ph.D."),
    ("पीएचडी में स्टाइपेंड कितना मिलता है?", "पार्ट टाइम पीएचडी में भी मिलेगा?", "no fellowship listed for the part-time Ph.D."),
    ("Tell me about PhD", "Is the 3 years experience compulsory for me? I am a fresher", "3 years"),
    ("Job chestu PhD cheyocha?", "Evarini contact cheyali?", PHD_OFFICE),
    ("How to apply for PhD?", "what about part time", REGULAR_FORM),
])
def test_a_follow_up_keeps_how_the_student_wants_to_study(before, then, wanted):
    full = phd.follow_up(then, {"study_focus": "phd"}, [{"role": "user", "text": before}])
    assert full and wanted in answer(full).reply.text


def test_a_question_about_the_own_share_is_about_the_fee():
    assert answer("After the PhD fellowship, how much do I spend from my pocket?").priced
    assert not answer("How much is the PhD fellowship?").priced


def test_an_earlier_degree_is_not_the_course_asked_for():
    for question in ("Mera MBA hai, kya main management mein PhD kar sakta hoon?", "Nenu M.Tech chesanu, PhD cheyali anukuntunna"):
        assert phd.about(question) == phd.AREA


# ---- what real Gemini's answers showed (29 Dec 2026) -------------------------------------------------------------
@pytest.mark.parametrize("question", ["Is the 40000 stipend taxable and is it paid every month on time?", "Will I get the stipend of ₹1,00,000 in the first month?"])
def test_the_stipend_with_its_amount_is_the_phd_fellowship(question):
    assert phd.about(question) == phd.AREA and not answer(question).priced


@pytest.mark.parametrize("question", ["What stipend do interns get?", "Is there a stipend during the internship?", "Can I get a 40000 salary job after B.Tech?", "M.Tech stipend 40000"])
def test_another_stipend_is_not_the_phd(question):
    assert phd.about(question) is None


def test_a_reply_that_names_the_phd_office_never_adds_the_admissions_helpline():
    said = f"The fellowship is paid every month. The Admissions Office (833 100 3030) can confirm the tax. For more, call the PhD office at {PHD_OFFICE}."
    checked = phd.own_office(said, "Is my stipend taxable?")
    assert "833" not in checked and "Admissions" not in checked and checked.count(PHD_OFFICE) == 2


@pytest.mark.parametrize("question, said", [
    ("What are the contact numbers?", f"Admissions helpline: 833 100 3030. PhD office: {PHD_OFFICE}."),
    ("Which scholarships are there?", f"For B.Tech, call the Admissions Office (833 100 3030). For the Ph.D., call the PhD office ({PHD_OFFICE})."),
])
def test_a_reply_about_both_keeps_both_offices(question, said):
    assert phd.own_office(said, question) == said


def test_date_and_syllabus_are_both_answered():
    ask = answer("When is the PhD entrance exam and what should I study for it?")
    assert ask.kinds == ("dates", "syllabus") and "sru.edu.in/wp-content" in ask.reply.text and ask.reply.text.count(PHD_OFFICE) == 1


@pytest.mark.parametrize("words", ["The Ph.D. takes 3 to 6 years.", "Duration: 3–6 years", "Fellowship ₹40,000 a month varaku istaru.", "You get up to ₹1,00,000 a month."])
def test_the_model_may_not_stretch_the_duration_or_the_amount(words):
    ask = phd.read("Can I do my PhD in Warangal while I teach in a college?")
    assert phd.faults(words, ask, phd.brief(ask)[1])


def test_three_to_four_years_and_the_plain_amount_are_fine():
    ask = phd.read("Can I do my PhD in Warangal while I teach in a college?")
    assert not phd.faults("It takes 3–4 years. The fellowship is ₹40,000 a month, up to the thesis.", ask, phd.brief(ask)[1])


@pytest.mark.parametrize("then, wanted", [("What if I don't get that one?", True), ("Can I change it later?", True), ("Why?", False), ("Thanks", False),
                                          ("Can you explain that in Telugu?", False), ("What is that hostel like?", False)])
def test_a_question_that_points_back_stays_with_the_phd(then, wanted):
    full = phd.follow_up(then, {"study_focus": "phd"}, [{"role": "user", "text": "Which PhD fellowship should I choose?"}])
    assert bool(full) == wanted and (not full or phd.about(full) == phd.AREA and then in full)


def test_a_whole_question_about_working_is_not_the_question_before():
    history = [{"role": "user", "text": "Nenu M.Tech chesanu, PhD stipend entha?"}]
    for question in ("Job chestu PhD cheyocha?", "Can I do a part time PhD?"):
        assert phd.follow_up(question, {"study_focus": "phd"}, history) is None and answer(question).kinds == ("part_time",)
    assert phd.follow_up("What about a part time PhD?", {"study_focus": "phd"}, history) == "PhD fellowships part-time"


def test_the_model_may_repeat_the_students_own_marks_only():
    question = "I scored 68 in the entrance test of another university, which PhD fellowship should I go for?"
    ask = phd.read(question)
    facts, words = phd.brief(ask)[1], "With 68 in that test you can apply for the Chancellor's Fellowship of ₹1,00,000 a month."
    assert not phd.faults(words, ask, facts, question)
    assert phd.faults(words, ask, facts) and phd.faults(words.replace("68", "72"), ask, facts, question)


@pytest.mark.parametrize("question, first", [
    ("I have 52% in M.Tech, which fellowship can I get?", "55%"), ("I finished M.Tech CSE with 68%, which fellowship should I go for?", "68%")])
def test_marks_beside_a_fellowship_question_are_checked_first(question, first):
    ask = answer(question)
    assert ask.kinds == ("eligibility", "fellowship") and first in ask.reply.text.split("\n")[0] and "₹40,000" in ask.reply.text


def test_what_if_goes_back_to_the_fellowship_not_to_the_earlier_degree():
    before = [{"role": "user", "text": "I finished M.Tech CSE with 68% and I love building AI apps in Python, which PhD fellowship should I go for?"}]
    full = phd.follow_up("What if I don't get that one?", {"study_focus": "phd"}, before)
    assert full == "PhD fellowships: What if I don't get that one?" and answer(full).kinds == ("fellowship",)


def test_the_teaching_hours_of_the_regulations_reach_the_model():
    """The model said the regulations name no teaching hours; they do (handbook 03)."""
    question = "How many hours a week must a PhD fellowship scholar teach?"
    brief, facts = phd.brief(phd.read(question), question)
    handbook = (BACKEND / "data/handbook/03_phd_and_research_regulations.md").read_text(encoding="utf-8")
    assert "**8 hours per week**" in handbook and "8 hours a week of teaching" in facts and "runs for 3 years" in facts
    assert "taxable" in brief and "taxable" not in facts and "doesn't exist" in brief
    assert "8 hours" in phd.note("How many hours does a PhD scholar teach?") and "8 hours" not in phd.note("Is the hostel free during a PhD?")
    other = "Which PhD fellowship should I choose?"
    brief, facts = phd.brief(phd.read(other), other)
    assert "8 hours" not in facts and "conditions of the fellowship" in brief       # given only when asked


def test_a_sentence_is_never_cut_after_phd():
    """"If you are a full-time Ph.D. scholar, you can apply for Rs 40,000" left "If you are a full-time Ph.D." behind."""
    said = "Yes, there is a hostel. If you are a full-time Ph.D. scholar, the room is ₹45,000 a year. The B.Sc. (Hons.) fee is ₹90,000. Call the PhD office."
    assert fee_access.withhold(said) == ("Yes, there is a hostel. Call the PhD office.", True)
    fellowship = "If you are a full-time Ph.D. scholar, you can apply for ₹40,000 a month."
    assert fee_access.withhold(fellowship, phd.pay()) == (fellowship, False)


def test_the_own_share_after_a_fellowship_is_the_full_time_fee():
    said = answer("After the PhD fellowship, how much do I spend from my pocket?").reply.text
    assert "₹60,000" in said and "₹35,000" not in said


def test_an_earlier_degree_beside_a_question_is_not_a_question():
    ask = answer("Nenu M.Tech chesanu, PhD cheyali anukuntunna, stipend entha vastundi?")
    assert ask.kinds == ("fellowship",) and ask.exact


async def test_the_name_question_and_the_buttons_stay_with_the_phd():
    assert interaction.subject("Which one is for M.Tech graduates?", {}, {"study_focus": "phd"}) == "phd"
    assert interaction.subject("I finished M.Tech CSE, which PhD fellowship is for me?", {}, {}) == "phd"
    assert interaction.subject_name("phd") == "the Ph.D."
    assert phd.buttons("How many coursework credits are required for a Ph.D.?") == ["PhD eligibility", "PhD fellowships", "How to apply for PhD"]


def test_coursework_does_not_bring_the_course_list():
    from app.services import card_service
    cards = card_service.generate_cards("How many coursework credits are required for a Ph.D.?", "12 credits", session_id="phd-coursework")
    assert "programs_offered" not in {c.get("type") for c in cards}


def test_a_new_subject_ends_the_phd():
    about_phd = [{"role": "user", "text": "PhD eligibility"}]
    assert phd.follow_up("B.Tech CSE fees", {}, about_phd) is None and phd.follow_up("Where is the hostel?", {}, about_phd) is None
    assert phd.follow_up("Why?", {}, about_phd) is None


async def test_the_admissions_helpline_stays_for_everything_else(public_chat):
    shown = await Chat().say("How do I apply for B.Tech?")
    assert PHD_OFFICE not in shown.text


# ------------------------------------------------------------------------------------------------- the model's own words
async def test_a_question_with_more_in_it_is_worded_by_the_model_from_the_facts(public_chat, monkeypatch):
    monkeypatch.setattr(agent, "_use_model", lambda client=None: True)
    public_chat.answers.append("Yes, you can. Your M.Tech marks meet the 55% minimum, and for robotics the PhD office (9618027788) can tell you who supervises.")
    shown = await Chat().say("I finished M.Tech with 62%, can I do a PhD about underwater robotics with a supervisor in Warangal?")
    assert public_chat.prompts, shown.text
    assert "9618027788" in shown.text and "55%" in shown.text
    assert "NOT KNOWN" in public_chat.prompts[0] and "₹60,000" not in public_chat.prompts[0]


@pytest.mark.parametrize("words", [
    "Please call the admissions helpline 833 100 3030.", "The last date is 15 January.", "You get ₹75,000 a month.", "Apply at https://admission.sru.edu.in/.", "Our Admissions Office can help you."])
def test_words_the_facts_do_not_hold_are_refused(words):
    ask = phd.read("Can I do a PhD about underwater robotics with a supervisor in Warangal?")
    assert phd.faults(words, ask, phd.brief(ask)[1])


def test_the_last_check_gives_the_right_office():
    wrong = "Please contact the Admissions Office (833 100 3030)."
    assert PHD_OFFICE in phd.own_office(wrong, "PhD coursework rules") and not HELPLINE.search(phd.own_office(wrong, "PhD coursework rules"))
    assert PDF_OFFICE in phd.own_office(wrong, "postdoc stipend")
    assert phd.own_office(wrong, "B.Tech CSE fee") == wrong


def test_the_phd_fee_is_only_in_the_facts_file():
    for page in [*(BACKEND / "data/handbook").glob("*.md"), *(BACKEND / "prompts").glob("*.md")]:
        for line in page.read_text(encoding="utf-8").splitlines():
            assert not (re.search(r"Ph\.D", line) and re.search(r"60,000|35,000", line)), page.name
    assert fees.inr(60000) in phd.read("PhD fees").reply.text


@pytest.mark.parametrize("question,topic", [
    ("PhD in robotics?", "robotics"), ("Do you offer PhD in law?", "law"), ("Is there a PhD in cyber security?", "cyber security"), ("I want to do a PhD on drones", "drones"),
    ("Can I do a PhD in robotics and drones, and who will be my guide?", "robotics and drones"), ("My M.Sc is in Physics 60%, can I do PhD in nanotechnology?", "nanotechnology"),
    ("How to apply for PhD in economics?", "economics"), ("What is the stipend for PhD in pharmacy?", "pharmacy"),
    ("Law lo PhD unda?", "Law"), ("Kya SRU mein law mein PhD hai?", "law"), ("Meeru robotics lo PhD istara?", "robotics")])
def test_a_subject_the_information_does_not_name_is_left_to_the_phd_office(question, topic):
    """Real Gemini said once that Engineering "covers" robotics and drones. Nothing says so."""
    ask = phd.read(question)
    assert ask.topic == topic and "whether" in ask.reply.text and f"**{topic}**" in ask.reply.text and "9618027788" in ask.reply.text
    facts = phd.brief(ask, question)[1]
    word = topic.split()[-1]
    assert "subject: not in the facts" in phd.faults(f"SR University offers a Ph.D. in Engineering, which covers {word}.", ask, facts)
    assert "subject: not in the facts" not in phd.faults(f"The PhD office can tell you whether {word} is open.", ask, facts)


@pytest.mark.parametrize("question", ["PhD in Warangal while I teach", "PhD in 3 years possible?", "PhD in part time mode", "PhD in Telugu medium?", "I have a PhD in law already, can I teach here?",
                                      "PhD in SRU admission process", "PhD in this university is good?", "PhD in other subjects", "PhD in progress, can I transfer?", "PhD in data science", "Is PhD in Physics available?",
                                      "SRU lo PhD unda?", "Nijamga SRU lo PhD unda?", "Weekends lo PhD cheyocha?", "India mein PhD kaise kare?", "CSE lo PhD unda?", "Part time lo PhD cheyocha?"])
def test_a_place_a_time_or_a_known_subject_is_not_an_unknown_subject(question):
    assert phd.read(question).topic == ""


def test_can_i_do_a_phd_in_a_named_subject_is_about_that_subject():
    ask = phd.read("Can I do PhD in mechanical engineering?")
    assert ask.kinds == ("subjects",) and "**Mechanical Engineering** is open" in ask.reply.text and "55%" in ask.reply.text


def test_is_a_named_subject_good_here_also_says_what_the_student_gets():
    ask = phd.read("Is SRU good for a PhD in agriculture compared to other universities?")
    assert ask.kinds == ("subjects", "research") and "School of Agriculture" in ask.reply.text and "450+" in ask.reply.text
    assert phd.read("PhD in agriculture").kinds == ("subjects",)


async def test_a_detail_left_open_about_the_phd_brings_no_admissions_call(public_chat, monkeypatch):
    """"Can I stay in the hostel during my PhD?" ended with the form for a call from admissions. The PhD office answers that."""
    monkeypatch.setattr(agent, "_use_model", lambda client=None: True)
    open_answer = "There are separate hostels for boys and girls. We don’t have a confirmed update from SR University on hostel places for Ph.D. scholars yet. Please call the PhD office (9618027788)."
    public_chat.answers += [open_answer] * 3
    shown = await Chat().say("Can I stay in the hostel during my PhD?")
    assert "9618027788" in shown.text and "counsellor_update" not in shown.types, (shown.text, shown.types)
