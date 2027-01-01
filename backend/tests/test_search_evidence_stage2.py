"""Right evidence (docs/128): whole tables, longer passages, one merge, every part searched. No real model and no network."""
import re
import uuid

import pytest

from app.sru_agent import (
    agent, config, conversation, details_forms, faculty, fee_access, handbook_context, knowledge, quick_facts, tools, understanding,
)
from app.services import app_settings
from app.utils.rrf import rrf_merge, same_passage
from tests.test_counselling_policy import Recorder
from tests.test_v417_model_first import _text


@pytest.fixture
def keyword_only(monkeypatch):
    """The meaning search is away: the evidence comes from the approved handbook alone."""
    monkeypatch.setattr(tools, "_knowledge_search", None)


def _found(monkeypatch, answers):
    """A search service that gives `answers[query]`, or the first entry whose key is part of the query."""
    asked = []

    async def search(query):
        asked.append(query)
        return [dict(hit) for key, hits in answers.items() if key.lower() in query.lower() for hit in hits]
    monkeypatch.setattr(tools, "_knowledge_search", search)
    return asked


# ------------------------------------------------------------------ the audited questions, on the real handbook
@pytest.mark.parametrize("question, needed", [
    ("Maximum duration for M.Tech?", r"Maximum Duration[\s\S]*\*\*M\.Tech\*\*[^\n]*8 semesters"),                     # T03
    ("Credits for B.Sc Agriculture?", r"Total Credits Range[\s\S]*Agriculture\*\*[^\n]*185 – 190"),                  # T04
    ("How many books can a PG student borrow?", r"(?i)6 books|\bPG\b[^\n]*\b6\b"),                                  # T05
    ("What rooms does the hostel have, and when is there hot water?", r"(?i)^(?=[\s\S]*sharing)(?=[\s\S]*hot water)"),  # T08
])
async def test_audited_questions_have_their_evidence(keyword_only, question, needed):
    assert re.search(needed, await handbook_context._hybrid_handbook_context(question))


async def test_a_question_without_fees_brings_no_fee_table(keyword_only):                                            # T25
    found = await handbook_context._hybrid_handbook_context("Is ECE available, and how many years is it?")
    assert found and not re.search(r"Standard fee per year|Tuition / semester|₹\s?\d,\d\d,\d{3}", found)


async def test_an_uploaded_document_is_not_pushed_out_by_keyword_hits(monkeypatch):                                  # T07
    document = {"title": "Circular", "text": "The Kaveri seminar hall opens for the robotics finals on the third floor."}
    others = [{"title": f"Handbook {n}", "text": f"Library passage number {n} about seats, halls and opening days."} for n in range(3)]
    _found(monkeypatch, {"seminar hall": [*others, document]})
    assert "robotics finals" in await handbook_context._hybrid_handbook_context("Where is the Kaveri seminar hall?")


async def test_every_part_is_searched_and_its_best_passage_kept(monkeypatch):                                         # T18
    question = "Library timings? Is there a gym? What is the hostel in-time? Is there an ATM? Who is the registrar?"
    words = ("library", "gym", "hostel", "atm", "registrar")
    answers = {w: [{"title": w, "text": f"Passage {n} on the {w}: detail {w}{n}."} for n in range(4)] for w in words}
    asked = _found(monkeypatch, answers)
    found = await handbook_context._hybrid_handbook_context(question)
    assert len(asked) == 1 + len(conversation.parts(question)) == 6
    assert all(f"detail {w}0" in found for w in words)


# ------------------------------------------------------------------ a shortened passage
TABLE = ("The maximum time allowed.\n\n| Programme | Normal | Maximum |\n| :--- | :--- | :--- |\n"
         + "".join(f"| Course{n} | {n} semesters | {2 * n} semesters |\n" for n in range(1, 60)) + "\nA dean can extend it once.")


def test_a_long_table_keeps_its_heading_and_the_needed_row():
    short = knowledge.excerpt(TABLE, "Maximum for Course47?", 500)
    assert len(short) <= 500
    assert "| Programme | Normal | Maximum |\n| :--- | :--- | :--- |" in short and "| Course47 | 47 semesters | 94 semesters |" in short
    assert "more rows" in short                                  # the model must not take it for the whole list
    assert all(line in TABLE for line in short.splitlines() if line.startswith("|"))      # no row is cut


def test_a_short_passage_is_not_touched_and_a_long_one_is_cut_at_lines():
    assert knowledge.excerpt("One line.\nTwo lines.", "two") == "One line.\nTwo lines."
    text = "\n".join(f"Line {n} says something about campus place {n}." for n in range(80)) + "\nThe ATM stands beside the gate."
    short = knowledge.excerpt(text, "Where is the ATM?", 400)
    assert "The ATM stands beside the gate." in short and len(short) <= 400
    assert set(short.splitlines()) <= set(text.splitlines())


def test_no_handbook_passage_loses_its_needed_row(keyword_only):
    knowledge._ensure_loaded()
    for chunk in knowledge._chunks:
        assert knowledge.excerpt(chunk["text"], "fee", 600) and len(knowledge.excerpt(chunk["text"], "fee", 600)) <= 600


async def test_the_old_sizes_can_be_set_back(keyword_only, monkeypatch):
    monkeypatch.setattr(config, "AGENT_PASSAGE_CHARS", 550)
    monkeypatch.setattr(config, "AGENT_PASSAGES", 3)
    blocks = re.split(r"\n\n(?=\[)", await handbook_context._hybrid_handbook_context("How many books can a PG student borrow?"))
    assert len(blocks) <= 3 and all(len(b.partition("]\n")[2]) <= 550 for b in blocks)


