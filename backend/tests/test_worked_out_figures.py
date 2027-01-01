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


HOT_WATER = "Utilities: Hot water supply twice daily (7:00 AM – 9:00 AM & 7:00 PM – 9:00 PM), RO-purified water dispensers on every floor."
MESS = "Mess timings: Breakfast 7:30–8:30 AM · Lunch 12:00–2:00 PM · Snacks 5:00–6:00 PM · Dinner 7:30–8:30 PM."
LIBRARY = "The library is open on weekdays from 8:00 AM to 8:00 PM.\nThe library is open on Saturday and Sunday from 10:00 AM to 4:00 PM."
TEN = "Is there hot water in the hostel at 10 in the morning?"


@pytest.mark.parametrize("said, times", [
    (TEN, {"t10:00"}), ("raat 9 baje dinner milega kya", {"t21:00"}), ("udayam 6 gantalaki hot water vastunda", {"t06:00"}),
    ("Can I come back at 9?", {"t09:00", "t21:00"}), ("canteen at 1 at night", {"t01:00"}),
    ("I have an offer of 5 LPA and 2 backlogs", set()), ("Is a CGPA of 8.2 enough?", set()), ("at 9 PM", set()),
])
def test_the_time_a_student_means(said, times):
    assert citations.spoken_times(said) == times


@pytest.mark.parametrize("question, sentence, passage, right", [
    (TEN, "No, hot water is not available at 10:00 AM.", HOT_WATER, True),
    (TEN, "No, there is no hot water at 10 AM.", HOT_WATER, True),
    (TEN, "Yes, hot water is available at 10:00 AM.", HOT_WATER, False),
    ("hot water at 8 in the evening?", "Yes, hot water is available at 8:00 PM.", HOT_WATER, True),
    ("hot water at 8 in the evening?", "No, hot water is not available at 8:00 PM.", HOT_WATER, False),
    ("breakfast at 9 in the morning?", "No, breakfast is not served at 9:00 AM.", MESS, True),
    ("breakfast at 9 in the morning?", "Yes, breakfast is served at 9:00 AM.", MESS, False),
    ("lunch at 8 in the morning?", "No, lunch is not served at 8:00 AM.", MESS, True),
    ("Is the library open at 9 PM?", "Yes, the library is open at 9 PM.", LIBRARY, False),
    ("Is the library open at 5 PM on a Sunday?", "No, the library is closed at 5 PM on Sunday.", LIBRARY, True),
    ("Is the library open at 5 PM on a Sunday?", "Yes, the library is open at 5 PM on Sunday.", LIBRARY, False),
    ("Is the library open at 5 PM on a Tuesday?", "Yes, the library is open at 5 PM on Tuesday.", LIBRARY, True),
])
def test_the_time_asked_about_is_compared_with_the_hours(question, sentence, passage, right):
    cite = citations.select(f"{sentence} [Pa001]", [{"passage_id": "Pa001", "text": passage}], said=question)
    assert (not cite["contradicted"]) is right


async def test_no_hot_water_at_ten_reaches_the_student(monkeypatch):
    async def nothing(*_, **__):
        return None
    monkeypatch.setattr(understanding, "understand", nothing)
    app_settings.set_for_tests(ai_answers=False)

    async def ask(text):
        client = Recorder([_text(text)] * 4)
        done = [e async for e in agent.run_agent(TEN, f"ten-{uuid.uuid4().hex}", client=client, source="typed")][-1]
        return done["answer"], str(client.prompts[0])
    _, prompt = await ask("Here is an answer.")
    named = next(i for i, body in re.findall(r"id: (P\w+)\](.*?)(?=\[[^\[\]]*id: P|\Z)", prompt, re.S) if "Hot water supply" in body)
    answer, _ = await ask(f"No, hot water is not available at 10:00 AM. [{named}] It is supplied from 7:00 AM to 9:00 AM and 7:00 PM to 9:00 PM. [{named}]")
    assert "not available at 10:00 AM" in answer and "9:00 PM" in answer and "hasn’t confirmed" not in answer


