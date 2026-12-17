"""Education loans and financial assistance (docs/94, 12-13 Dec 2026).

The knowledge lives in verified_facts.json (``fact.finance.*``: what each scheme offers, the eligible-institution
lists that include SR University, source URLs and verification dates) and handbook page 18. This module only:

* recognises a loan / financial-assistance question in any supported language (``is_loan_question``);
* reads what the student gave: a loan amount, the family income, a management-quota admission, a bank's name;
* writes the turn note that tells the model what to answer, shaped by what was asked.

Owner's rule (13 Dec 2026): a loan answer never states a loan amount, a loan limit, an income limit or an interest
rate ("up to ₹7.5 lakh", "up to ₹10 lakh"...), even when the student names one: the bank and the PM-Vidyalaxmi portal
give the figures. Only the recognition (NIRF 2025 Engineering rank) and the 75% credit guarantee to lenders are
stated. answer_check removes any other loan figure. It never decides or promises a loan: banks do.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import config, fact_service, fees

PM_FACT = "fact.finance.pm_vidyalaxmi"
BANK_FACT = "fact.finance.bank_loan_options"
GOV_FACT = "fact.finance.government_assistance"
DOCS_FACT = "fact.finance.loan_documents"

# "loan", "bank tie-up", "PM Vidya Laxmi", "collateral", "fee reimbursement", "ePASS", "CSIS", "interest subsidy".
# Native scripts are read through the lingo gloss ("లోన్ వస్తుందా" -> "... (loan)"), so this stays ASCII.
_LOAN_ASK = re.compile(
    r"\b(?:loans?|bank\s+(?:loans?|tie[\s-]*ups?|finance)|tie[\s-]*ups?\s+with\s+(?:a\s+|any\s+)?banks?|"
    r"vidh?ya\s*la(?:x|k[sh]{0,2})mi|qhei|collateral|guarantor|interest\s+(?:subvention|subsidy)|emi|"
    r"fee\s+reimburse\w*|reimbursement|e[\s-]?pass|csis|pm[\s-]?usp|karz[a]?|"
    r"(?:government|govt\.?|state|central)\s+(?:financial\s+)?(?:assistance|aid|help|schemes?|scholarships?)|"
    r"financial\s+assistance)\b",
    re.IGNORECASE,
)

# One money figure: "₹5 lakh", "5 lakhs", "7.5 lac", "10L", "15,00,000", "Rs 500000", "1 crore", "5 లక్షలు", "5 लाख".
_MONEY = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d+(?:[.,]\d+)*)\s*"
    r"(lakhs?|lacs?|lakshalu|laksh\w*|lk|l\b|cr(?:ore)?s?\b|k\b|thousand|లక్ష\w*|लाख|కోట్ల\w*|करोड़)?",
    re.IGNORECASE,
)
# Not "annual" or "per year": "the annual fee is 3.65 lakh" is a fee, not an income.
_INCOME_WORD = re.compile(r"income|salary|salaries|earn\w*|aadayam|adayam|aamdani|kamai|ఆదాయం|आय\b|आमदनी|कमाई|"
                          r"family\s+(?:makes|gets)", re.IGNORECASE)
_NOT_MONEY_BEFORE = re.compile(r"(?:rank|marks?|score|pin|phone|mobile|number|no\.?)\W{0,3}$", re.IGNORECASE)
_LOAN_WORD = re.compile(r"loan|borrow|finance|need|require|amount|sanction|apply|get|(?<!\w)ఋణ|लोन|ऋण|లోన్",
                        re.IGNORECASE)
_MANAGEMENT = re.compile(r"\b(?:management\s+(?:quota|seat)|nri\s+quota|b[\s-]*category|category[\s-]*b|"
                         r"spot\s+admission|donation\s+seat)\b", re.IGNORECASE)
_MERIT = re.compile(r"\b(?:eapcet|eamcet|jee|merit|convener|counsell?ing\s+seat|entrance\s+(?:rank|exam))\b", re.I)
_SCHOLARSHIP = re.compile(r"\b(?:scholarship|concession|waiver|after\s+(?:the\s+)?discount)\w*", re.IGNORECASE)
_DOCUMENTS = re.compile(r"\b(?:documents?|papers?|certificates?|proofs?|kya\s+chahiye|enti\s+kavali)\b", re.I)
_HOW_TO = re.compile(r"\b(?:how\s+(?:to|do\s+i|can\s+i)\s+(?:apply|get|avail)|process|procedure|steps|"
                     r"ela\s+apply|kaise\s+apply)\b", re.IGNORECASE)
_STATE = re.compile(r"\b(?:fee\s+reimburse\w*|reimbursement|e[\s-]?pass|telangana|state\s+(?:govt|government)|"
                    r"post[\s-]?matric|sc\b|st\b|bc\b|ebc\b|minority|caste)\b", re.IGNORECASE)
_CENTRAL = re.compile(r"\b(?:csis|pm[\s-]?usp|central\s+(?:govt|government|scheme|sector)|interest\s+subsidy)\b",
                      re.IGNORECASE)
_GOV_GENERAL = re.compile(r"\b(?:government|govt\.?|sarkari|financial\s+(?:assistance|aid))\b", re.IGNORECASE)
_COLLATERAL = re.compile(r"\b(?:collateral|guarantor|security|surety|mortgage|without\s+(?:any\s+)?property)\b", re.I)
_ELIGIBLE_SRU = re.compile(r"\b(?:sru|sr\s+university|this\s+(?:university|college)|eligible|support|listed|"
                           r"qhei|accept\w*|approved)\b", re.IGNORECASE)
_BANKS = {
    "State Bank of India": r"\bsbi\b|state\s+bank",
    "Punjab National Bank": r"\bpnb\b|punjab\s+national",
    "Union Bank of India": r"union\s+bank",
    "Canara Bank": r"canara",
    "Bank of Baroda": r"\bbob\b|bank\s+of\s+baroda|baroda",
    "Indian Bank": r"\bindian\s+bank\b",
    "Indian Overseas Bank": r"\biob\b|indian\s+overseas",
    "Central Bank of India": r"central\s+bank",
    "HDFC Bank": r"\bhdfc\b",
    "ICICI Bank": r"\bicici\b",
    "Axis Bank": r"\baxis\b",
}


def is_loan_question(message: str | None) -> bool:
    """A loan or financial-assistance question, in English, Roman Telugu/Hindi or a native script."""
    from .lingo.normalize import understood
    return bool(_LOAN_ASK.search(understood(message or "")))


def _fact(fact_id: str):
    if not fact_service._facts_registry:
        fact_service._load_facts()
    return fact_service.get_fact(fact_id)


def terms() -> dict:
    """The scheme terms stored with the facts (the credit-guarantee percentage; no loan or income limits)."""
    out: dict = {}
    for fid in (PM_FACT, GOV_FACT):
        f = _fact(fid)
        out.update(((f.metadata or {}).get("scheme_terms") or {}) if f else {})
    return out


def _rupees(number: str, unit: str | None) -> int | None:
    try:
        value = float(number.replace(",", ""))
    except ValueError:
        return None
    u = (unit or "").lower()
    if u.startswith(("lakh", "lac", "laksh", "lk", "లక్ష", "लाख")) or u == "l":
        value *= 100_000
    elif u.startswith(("cr", "కోట్ల", "करोड़")):
        value *= 10_000_000
    elif u in ("k", "thousand"):
        value *= 1_000
    return int(round(value)) if value >= 1_000 else None


@dataclass
class LoanAsk:
    """What a financial-assistance question contains."""
    amount: int | None = None            # the loan amount asked about, in rupees
    income: int | None = None            # annual family income, in rupees
    management_quota: bool = False
    merit: bool = False
    after_scholarship: bool = False
    documents: bool = False
    how_to_apply: bool = False
    state_scheme: bool = False
    central_scheme: bool = False
    collateral: bool = False
    sru_eligibility: bool = False
    pm_vidyalaxmi: bool = False
    banks: list[str] = field(default_factory=list)


def _nearest(rx: re.Pattern, text: str, m: re.Match, before: int = 40, after: int = 25) -> int:
    """Characters between the money figure `m` and the nearest match of `rx` around it (10,000 when none)."""
    lo, hi = max(0, m.start() - before), min(len(text), m.end() + after)
    best = 10_000
    for h in rx.finditer(text, lo, hi):
        if h.end() <= m.start():
            best = min(best, m.start() - h.end())
        elif h.start() >= m.end():
            best = min(best, h.start() - m.end())
    return best


def read(message: str | None) -> LoanAsk:
    """Read the loan amount, family income and sub-questions from one message."""
    text = message or ""
    ask = LoanAsk()
    for m in _MONEY.finditer(text):
        digits = m.group(1).replace(",", "").split(".")[0]
        has_sign = bool(re.match(r"\s*(?:₹|rs|inr)", m.group(0), re.I))
        if not m.group(2) and not has_sign and not (6 <= len(digits) <= 9):
            continue                       # "2 years", "12th", "95%", "2027-28" and phone numbers are not money
        if not m.group(2) and not has_sign and _NOT_MONEY_BEFORE.search(text[:m.start()]):
            continue                       # "EAPCET rank 120000" is a rank
        amount = _rupees(m.group(1), m.group(2))
        if not amount:
            continue
        # the nearer word decides: "a 15 lakh loan if my income is 6 lakh" -> loan 15 lakh, income 6 lakh
        if _nearest(_INCOME_WORD, text, m) <= _nearest(_LOAN_WORD, text, m):
            ask.income = ask.income or amount
        else:
            ask.amount = ask.amount or amount
    ask.management_quota = bool(_MANAGEMENT.search(text))
    ask.merit = bool(_MERIT.search(text))
    ask.after_scholarship = bool(_SCHOLARSHIP.search(text))
    ask.documents = bool(_DOCUMENTS.search(text))
    ask.how_to_apply = bool(_HOW_TO.search(text))
    ask.state_scheme = bool(_STATE.search(text))
    ask.central_scheme = bool(_CENTRAL.search(text))
    ask.collateral = bool(_COLLATERAL.search(text))
    ask.sru_eligibility = bool(_ELIGIBLE_SRU.search(text)) or bool(re.search(r"vidh?ya\s*la", text, re.I))
    ask.pm_vidyalaxmi = bool(re.search(r"vidh?ya\s*la|qhei", text, re.IGNORECASE))
    if _GOV_GENERAL.search(text):            # "government financial assistance": both kinds of scheme
        ask.state_scheme = ask.central_scheme = True
    ask.banks = [name for name, rx in _BANKS.items() if re.search(rx, text, re.IGNORECASE)]
    return ask


AMOUNT_LINE = ("The student named a loan amount: do NOT confirm, compare or repeat any loan figure or scheme limit. "
               "Say the bank decides how much it lends, from the SR University admission letter, the official fee "
               "structure and its own assessment; the student applies for the amount actually needed (PM-Vidyalaxmi "
               "portal or a bank branch). The credit guarantee protects the bank; the student repays the whole loan.")
INCOME_LINE = ("The student gave a family income: do NOT quote income limits or say which bracket it falls in. Say help "
               "with interest (PM-Vidyalaxmi interest subvention, PM-USP CSIS interest subsidy) depends on family income "
               "and other conditions, checked by the PM-Vidyalaxmi portal and the bank; the collateral-free, "
               "guarantor-free loan itself is not limited to low incomes.")


def _fee_lines(profile: dict | None) -> list[str]:
    """The student already has a fee estimate in this chat: the loan is requested on that fee (no figures repeated)."""
    last = (profile or {}).get("last_fee") or {}
    if not isinstance(last, dict) or not last.get("first_year_total_payable"):
        return []
    return ["This student already has a fee estimate in this chat (fee calculator): if useful, say the loan request is "
            "based on that fee (after SRU's scholarship and concessions) and the official fee structure, and that the "
            "first-year fee is not the whole-programme fee. Do not restate rupee amounts in a loan answer."]


def _nirf_text() -> str:
    """'91st rank in NIRF 2025 (Engineering)', from the ranking fact (never written here)."""
    f = _fact("fact.rankings.nirf_engineering_2025")
    rank = (f.metadata or {}).get("nirf_engineering_rank") if f else None
    if not rank:
        return "a rank in the NIRF Engineering rankings"
    suffix = "th" if 10 <= rank % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
    return f"{rank}{suffix} rank in NIRF 2025 (Engineering)"


def _listing_line() -> str:
    f = _fact(PM_FACT)
    rows = ((f.metadata or {}).get("qhei_listings") or []) if f else []
    verified = [r["bank"] for r in rows if r.get("status") == "verified"]
    reported = [f"{r['bank']} ({r.get('published')})" for r in rows if r.get("status") == "university_reported"]
    line = (f"SR University (AISHE U-1318) is in the PM-Vidyalaxmi eligible-institution lists published by "
            f"{', '.join(verified)}")
    if reported:
        line += f"; SR University reports it is also in the list of {', '.join(reported)}"
    return line + ". Listing makes a student eligible to apply; it is not a loan approval."


def reimbursement_only(message: str | None) -> bool:
    """Separate reimbursement eligibility from borrowing. A combined question keeps both."""
    from .lingo.normalize import understood
    text = understood(message or "")
    return bool(re.search(r"\b(?:reimburs\w*|e[ -]?pass)\b", text, re.I) and not re.search(
        r"\b(?:loans?|borrow\w*|bank\w*|emi|csis|vidh?ya\s*la\w*|interest|collateral)\b", text, re.I))


def reimbursement_guidance(message: str) -> str:
    fact = _fact(GOV_FACT)
    portal = re.search(r"https://telanganaepass[.]cgg[.]gov[.]in/", fact.statement) if fact else None
    pieces = ["I can't confirm that this SRU seat qualifies for government fee reimbursement."]
    if portal and fact.verification_status == "verified" and fact_service._is_active(fact) and ("telangana" in message.lower()
            or not re.search(r"\bandhra|\bap\b", message, re.I)):
        pieces.append(f"For Telangana, check the current ePASS rules at {portal.group()}")
    if re.search(r"\bandhra|\bap\b", message, re.I):
        pieces.append("For Andhra Pradesh, check the current state scholarship portal separately.")
    pieces.append("Check the course, admission route, domicile, category and income criteria before counting on it.")
    return "\n\n".join(pieces)


def turn_note(message: str | None, profile: dict | None = None) -> str | None:
    """The note for a loan / financial-assistance turn: what to answer, shaped by what was asked."""
    if not is_loan_question(message):
        return None
    from .lingo.normalize import understood
    if reimbursement_only(message):
        return ("STATE FEE REIMBURSEMENT ONLY. SRU seat coverage is NOT verified. Never promise it. "
                "Focus on this scheme. Do not redirect to borrowing. Do not collect documents, category or "
                "income in chat. If needed, ask only which state or route applies, unless already known. "
                + reimbursement_guidance(message))
    ask = read(understood(message or ""))
    guarantee = terms().get("credit_guarantee_percent")
    guarantee_bit = f"{guarantee}% government-backed credit guarantee to lenders; " if guarantee else ""
    lines = [
        "EDUCATION LOAN / FINANCIAL ASSISTANCE QUESTION: answer what was asked, from VERIFIED FACTS FOR THIS QUESTION "
        "and the lines below, naturally and briefly (not the whole module), in the student's language. For a general "
        "'can I get a loan?' question, follow this outline in your own words: students joining SR University can "
        "explore education loans through central government schemes, nationalised banks, private banks and other "
        f"financial institutions; ALWAYS include this sentence in the body (not only in a note): SR University secured "
        f"the {_nirf_text()} (the Engineering category, never 'overall') and is listed as an eligible institution "
        "under the PM-Vidyalaxmi Scheme; PM-Vidyalaxmi in 2-3 short "
        f"bullets (collateral-free and guarantor-free education loans for eligible students; {guarantee_bit}apply "
        "through the PM-Vidyalaxmi portal); bank loans: approach the nearest SBI, PNB, Union Bank, Canara Bank, HDFC, "
        "ICICI, Axis Bank or other bank branch with the SR University admission letter and fee structure; one line on "
        "other financial assistance; then ONE short question about what they want next. A specific question "
        "(documents, a bank, eligibility, management quota, a state scheme) gets that answer only.",
        "RULES: NEVER state a loan amount, a loan limit, an income limit or an interest rate (no 'up to ₹... lakh', no "
        "'loans up to ...'), even when the student asks for one or names one: the bank and the PM-Vidyalaxmi portal "
        "give them. Banks decide every loan, amount, rate and timeline: never promise approval. SR University has NO "
        "verified bank tie-up: a bank named is an example, never a partner. The ranking supports the answer; it does "
        "not guarantee a loan. Never ask for Aadhaar, PAN, bank statements, OTPs, passwords or document uploads in "
        "this chat. No counsellor, callback or campus visit offer unless the student asks. Official portal: "
        "https://pmvidyalaxmi.co.in/",
    ]
    if ask.sru_eligibility or ask.banks:
        lines.append(_listing_line())
    if ask.amount:
        lines.append(AMOUNT_LINE)
    if ask.income:
        lines.append(INCOME_LINE)
    if ask.collateral:
        lines.append("PM-Vidyalaxmi loans need no collateral and no guarantor for eligible (merit) admissions; for any "
                     "other loan the bank sets the security it needs.")
    if ask.management_quota:
        lines.append("Management quota: PM-Vidyalaxmi is for admissions on merit, and banks state management-quota "
                     "admissions are not eligible under it. The student can still ask banks about their regular "
                     "education loans, on the bank's own terms.")
    elif ask.merit:
        lines.append("A merit admission (entrance rank or merit list) is what PM-Vidyalaxmi covers; the bank verifies it.")
    if ask.after_scholarship:
        lines.append("A loan after a scholarship is requested on the fee still payable after SRU's merit scholarship and "
                     "concessions (SRU's own awards, not government scholarships); the bank decides the amount and "
                     "confirms how other benefits combine.")
    if ask.banks:
        lines.append(f"Bank asked about ({', '.join(ask.banks)}): the student can ask that bank's nearest branch; SR "
                     f"University has no verified tie-up with it; the bank sets its own amount, rates and terms.")
    if ask.state_scheme:
        lines.append(f"Telangana ePASS (https://telanganaepass.cgg.gov.in/): post-matric scholarships and tuition fee "
                     "reimbursement for eligible SC, ST, BC, EBC, minority and differently abled students within the "
                     "government's income limits (do not quote them); depends on domicile, category, income, course and "
                     "admission route (management seats generally not eligible). Whether an SRU seat qualifies is NOT "
                     f"verified: say so and point to the Admissions Office ({config.ADMISSIONS_PHONE}) and the ePASS "
                     "portal. Never promise it. Other states: the student's own state scholarship portal.")
    if ask.central_scheme:
        lines.append("PM-USP CSIS: full interest subsidy during the moratorium for eligible students from lower-income "
                     "families on approved technical/professional courses at NAAC-accredited institutions or "
                     "NBA-accredited programmes; not with another scholarship or fee reimbursement (no limits quoted).")
    if ask.documents:
        lines.append("Documents commonly asked (each bank/scheme decides): admission or offer letter, official fee "
                     "structure, marksheets, identity and address proof, parent/co-applicant documents where needed, "
                     "income certificate where a scheme needs one. They go to the bank or portal, never this chat.")
    if ask.how_to_apply:
        lines.append("How to apply: 1) get the SRU admission/offer letter and fee structure; 2) register and apply on "
                     "pmvidyalaxmi.co.in (or at a bank branch), choosing SR University and the course; 3) the bank "
                     "checks and decides; interest subvention, if eligible, is applied for on the same portal.")
    lines += _fee_lines(profile)
    return "\n".join(lines)


# Short labels: a chip sharing most words with the question is dropped as a repeat (followups._overlaps), so
# none of them leans on "education loan". Each one is still a loan question when tapped.
_CHIPS = [
    ("Check PM-Vidyalaxmi eligibility", lambda a: not a.pm_vidyalaxmi),
    ("Loan application steps", lambda a: not a.how_to_apply),
    ("Bank loan options", lambda a: not a.banks),
    ("Loan documents required", lambda a: not a.documents),
    ("Loan after a scholarship", lambda a: not a.after_scholarship),
    ("Government financial assistance", lambda a: not (a.state_scheme or a.central_scheme)),
]


def chips(message: str | None) -> list[str]:
    """Follow-up chips for a loan turn: the next useful financial questions, never the one just asked."""
    from .lingo.normalize import understood
    if reimbursement_only(message):
        return []
    ask = read(understood(message or ""))
    return [label for label, keep in _CHIPS if keep(ask)][:4]
