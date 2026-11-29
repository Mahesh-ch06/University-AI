"""v4.18.1: the University Library Profile 2025-26 is approved knowledge.

The source document also lists login details for the subscribed e-resources and campus-network addresses; those
must never reach the chatbot's knowledge, because anything in the handbook can be quoted to any visitor.
"""
import re
from pathlib import Path

import pytest

from app.sru_agent import knowledge
from scripts import ingest_handbook_docs

HANDBOOK = Path(__file__).resolve().parents[1] / "data" / "handbook"
LIBRARY_FILE = "16_university_library_profile_2025_26.md"


@pytest.fixture(scope="module", autouse=True)
def _load_handbook():
    knowledge.reload(HANDBOOK)


def test_library_profile_is_registered_for_the_vector_index():
    docs = {d["file"]: d for d in ingest_handbook_docs.HANDBOOK_DOCS}
    assert LIBRARY_FILE in docs
    assert docs[LIBRARY_FILE]["title"] == "SRU University Library Profile 2025-26"
    assert (HANDBOOK / LIBRARY_FILE).is_file()


@pytest.mark.parametrize("question, expected", [
    ("What are the library timings?", "8:00 AM to 8:00 PM"),
    ("Is the library open on Sunday?", "10:00 AM to 4:00 PM"),
    ("reading hall timings", "8:00 AM to 10:00 PM"),
    ("How many books are there in the SRU library?", "53,111"),
    ("Does the library have IEEE journals?", "IEEE"),
    ("What is DELNET?", "DELNET"),
    ("how do I become a library member", "circulation counter"),
    ("how many newspapers does the library get", "11 daily newspapers"),
])
def test_library_questions_find_the_library_profile(question, expected):
    hits = knowledge.search(question, k=4, min_score=1.0)
    assert hits, question
    library = [h for h in hits if h["source"] == LIBRARY_FILE]
    assert library, f"{question!r} did not reach the library profile: {[h['title'] for h in hits]}"
    assert any(expected in h["text"] for h in library)


def test_library_hours_agree_across_the_handbook():
    """The older campus-life page had 8:30-8:30; the official 2025-26 profile says 8:00-8:00."""
    campus = (HANDBOOK / "01_campus_life_and_facilities.md").read_text(encoding="utf-8")
    assert "8:30 AM to 8:30 PM" not in campus
    assert "8:00 AM to 8:00 PM" in campus
    assert "3,100 sq. metres" in campus


def test_no_credentials_or_private_addresses_in_any_handbook_file():
    private_ip = re.compile(r"\b(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+\b")
    for path in sorted(HANDBOOK.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"pass\s*word|passwd|\blogin\s*:|\busername\s*:", text, re.I), path.name
        assert not private_ip.search(text), path.name


def test_library_profile_keeps_no_personal_email():
    text = (HANDBOOK / LIBRARY_FILE).read_text(encoding="utf-8")
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", text)


@pytest.mark.parametrize("question", [
    "Is there plagiarism checking software for PhD students?",
    "How do I upload my Ph.D. thesis to Shodhganga?",
    "Can M.Tech students use the IEEE journals in the library?",
])
def test_phd_or_mtech_in_a_library_question_is_not_answered_as_the_programme(question):
    from app.sru_agent import quick_facts
    assert quick_facts.answer(question) is None


@pytest.mark.parametrize("question", ["Do you offer PhD?", "Is M.Tech available at SRU?"])
def test_programme_questions_still_get_the_quick_answer(question):
    from app.sru_agent import quick_facts
    a = quick_facts.answer(question)
    assert a and ("Ph.D." in a.text or "M.Tech" in a.text)