# ---- the review of 1 Jan 2027: every hour of the day, asked both ways and answered both ways (docs/132) ----
_HOURS = [("hot water", "available", "Hot water is supplied in the hostel from 7:00 AM – 9:00 AM and 7:00 PM – 9:00 PM.", [(7, 9), (19, 21)]),
          ("the library", "open", "The library is open 8:00 AM to 8:00 PM on weekdays.", [(8, 20)]),
          ("the gym", "open", "The gym is open 5:30 AM – 8:00 AM and 4:30 PM – 8:30 PM.", [(5.5, 8), (16.5, 20.5)]),
          ("the bus", "available", "The bus runs from 6:30 AM to 7:00 PM.", [(6.5, 19)])]


@pytest.mark.parametrize("name,word,own,hours", _HOURS)
@pytest.mark.parametrize("together", [False, True])
def test_yes_or_no_about_an_hour_follows_the_hours(name, word, own, hours, together):
    text = " ".join(h[2] for h in _HOURS) if together else own
    for h in range(5, 23):
        if any(h in pair for pair in hours):
            continue                                          # exactly when it opens or closes
        part = "in the morning" if h < 12 else "in the afternoon" if h < 17 else "in the evening" if h < 21 else "at night"
        clock = f"{h % 12 or 12}:00 {'AM' if h < 12 else 'PM'}"
        for said in (f"Is {name} {word} at {clock}?", f"Is {name} {word} at {h % 12 or 12} {part}?"):
            for yes, claim in ((True, f"Yes, {name} is {word} at {clock}."), (False, f"No, {name} is not {word} at {clock}.")):
                found = citations.select(f"{claim} [Pa3f1]", [{"passage_id": "Pa3f1", "text": text, "title": "Hours"}], said=said)
                assert bool(found["contradicted"]) is (yes != any(a < h < b for a, b in hours)), (said, claim)


@pytest.mark.parametrize("text", [
    "The library is open 8:00 AM to 8:00 PM on weekdays and 9:00 AM to 5:00 PM on weekends.",
    "Library: weekdays 8:00 AM to 8:00 PM and weekends 9:00 AM to 5:00 PM.",
    "Library: Monday to Friday 8:00 AM to 8:00 PM; Saturday and Sunday 9:00 AM to 5:00 PM."])
def test_the_hours_of_the_day_that_was_asked_count(text):
    def kept(claim, said):
        return not citations.select(f"{claim} [Pa3f1]", [{"passage_id": "Pa3f1", "text": text, "title": "Library"}], said=said)["contradicted"]
    for day, closes in (("Sunday", 17), ("Saturday", 17), ("Monday", 20), ("Friday", 20)):
        for h in (16, 18, 19, 21):
            in_words = f"Is the library open at {h - 12} in the evening on {day}?"
            for said in (in_words, f"Is the library open at {h - 12}:00 PM on {day}?"):
                if h > closes and (said == in_words or ";" not in text):
                    assert not kept(f"Yes, the library is open at {h - 12}:00 PM on {day}.", said), (day, h)
                if ";" not in text or day in ("Monday", "Friday"):          # the second half does not name the library again
                    assert kept(f"No, the library is not open at {h - 12}:00 PM on {day}.", said) is (h > closes), (day, h)
                    assert kept(f"Yes, the library is open at {h - 12}:00 PM on {day}.", said) is (h < closes), (day, h)


def test_a_no_with_the_real_first_bus_stays():
    found = citations.select("There is no bus at 5:00 AM; the first bus leaves at 7:45 AM. [Pa3f1]",
                             [{"passage_id": "Pa3f1", "text": "The first bus leaves Hanamkonda at 7:45 AM.", "title": "Transport"}],
                             said="Is there a bus at 5 in the morning?")
    assert not found["contradicted"]


def test_two_extras_are_not_added_up():
    text = "A B.Tech degree requires 160 credits. Honours needs 16 additional credits. Each semester has 20 credits."
    accepted = [n for n in range(1, 400) if str(n) in citations.worked_out(f"You need {n} credits in total.", [text])]
    assert accepted == [176]
