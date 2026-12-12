"""docs/94: the Education Loan & Financial Assistance module (12 Dec 2026).

The knowledge lives in verified facts (fact.finance.*) and handbook page 18; education_loans reads what the student
gave (amount, income, quota, bank, language), applies the scheme limits stored in the facts and writes the turn
note. These tests pin the limits at their boundaries, the honesty rules (no promised approval, no invented bank
partner, no unverified fee reimbursement) and the routing (loan questions reach the model, not a canned reply or
the concession steps).
"""
import json
import re
import uuid
from pathlib import Path

import pytest
from google.genai import types

from app.sru_agent import (affordability, answer_check, education_loans as el, fact_service, followups, quick_facts,
                           response_builder)

BACKEND = Path(__file__).resolve().parents[1]
FACTS = json.loads((BACKEND / "app/sru_agent/knowledge_base/verified_facts.json").read_text())["facts"]
HANDBOOK = (BACKEND / "data/handbook/18_education_loans_pm_vidyalaxmi.md").read_text()
LOAN_FACTS = [f for f in FACTS if f["fact_id"].startswith("fact.finance.")]


def _fact(fid):
    return next(f for f in FACTS if f["fact_id"] == fid)


# ------------------------------------------------------------------ knowledge: structured, sourced, dated ----
def test_loan_facts_carry_sources_dates_and_scheme_terms():
    assert {f["fact_id"] for f in LOAN_FACTS} >= {el.PM_FACT, el.BANK_FACT, el.GOV_FACT, el.DOCS_FACT}
    for f in LOAN_FACTS:
        assert f["verification_status"] == "verified" and f["last_audited"] == "2026-12-12"
        assert f["academic_year"] == "2027-28" and f["metadata"]["aspect"] == "loans"
    pm = _fact(el.PM_FACT)
    assert any(s["url"] == "https://pmvidyalaxmi.co.in/" for s in pm["metadata"]["sources"])
    assert any("pib.gov.in" in s["url"] for s in pm["metadata"]["sources"])
    t = el.terms()
    assert (t["credit_guarantee_loan_limit"], t["credit_guarantee_percent"]) == (750000, 75)
    assert (t["subvention_income_limit"], t["subvention_loan_limit"], t["subvention_percent"]) == (800000, 1000000, 3)
    assert t["csis_income_limit"] == 450000


def test_institutional_eligibility_is_stated_with_its_evidence():
    pm = _fact(el.PM_FACT)
    assert pm["metadata"]["aishe_code"] == "U-1318" and "U-1318" in pm["statement"]
    rows = {r["bank"]: r["status"] for r in pm["metadata"]["qhei_listings"]}
    assert rows["State Bank of India"] == "verified"
    assert rows["Punjab National Bank"] == "university_reported"      # not fetched by us: attributed to SRU
    line = el._listing_line()
    assert "State Bank of India" in line and "SR University reports" in line and "2 December 2026" in line
    assert "not a loan approval" in line


def test_ranking_is_the_engineering_category_never_overall():
    note = el.turn_note("Can I get an education loan at SRU?")
    assert "91st in NIRF 2025 Engineering" in note and "never 'overall'" in note
    assert "NIRF 2025" in HANDBOOK and "not an overall NIRF rank" in HANDBOOK


def test_no_partner_bank_interest_rate_or_timeline_is_invented():
    assert all(f["metadata"].get("sru_bank_tie_up_verified", False) is False for f in LOAN_FACTS)
    banks = _fact(el.BANK_FACT)
    assert "no verified loan tie-up or partnership with any bank" in banks["statement"]
    assert "examples only" in banks["statement"]
    blob = " ".join(f["statement"] for f in LOAN_FACTS) + HANDBOOK
    assert not re.search(r"\d+(?:\.\d+)?\s*%\s*(?:p\.?a\.?|per\s+annum|interest\s+rate)", blob, re.I)
    assert not re.search(r"(?:within|in)\s+\d+\s+(?:working\s+)?days", blob, re.I)
    assert not re.search(r"\b(?:guaranteed|assured)\s+(?:loan|approval)\b", blob, re.I)


# ------------------------------------------------------------- loan amounts around the ₹7.5 lakh limit ----
def test_amount_below_the_credit_guarantee_limit():
    lines = " ".join(el.amount_lines(500000))
    assert "₹5 lakh is below ₹7.5 lakh" in lines and "75% credit guarantee" in lines
    assert "still repays the whole loan" in lines


def test_amount_equal_to_the_credit_guarantee_limit():
    assert "exactly the ₹7.5 lakh limit" in " ".join(el.amount_lines(750000))


def test_amount_above_the_limit_is_allowed_and_7_5_lakh_is_not_a_cap():
    lines = " ".join(el.amount_lines(1500000))
    assert "₹15 lakh is above ₹7.5 lakh" in lines and "NOT the maximum loan" in lines
    assert "apply for the amount needed" in lines and "bank assesses" in lines
    assert "loans up to ₹10 lakh" in lines                  # subvention limit named, larger loans to the bank


