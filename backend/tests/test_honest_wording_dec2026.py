"""Decision D1 (audit, 20 Dec 2026): honest wording for unverified details, and fixed replies read from data.

"Awaiting confirmation" claims a question was sent to the university. Nothing sends one yet, so no reply
may say it. Replies that name programme options must read them from the fee-policy data, not from
a copy in code that can go stale.
"""
from __future__ import annotations

import re
from pathlib import Path

from app.sru_agent import counsellor_updates, fees, study_guidance

AGENT = Path(study_guidance.__file__).parent


def test_no_reply_claims_the_university_was_asked():
    offenders = [f"{path.name}:{n}" for path in sorted(AGENT.glob("*.py"))
                 for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
                 if re.search(r"awaiting confirmation from SR University", line, re.I)]
    assert offenders == []


def test_polish_turns_a_model_gap_into_the_honest_sentence():
    reply = counsellor_updates.polish("I can't confirm whether the hostel has a gym.")
    assert reply == "SR University hasn’t confirmed whether the hostel has a gym."
    assert counsellor_updates.needs_update(reply)


def test_bba_branches_follow_the_programme_data(monkeypatch):
    data = fees.load_data()
    text = study_guidance._bba_branches()
    for area in re.search(r"\(([^)]+)\)", data["programs"]["bba_specialised"]["name"])[1].split(", "):
        assert area in text
    changed = {**data, "programs": {**data["programs"], "bba_specialised": {
        **data["programs"]["bba_specialised"], "name": "BBA (Finance, Marketing)"}}}
    monkeypatch.setattr(fees, "load_data", lambda: changed)
    assert "in Finance and Marketing." in study_guidance._bba_branches()
    assert "Business Analytics" not in study_guidance._bba_branches()
