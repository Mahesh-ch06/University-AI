"""Fines are rules and not prices: Buddy states them without a mobile number, and every fee stays protected (docs/133)."""
import pathlib
import re
import uuid

import pytest

from app.sru_agent import agent, details_forms, fee_access
from tests.test_counselling_policy import Recorder
from tests.test_v417_model_first import _text

FINES = [
    "- **1st Violation:** Fine of **₹100**",
    "The fine is ₹100 the first time and ₹500 the second time.",
    "The fine for coming late to the hostel is ₹100 for the first violation, ₹500 for the second, and suspension without any refund of hostel fees for the third.",
    "Cooking inside hostel rooms is punishable with confiscation and a ₹5,000 fine.",
    "Smoking on campus has a fine of ₹5,000 and 2 weeks suspension.",
    "Students can be fined ₹10,000 for fighting.",
    "You will be fined ₹100.",
    "Ragging can bring fines ranging from ₹25,000 to ₹1,00,000.",
    "First level: Undertaking + **₹5,000 fine**; second level: 1 semester suspension + forfeiture of semester/hostel fees and deposits.",
    "Hostel lo late ga vaste modati sari ₹100 fine, rendo sari ₹500 fine untundi.",
    "మొదటిసారి ₹100 జరిమానా, రెండోసారి ₹500 జరిమానా ఉంటుంది.",
    "पहली बार ₹100 जुर्माना और दूसरी बार ₹500 जुर्माना लगता है।",
    "Late arrival fines:\n- 1st time: ₹100\n- 2nd time: ₹500\n- 3rd time: suspension",
    "**Hostel fines**\n\n- Cooking in the hostel room: ₹5,000\n- Loud music: ₹5,000",
    "| Violation | Fine |\n|---|---|\n| First | ₹100 |\n| Cooking in a hostel room | ₹5,000 |",
    "| Misconduct | 1st level | 2nd level |\n|---|---|---|\n| Cooking | Undertaking + ₹5,000 fine | Undertaking + ₹10,000 fine |",
    "If you arrive late, you pay ₹100 as a fine the first time.",
    "The penalty for late arrival is ₹100.",
    "Fine: ₹100",
    "Late arrival (first time): fine ₹100, second time: fine ₹500.",
    "A third violation leads to suspension; the first costs a ₹100 fine.",
    "Coming late means a fine: ₹100 first, then ₹500.",
]

PRICES = [
    "B.Tech CSE tuition is ₹3,50,000 a year.",
    "The hostel fee is ₹90,000 and the late fine is ₹100.",
    "Fine, the tuition fee is ₹3,50,000.",
    "That is fine. The hostel costs ₹90,000.",
    "The fee is fine: ₹90,000 a year.",
    "Fine, it is ₹90,000 for the hostel.",
    "A hostel room is ₹90,000 and there is a fine for coming late.",
    "There is a fine for late payment; the hostel is ₹90,000 a year.",
    "The Fine Arts course fee is ₹85,000.",
    "| Item | Amount |\n|---|---|\n| Hostel fee | ₹90,000 |\n| Mess | ₹40,000 |",
    "Hostel fees and fines:\n- AC room: ₹90,000\n- Two sharing: ₹1,00,000",
    "The fine is ₹100, and the AC hostel room is ₹1,00,000.",
    "The fine is ₹100 while a scholarship of ₹50,000 is possible.",
    "No fine applies if you pay the ₹25,000 enrolment fee on time.",
    "Pay ₹1,75,000 per semester, or a fine is added.",
    "The fine is high and the hostel room is ₹90,000.",
    "Your fee after the 30% scholarship is ₹2,45,000, with no fine.",
    "Hostel: ₹90,000. Late fine: ₹100.",
    "A fine of ₹3,50,000 is the tuition.",
    "If you pay the hostel ₹90,000 late there is a fine.",
    "₹90,000 hostel, fine extra.",
    "Yes, ₹90,000 is fine.",
    "₹90,000 for the hostel is fine.",
    "Is ₹90,000 fine for you?",
    "If that is fine, the hostel is ₹90,000.",
    "Fine! The hostel is ₹90,000.",
]
_PRICE = re.compile(r"3,50,000|90,000|85,000|40,000|1,00,000|50,000|25,000|1,75,000|2,45,000|30%")


@pytest.mark.parametrize("text", FINES)
def test_a_fine_is_shown_without_a_number(text):
    assert fee_access.withhold(text) == (text, False)


@pytest.mark.parametrize("text", PRICES)
def test_a_price_beside_the_word_fine_stays_protected(text):
    public, cut = fee_access.withhold(text)
    assert cut and not _PRICE.search(public)


