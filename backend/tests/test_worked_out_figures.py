"""A right figure that follows from two handbook figures stays in the answer (docs/132). Other figures are checked as before."""
import re
import uuid

import pytest

from app.sru_agent import agent, citations, guidance, typed_figures, understanding
from app.services import app_settings
from tests.test_counselling_policy import Recorder
from tests.test_v417_model_first import _text

HONOURS = "Degree with Honours: earn a minimum of **16 additional credits** through advanced courses."
DEGREE = "| Programme | Duration | Total Credits Range |\n| B.Tech | 8 semesters | **160 credits** |"
POLICY = ("Exception ($2\\times$ CTC Rule): a student placed at a package of 'X' may take part in the drive of one more company "
          "that offers at least $2\\text{X}$ (double the current offer).")
CREDITS = "How many credits does a B.Tech student have in total after also completing honours?"
OFFER = "A student already has an offer of 5 LPA. Which packages are still open to them in later drives?"


def _kept(sentence, said, *texts):
    cite = citations.select(f"{sentence} [Pa001]", [{"passage_id": f"Pa00{i}", "text": t} for i, t in enumerate(texts, 1)], said=said)
    return not cite["contradicted"]


@pytest.mark.parametrize("sentence, kept", [
    ("A B.Tech student with honours completes a total of 176 credits.", True),
    ("The total is **176 credits** (160 + 16).", True),
    ("A B.Tech student with honours completes a total of 180 credits.", False),
    ("The honours course costs ₹176 credits.", False),
])
def test_a_sum_needs_both_figures_in_the_sources(sentence, kept):
    assert _kept(sentence, CREDITS, HONOURS, DEGREE) is kept
    assert not _kept(sentence, CREDITS, HONOURS)                       # the 160 is in no passage


@pytest.mark.parametrize("sentence, twice", [
    ("They may still sit for companies offering 10 LPA or more.", {"10"}),
    ("With a 5 LPA offer, only drives of at least **10 LPA** stay open.", {"10"}),
    ("They may still sit for companies offering 11 LPA or more.", set()),
    ("The average package is 10 LPA.", set()),
    ("The highest package of a company was 10 LPA.", set()),
])
def test_only_the_double_of_the_named_offer(sentence, twice):
    assert typed_figures.twice_an_offer(sentence, OFFER) == twice


def test_double_an_offer_needs_the_rule_in_the_sources():
    sentence = "The student may still sit for a company that offers 10 LPA or more, one more drive."
    assert _kept(sentence, OFFER, POLICY)
    assert not _kept(sentence, OFFER, "A student may take part in the drive of one more company that offers a better package.")


@pytest.mark.parametrize("question, counts", [
    (CREDITS, False), ("How many books can a PG student borrow?", False),
    ("How many students are in CSE?", True), ("How many CSE students do you have?", True),
    ("How many seats does CSE have?", True), ("What is the intake of ECE?", True),
])
def test_what_a_student_has_is_not_the_number_of_students(question, counts):
    concern = guidance.concern(question)
    assert bool(concern and "student count" in concern.subject) is counts


@pytest.mark.parametrize("question, passage, written, right", [
    (CREDITS, r"16 additional credits", "A B.Tech student who also completes honours has a minimum of 176 credits in total.", "176"),
    (OFFER, r"CTC Rule", "A student with a 5 LPA offer can still attend drives of companies offering 10 LPA or more.", "10 LPA"),
])
async def test_the_right_answer_reaches_the_student(monkeypatch, question, passage, written, right):
    async def nothing(*_, **__):
        return None
    monkeypatch.setattr(understanding, "understand", nothing)
    app_settings.set_for_tests(ai_answers=False)

    async def ask(text):
        client = Recorder([_text(text)] * 4)
        done = [e async for e in agent.run_agent(question, f"sum-{uuid.uuid4().hex}", client=client, source="typed")][-1]
        return done["answer"], str(client.prompts[-1])
    _, prompt = await ask(written)
    named = next(i for i, body in re.findall(r"id: (P\w+)\](.*?)(?=\[[^\[\]]*id: P|\Z)", prompt, re.S) if re.search(passage, body))
    answer, _ = await ask(f"{written} [{named}]")
    assert right in answer and "hasn’t confirmed" not in answer


ROLL_CALL = """* **Hostel In-Time**:
  - Senior Students, Weekdays (Monday to Friday): must be inside by **9:00 PM**.
  - Senior Students, Weekends (Saturday & Sunday): must be inside by **9:30 PM**.
* **Biometric Roll Call Hours**:
  - Weekdays: Biometric attendance must be registered before **9:30 PM**.
  - Weekends: Biometric attendance must be registered before **10:00 PM**."""


@pytest.mark.parametrize("sentence, right", [
    ("The biometric roll call is open until 10:00 PM on Saturday.", True),
    ("On Sundays, biometric attendance must be registered before 10:00 PM.", True),
    ("On Wednesday the roll call must be registered before 9:30 PM.", True),
    ("On Monday the roll call is open until 10:00 PM.", False),
    ("On Sunday the roll call closes at 9:30 PM.", False),
])
def test_saturday_is_a_weekend_and_monday_a_weekday(sentence, right):
    assert citations.supports(sentence, ROLL_CALL)[0] is right


@pytest.mark.parametrize("sentence, passage, right", [
    ("There is no bus service on Saturday.", "The bus service runs on weekdays from the main gate.", True),
    ("The bus service also runs on Saturday.", "The bus service runs on weekdays from the main gate.", False),
    ("The reading hall is open on Sunday until 10:00 PM.", "The reading hall is open daily from 8:00 AM to 10:00 PM.", True),
])
def test_days_named_as_a_group(sentence, passage, right):
    assert citations.supports(sentence, passage)[0] is right