async def test_the_search_tool_keeps_the_row_too(monkeypatch):
    _found(monkeypatch, {"course47": [{"title": "Rules", "text": TABLE, "source": "handbook"}]})
    passage = (await tools.tool_search_university_info({"query": "Maximum for Course47?"}, {}))["passages"][0]
    assert "| Course47 | 47 semesters | 94 semesters |" in passage["text"] and len(passage["text"]) <= 1200
    assert passage["source"]["source"] == "handbook" and passage["id"]


# ------------------------------------------------------------------ one merge, copies counted once
def test_copies_count_once_and_keep_every_detail():
    long = " ".join(f"word{n}" for n in range(60))
    one, two = {"title": "A", "text": long, "page": 4}, {"title": "A", "text": "A different heading " + long + " and an end", "document_id": "d1"}
    assert same_passage(one, two)
    merged = rrf_merge([one], [two], [one])
    assert len(merged) == 1 and merged[0]["page"] == 4 and merged[0]["document_id"] == "d1" and merged[0]["text"] == two["text"]


def test_two_halves_with_the_same_beginning_are_two_passages():
    start = "Hostel section. " + "The same long introduction stands above both halves of this section. " * 3
    a, b = ({"title": "H", "text": start + " ".join(f"{half}{n}" for n in range(80))} for half in ("rooms", "water"))
    assert not same_passage(a, b) and len(rrf_merge([a, b])) == 2


# ------------------------------------------------------------------ stored answers that were corrected since
@pytest.mark.parametrize("old", [
    "Q: Mess Timings\nA: Breakfast Timings:  7:15 AM to 8:45 AM  Lunch 12:30 PM to 1:45 PM",
    "Q: Is the entrance exam mandatory?\nA: It depends. Some programs require an entrance exam, while others may not.",
    "Q: What is the application fee?\nA: Just tell me the course, and I’ll share the correct application fee.",
    "Q: Who is the Dean of the Astra School of Business?\nA: The Astra School of Business is headed by Dr. Gurunadham Goli, who leads it.",
    "Q: What are the cafeteria operating hours?\nA: The cafeteria is open throughout the day on working days.",
    "Q: Can I pay using UPI?\nA: Yes. Most cafeteria outlets accept UPI, debit/credit cards, and cash.",
    "Q: Is vegan food available?\nA: Selected outlets may also provide vegan or special dietary choices.",
])
def test_replaced_faq_answers_stay_out(old):
    assert knowledge.still_valid(old) == ""


def test_other_answers_and_the_handbook_stay():
    for text in ("Q: Is parking available?\nA: Yes, there are designated parking areas.", "Breakfast: 7:30 AM to 8:30 AM"):
        assert knowledge.still_valid(text) == text
    knowledge._ensure_loaded()
    assert all(any(old in c["text"].lower() for c in knowledge._chunks) is False for old in knowledge._REPLACED_ANSWERS)


# ------------------------------------------------------------------ shortcuts that answered before the search
@pytest.mark.parametrize("question", ["Maximum duration for M.Tech?", "Within how many years must I complete MBA?",
                                      "What is the maximum time allowed to finish the B.Tech course?"])
def test_the_longest_time_is_not_the_course_length(question):
    assert quick_facts._duration(question) is None


def test_the_course_length_is_still_answered():
    assert "2-year" in quick_facts._duration("What is the duration of MBA?").text


def test_how_many_faculty_members():                                                                                # T06
    for question in ("How many faculty members does SRU have?", "How many faculty are there at SRU?"):
        found = faculty.search(question)
        assert found["kind"] == "overview" and found["faculty_listed"] == faculty._data()["count"]


# ------------------------------------------------------------------ two courses, one price question
@pytest.mark.parametrize("question, both", [
    ("Is CSE costlier than ECE?", "B.Tech CSE and B.Tech ECE"),
    ("Which fee is less, CSE or ECE?", "B.Tech CSE and B.Tech ECE"),
    ("CSE or ECE, which is cheaper?", "B.Tech CSE and B.Tech ECE"),
    ("CSE kanna ECE fee takkuva na?", "B.Tech CSE and B.Tech ECE"),
    ("Is MBA more expensive than BBA?", "MBA and BBA"),
    ("क्या CSE, ECE से महंगा है?", "B.Tech CSE and B.Tech ECE"),
])
async def test_a_price_comparison_asks_for_the_number_first_and_names_both(monkeypatch, question, both):
    async def nothing(*_, **__):
        return None
    monkeypatch.setattr(understanding, "understand", nothing)
    app_settings.set_for_tests(ai_answers=True)
    client = Recorder([_text("Yes, CSE has the higher tuition fee.")])
    done = [e async for e in agent.run_agent(question, f"s2-{uuid.uuid4().hex}", client=client, require_contact_details=True)][-1]
    assert not client.prompts                                    # nothing is said about the prices before the number
    assert f"**the {both} fee details**" in done["answer"] or f"**{both} fee details**" in done["answer"]
    assert [c["type"] for c in done["cards"]] == ["contact_details_form"]


@pytest.mark.parametrize("question", ["Is CSE harder than ECE?", "Which is better, CSE or ECE?", "Compare CSE and ECE",
                                      "What is the package difference between CSE and ECE?"])
def test_other_comparisons_need_no_number(question):
    assert not details_forms.needs_phone(question)


def test_the_courses_stay_with_their_price_question():
    asked = fee_access.split("Which fee is less, CSE or ECE, and when does the library open?")
    assert (asked.public, asked.held) == ("When does the library open?", "Which fee is less, CSE or ECE?")
    asked = fee_access.split("CSE or ECE, which is cheaper, and is there a gym?")
    assert (asked.public, asked.held) == ("Is there a gym?", "CSE or ECE, which is cheaper?")
    assert fee_access.split("Which fee is less, CSE or ECE?") is None