# Found in the review of 1 Jan 2027: a fee up to ₹1,00,000 was read as a fine when a fine stood in the same sentence.
_FEES = ["The tuition fee is {}", "B.Tech CSE: {}", "Hostel fee: {}", "The AC room is {} a year", "{} is the bus fee", "{} for the hostel",
         "Hostel (AC, 4 sharing) – {}", "the bus from Hanamkonda is {}", "you save {}", "Scholarship of {}", "Caution deposit {}", "the mess is {}",
         "the first year is {}", "హాస్టల్ ఫీజు {}", "हॉस्टल फीस {} है"]
_WITH_FINES = ["the late fine is ₹100", "a fine of ₹500 applies", "₹5,000 fine for damage", "fined ₹5,000 for smoking", "there is a fine for loud music",
               "late arrival: ₹100 fine the first time, ₹500 the second time", "late ga vaste ₹100 fine", "₹100 जुर्माना लगता है", "that is fine"]
_JOINS = [" and ", ", ", "; ", ". ", " while ", " – ", " with ", " (", " | ", "\n- ", " + ", " or ", " kuda ", " aur ", " మరియు "]


@pytest.mark.parametrize("heading", ["", "**Fines**\n- ", "Hostel rules and fines:\n\n- "])
@pytest.mark.parametrize("fee", _FEES)
def test_no_fee_is_shown_because_a_fine_stands_beside_it(fee, heading):
    for amount in ("₹7,777", "₹65,000", "₹1,00,000"):
        priced = fee.format(amount)
        for fine in _WITH_FINES:
            for join in _JOINS:
                for text in (priced + join + fine, fine + join + priced):
                    assert amount[1:] not in fee_access.withhold(heading + text)[0], heading + text


def test_every_fine_in_the_handbook_is_shown():
    handbook = pathlib.Path(__file__).resolve().parents[1] / "data" / "handbook"
    blocks = [b for path in sorted(handbook.glob("*.md")) for b in re.split(r"\n\s*\n", path.read_text(encoding="utf-8"))]
    fines = [re.findall(r"₹[\d,]+\**\s+fine\b|[Ff]ine of \**₹[\d,]+", b) for b in blocks]
    assert sum(map(len, fines)) >= 10
    for block, found in zip(blocks, fines):
        shown = fee_access.withhold(block)[0] if found else ""
        assert all(fine in shown for fine in found), block


@pytest.mark.parametrize("question", [
    "What is the fine for coming late to the hostel?",
    "hostel late fine entha?",
    "hostel lo late ga vaste fine entha",
    "what is fine for smoking",
    "how much is the fine for cooking in the hostel room",
    "late fine kitna hai hostel mein",
    "జరిమానా ఎంత?",
])
def test_a_question_about_a_fine_opens_no_form(question):
    assert not details_forms.needs_phone(question)


@pytest.mark.parametrize("question", [
    "hostel fee and late fine",
    "What is the hostel fee?",
    "is it fine to stay in the hostel and how much is it",
    "hostel entha",
    "fine arts course fee",
    "what is the fine and how much is the hostel",
    "fine, tell me the fees",
    "fine, hostel entha",
    "penalty for late fee payment",
    "CSE fee entha",
])
def test_a_question_about_a_fee_still_does(question):
    assert details_forms.needs_phone(question)


def test_a_fee_and_a_fine_in_one_question_are_taken_apart():
    both = fee_access.split("What is the hostel fee and what is the late fine?")
    assert both.public == "What is the late fine?" and both.held == "What is the hostel fee?"


async def _answer(question, written):
    done = [e async for e in agent.run_agent(question, f"fine-{uuid.uuid4().hex}", client=Recorder([_text(written)]),
                                             require_contact_details=True)][-1]
    return done["answer"], [c.get("type") for c in done["cards"]]


async def test_the_whole_hostel_rule_reaches_a_student_without_a_number():
    answer, cards = await _answer("What is the fine for coming late to the hostel?",
                                  "Late arrival in the hostel has these fines:\n- **1st violation:** ₹100\n- **2nd violation:** ₹500\n"
                                  "- **3rd violation:** suspension from the hostel without any refund of hostel fees")
    assert "₹100" in answer and "₹500" in answer and "suspension" in answer
    assert details_forms.CONTACT_CARD not in cards


async def test_a_hostel_price_in_the_same_answer_is_still_taken_out():
    answer, _ = await _answer("What is the fine for coming late to the hostel?",
                              "The fine for coming late is ₹100 the first time and ₹500 the second time. The hostel fee is ₹90,000 a year.")
    assert "₹100" in answer and "₹500" in answer and "90,000" not in answer