# --------------------------------------------------------------------- income and interest help ----
@pytest.mark.parametrize("income, expected", [
    (300000, "PM-USP CSIS"), (450000, "PM-USP CSIS"),
    (450001, "3% interest subvention"), (800000, "3% interest subvention"),
    (800001, "no PM-Vidyalaxmi interest subvention"),
])
def test_interest_help_at_the_income_boundaries(income, expected):
    assert expected in " ".join(el.income_lines(income))


def test_above_the_income_limit_the_loan_itself_is_still_available():
    lines = " ".join(el.income_lines(1200000))
    assert "collateral-free, guarantor-free loan" in lines


# ---------------------------------------------------------------------------- reading the question ----
@pytest.mark.parametrize("message, amount, income", [
    ("Can I get a ₹5 lakh education loan?", 500000, None),
    ("Can I apply for a ₹15 lakh loan?", 1500000, None),
    ("My family income is 6 lakh, can I get a 12 lakh loan?", 1200000, 600000),
    ("Can I get 15 lakh loan if my income is 3 lakhs", 1500000, 300000),
    ("SRU lo 5 lakshalu loan vastunda", 500000, None),
    ("5 లక్షలు లోన్ వస్తుందా", 500000, None),
    ("Need 10L loan, father salary 4.5 lakh", 1000000, 450000),
    ("EAPCET rank 120000, loan possible?", None, None),                 # a rank is not money
    ("call 8331003030 about loan", None, None),                          # a phone number is not money
])
def test_amount_and_income_are_read_from_the_message(message, amount, income):
    ask = el.read(message)
    assert (ask.amount, ask.income) == (amount, income)


@pytest.mark.parametrize("message", [
    "Can I get an education loan at SRU?", "Does SR University support PM-Vidyalaxmi?",
    "Can I get a ₹5 lakh education loan?", "Can I apply for a ₹15 lakh loan?", "Can I get a loan without collateral?",
    "Which banks provide education loans?", "Can I get a loan after receiving a university scholarship?",
    "Am I eligible for Telangana fee reimbursement?", "SRU lo education loan vastunda?", "PM Vidyalaxmi ki eligible aa?",
    "kya SRU me loan milega?", "లోన్ వస్తుందా", "क्या लोन मिलेगा", "शिक्षा ऋण के बारे में बताइए", "கல்வி கடன் கிடைக்குமா",
    "Government financial assistance", "TS ePASS scholarship for SRU?", "CSIS interest subsidy",
])
def test_loan_questions_are_recognised_in_every_language(message):
    assert el.is_loan_question(message)


@pytest.mark.parametrize("message", ["what is the fee", "eminent faculty", "bank near campus", "hostel rules",
                                     "placements for CSE", "how to reach the campus"])
def test_other_questions_are_not_loan_questions(message):
    assert not el.is_loan_question(message)


# ---------------------------------------------------------------- merit and management-quota admissions ----
def test_management_quota_is_told_pm_vidyalaxmi_does_not_apply_but_bank_loans_may():
    note = el.turn_note("I got a management quota seat, can I get a PM Vidyalaxmi loan?")
    assert "Management quota" in note and "not eligible" in note and "regular education loans" in note


def test_merit_admission_is_what_the_scheme_covers():
    note = el.turn_note("I got EAPCET rank 5000, can I get PM Vidyalaxmi loan?")
    assert "merit admission" in note and "Management quota" not in note


# ------------------------------------------------------------------------------ scholarship and fee ----
def test_loan_after_scholarship_uses_the_net_fee_and_the_calculators_figures():
    profile = {"last_fee": {"program": "B.Tech CSE", "scholarship_percent": 40,
                            "first_year_total_payable": "₹2,29,000", "full_course_total": "₹9,55,000"}}
    note = el.turn_note("Can I get a loan after my scholarship?", profile)
    assert "fee still payable after SRU's merit scholarship" in note
    assert "first-year payable ₹2,29,000" in note and "full course ₹9,55,000" in note
    assert "not the whole-course amount" in note and "not approved loan amounts" in note


def test_no_fee_figures_are_invented_when_none_were_calculated():
    assert "FEE ESTIMATE" not in el.turn_note("Can I get a loan after my scholarship?", {})


# ----------------------------------------------------------------------------- banks and partnerships ----
@pytest.mark.parametrize("message, bank", [("Does SBI give loan for SRU?", "State Bank of India"),
                                           ("PNB education loan for SR University", "Punjab National Bank"),
                                           ("HDFC loan for btech", "HDFC Bank")])
def test_a_named_bank_is_an_example_never_a_partner(message, bank):
    note = el.turn_note(message)
    assert bank in note and "no verified tie-up with it" in note and "never a partner" in note


# ------------------------------------------------------------------------------ state and central schemes ----
def test_telangana_fee_reimbursement_is_never_promised():
    note = el.turn_note("Am I eligible for Telangana fee reimbursement?")
    assert "telanganaepass.cgg.gov.in" in note and "NOT verified" in note and "Never promise it" in note
    gov = _fact(el.GOV_FACT)
    assert "has not been verified" in gov["statement"]
    assert "whether SR University seats are covered" in gov["metadata"]["needs_admin_confirmation"][0]


