"""v4.19 (P0-5): keyword fast paths may not answer a different question than the one asked.

Audit of 30 Nov 2026 (every golden question through quick_facts.answer): 19 answered by a fast path, 3 of them
wrongly; all three came from rules chosen because the question NAMED something (the Ph.D., the Vice-Chancellor).
"""
import json
import re
from pathlib import Path

import pytest

from app.sru_agent import quick_facts

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("question", [
    "What fellowship do full-time Ph.D. scholars from IITs or NITs get?",   # got the Ph.D. fee
    "How many coursework credits are required for a Ph.D.?",               # got the Ph.D. fee
    "What is the salary of the Vice-Chancellor?",                           # got the VC's name
    "What is the M.Tech thesis submission deadline?",
])
def test_a_question_about_something_else_goes_to_the_model(question):
    assert quick_facts.answer(question) is None


@pytest.mark.parametrize("question, must", [
    ("Do you offer PhD?", "Ph.D."),
    ("Is M.Tech available at SRU?", "M.Tech"),
    ("Who is the Vice-Chancellor of SRU?", "Vice-Chancellor"),
    ("who founded sru", "1976"),
    ("What is the PhD fee?", "Ph.D. fees"),                      # SR University sent the fees on 29 Dec 2026 (docs/125).
])
def test_the_questions_these_rules_are_for_still_get_the_quick_answer(question, must):
    got = quick_facts.answer(question)
    assert got and must in got.text


def test_no_fast_path_answer_misses_its_golden_fact():
    """Every golden question a fast path answers must contain the expected fact (and nothing forbidden)."""
    rows = [json.loads(l) for l in (ROOT / "evals/golden/golden_v1.jsonl").read_text(encoding="utf-8").splitlines() if l]
    wrong = []
    for r in rows:
        q = r.get("question") or (r.get("turns") or [""])[-1]
        got = quick_facts.answer(q)
        if got is None:
            continue
        ok = all(re.search(p, got.text, re.I) for p in r.get("expect") or []) and \
            not any(re.search(p, got.text, re.I | re.M) for p in r.get("must_not") or [])
        if not ok:
            wrong.append(r["id"])
    assert not wrong, f"fast path answered these golden questions without the expected fact: {wrong}"


def test_attribute_rules_are_not_affected_by_the_guard():
    """Rules that match the asked attribute itself (a contact number, wifi) are not entity rules."""
    got = quick_facts.answer("sru contact number")
    assert got and not got.entity_rule