def test_government_assistance_question_gets_both_kinds_of_scheme():
    note = el.turn_note("Government financial assistance")
    assert "PM-USP CSIS" in note and "Telangana ePASS" in note


# ---------------------------------------------------------------------- multi-intent and the whole note ----
def test_a_multi_part_question_gets_every_part_and_nothing_promised():
    note = el.turn_note("My family income is 6 lakh, can I get a 12 lakh loan without collateral after my "
                        "scholarship? Which documents?")
    for part in ("₹12 lakh is above ₹7.5 lakh", "3% interest subvention", "no collateral and no guarantor",
                 "fee still payable", "Documents commonly asked"):
        assert part in note
    assert "never promise approval" in note and "never quote an interest rate" in note
    assert "Never ask for Aadhaar, PAN, bank statements, OTPs" in note
    assert "No counsellor, callback or campus visit offer unless the student asks" in note


def test_documents_go_to_the_bank_never_into_the_chat():
    assert "never this chat" in el.turn_note("Loan documents required")
    assert "never asks for Aadhaar, PAN, bank statements, passwords, OTPs" in HANDBOOK


def test_non_loan_turns_get_no_loan_note():
    assert el.turn_note("what is the hostel fee") is None


# ----------------------------------------------------------------------------- routing and suggestions ----
@pytest.mark.parametrize("message", ["Can I get an education loan at SRU?", "fees too high, loan possible?",
                                     "Loan documents required", "Am I eligible for Telangana fee reimbursement?"])
def test_loan_questions_reach_the_model_not_a_canned_reply(message):
    assert quick_facts.answer(message) is None


def test_loan_question_does_not_start_the_concession_steps_by_itself():
    # the agent skips the affordability flow for a loan question even when the words also sound like a budget worry
    assert affordability.is_affordability_query("fees too high, loan possible?")
    assert el.is_loan_question("fees too high, loan possible?")


def test_loan_suggestions_are_financial_never_counselling():
    chips = followups.suggest("Can I get an education loan at SRU?")
    assert followups.topic_of("Can I get an education loan at SRU?") == "loans"
    assert chips and all(el.is_loan_question(c) for c in chips)
    assert not any(re.search(r"counsell|visit|callback|apply for 2027", c, re.I) for c in chips)


def test_the_suggestion_just_asked_is_not_repeated():
    assert "Loan documents required" not in followups.suggest("Loan documents required")
    assert "Bank loan options" not in followups.suggest("Which banks give loans? SBI or HDFC?")


def test_loan_note_is_in_the_turn_notes_and_the_concession_hint_is_not():
    notes = response_builder._reply_brief("Can I get an education loan at SRU?", None)
    assert "EDUCATION LOAN / FINANCIAL ASSISTANCE QUESTION" in notes
    assert "get_special_concessions" not in notes


# -------------------------------------------------------------------------- the answer check ----
def test_scheme_limits_survive_the_fee_answer_check_in_a_fee_turn():
    fee = {"status": "ok", "scholarship_percent": 40, "first_year_total_payable": "₹2,29,000"}
    text, problems = answer_check.check("The credit guarantee covers loans up to ₹7.5 lakh.", fee_result=fee,
                                        said="CSE fee and can I get a loan?")
    assert "₹7,50,000" in text and not any("removed" in p for p in problems)


def test_an_invented_loan_amount_is_flagged():
    text, problems = answer_check.check("The processing fee is ₹12,345.", said="education loan details")
    assert any("unverified amounts" in p for p in problems)


# --------------------------------------------------------------------- end to end with a stand-in model ----
def _text(text):
    return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
        role="model", parts=[types.Part.from_text(text=text)]))])


class _Recorder:
    def __init__(self):
        self.prompts, self.requests = [], []
        self.aio = self.models = self

    async def generate_content(self, model, contents, config):
        self.requests.append(list(contents))
        self.prompts.append(str(config.system_instruction or ""))
        return _text("Yes, students at SR University can explore education loans.")

    async def generate_content_stream(self, model, contents, config):
        resp = await self.generate_content(model, contents, config)

        async def gen():
            yield resp
        return gen()


def _sent(client) -> str:
    out = list(client.prompts)
    for contents in client.requests:
        for c in contents:
            out += [getattr(p, "text", "") or "" for p in (getattr(c, "parts", None) or [])]
    return "\n".join(out)


@pytest.mark.parametrize("message", ["Can I get an education loan at SRU?", "fees too high, loan possible?",
                                     "SRU lo education loan vastunda?"])
async def test_a_loan_turn_reaches_the_model_with_the_note_and_the_loan_facts(message):
    from app.sru_agent.agent import run_agent
    client = _Recorder()
    events = [e async for e in run_agent(message, f"loan-{uuid.uuid4().hex[:10]}", None, client=client,
                                         source="typed")]
    sent = _sent(client)
    assert client.requests, "a loan question must reach the model"
    assert "EDUCATION LOAN / FINANCIAL ASSISTANCE QUESTION" in sent
    assert "PM-Vidyalaxmi" in sent and "no verified loan tie-up" in sent
    assert events[-1]["type"] == "done"
