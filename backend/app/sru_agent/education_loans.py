"""Education loans and financial assistance (docs/94, 12 Dec 2026).

The knowledge lives in verified_facts.json (``fact.finance.*``: scheme terms, the QHEI lists that include SR
University, source URLs and verification dates) and handbook page 18. This module only:

* recognises a loan / financial-assistance question in any supported language (``is_loan_question``);
* reads what the student gave: the loan amount, the family income, a management-quota admission, a bank's name;
* applies the scheme limits stored in the facts (no limit is written here) to say which provisions can apply;
* writes the turn note that tells the model what to answer, with the student's own fee figures when the
  conversation already worked them out.

It never decides or promises a loan: banks do. Amounts and limits come from the facts; the fee figures come from the
fee calculator's saved summary.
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
    """The scheme limits from the verified facts: credit guarantee, interest subvention and CSIS."""
    out: dict = {}
    for fid in (PM_FACT, GOV_FACT):
        f = _fact(fid)
        out.update(((f.metadata or {}).get("scheme_terms") or {}) if f else {})
    return out


def lakh(amount: int) -> str:
    """'₹7.5 lakh' (how the schemes state their limits); exact rupees when it is not a round figure."""
    if amount >= 100_000 and amount % 1_000 == 0:
        text = f"{amount / 100_000:.2f}".rstrip("0").rstrip(".")
        return f"₹{text} lakh"
    return fees.inr(amount)


def scheme_amounts() -> set[int]:
    """Every scheme limit in rupees (answer_check accepts them in a loan answer)."""
    return {int(v) for v in terms().values() if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 1_000}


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


def amount_lines(amount: int, t: dict | None = None) -> list[str]:
    """What the scheme limits mean for this loan amount (below, at or above the credit-guarantee limit)."""
    t = t or terms()
    cg, cg_pct = t.get("credit_guarantee_loan_limit"), t.get("credit_guarantee_percent")
    sub_loan = t.get("subvention_loan_limit")
    if not cg:
        return []
    a = lakh(amount)
    if amount < cg:
        out = [f"{a} is below {lakh(cg)}: a PM-Vidyalaxmi loan of this size is covered by the Government's "
               f"{cg_pct}% credit guarantee to the bank."]
    elif amount == cg:
        out = [f"{a} is exactly the {lakh(cg)} limit of the Government's {cg_pct}% credit guarantee to the bank."]
    else:
        out = [f"{a} is above {lakh(cg)}. {lakh(cg)} is NOT the maximum loan: the student can apply for the "
               f"amount needed; the {cg_pct}% credit guarantee covers loans up to {lakh(cg)}, and the bank assesses "
               f"the full amount."]
    if sub_loan and amount > sub_loan:
        out.append(f"The interest subvention applies to loans up to {lakh(sub_loan)}; the scheme rules and the bank "
                   f"decide how a larger loan is treated.")
    out.append("The guarantee protects the bank; the student still repays the whole loan. The bank decides the amount.")
    return out


def income_lines(income: int, t: dict | None = None) -> list[str]:
    """What the family income means for interest help (PM-USP CSIS and PM-Vidyalaxmi subvention)."""
    t = t or terms()
    csis, sub_inc = t.get("csis_income_limit"), t.get("subvention_income_limit")
    sub_pct, sub_loan = t.get("subvention_percent"), t.get("subvention_loan_limit")
    if not (csis and sub_inc):
        return []
    i = lakh(income)
    if income <= csis:
        return [f"Family income {i} is within {lakh(csis)}: the student may qualify for FULL interest subsidy during "
                f"the moratorium under PM-USP CSIS (loans up to {lakh(t.get('csis_loan_limit') or sub_loan)}, "
                f"approved technical/professional courses at NAAC-accredited institutions or NBA-accredited "
                f"programmes), if not getting another government scholarship or fee reimbursement. The bank and the "
                f"portal confirm."]
    if income <= sub_inc:
        return [f"Family income {i} is within {lakh(sub_inc)}: the student may qualify for PM-Vidyalaxmi's "
                f"{sub_pct}% interest subvention on loans up to {lakh(sub_loan)} during the moratorium, if not "
                f"getting another government scholarship, interest subvention or fee reimbursement (support is "
                f"limited each year and priority rules apply). It is above {lakh(csis)}, so not PM-USP CSIS."]
    return [f"Family income {i} is above {lakh(sub_inc)}: no PM-Vidyalaxmi interest subvention, but the student can "
            f"still apply for the collateral-free, guarantor-free loan (and the credit guarantee to the bank still "
            f"applies to loans up to {lakh(t.get('credit_guarantee_loan_limit') or 0)})."]


def _fee_lines(profile: dict | None) -> list[str]:
    """The student's own fee estimate from this chat (the fee calculator's saved summary), for loan sizing."""
    last = (profile or {}).get("last_fee") or {}
    if not isinstance(last, dict) or not last.get("first_year_total_payable"):
        return []
    parts = [f"programme {last.get('program')}" if last.get("program") else "",
             f"scholarship {last.get('scholarship_percent')}%" if last.get("scholarship_percent") else "",
             f"first-year payable {last.get('first_year_total_payable')}",
             f"hostel {last.get('hostel_per_year')} a year" if last.get("hostel_per_year") else "",
             f"full course {last.get('full_course_total')}" if last.get("full_course_total") else ""]
    return ["THIS STUDENT'S FEE ESTIMATE FROM THE CALCULATOR (use it, do not re-ask; a first-year amount is not the "
            "whole-course amount; these are fee estimates, not approved loan amounts): "
            + ", ".join(p for p in parts if p) + "."]


def _nirf_text() -> str:
    """'91st in NIRF 2025 Engineering', from the ranking fact (never written here)."""
    f = _fact("fact.rankings.nirf_engineering_2025")
    rank = (f.metadata or {}).get("nirf_engineering_rank") if f else None
    if not rank:
        return "in the NIRF Engineering rankings"
    suffix = "th" if 10 <= rank % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(rank % 10, "th")
    return f"{rank}{suffix} in NIRF 2025 Engineering"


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


def turn_note(message: str | None, profile: dict | None = None) -> str | None:
    """The note for a loan / financial-assistance turn: what to answer and the deterministic scheme checks."""
    if not is_loan_question(message):
        return None
    from .lingo.normalize import understood
    ask = read(understood(message or ""))
    t = terms()
    lines = [
        "EDUCATION LOAN / FINANCIAL ASSISTANCE QUESTION: answer what was asked, from VERIFIED FACTS FOR THIS QUESTION "
        "and the lines below, naturally and briefly (not the whole module). For a general 'can I get a loan?' answer: "
        "yes, students can explore education loans through government schemes, public and private banks; SR University "
        f"is ranked {_nirf_text()} (the Engineering category, never 'overall') and is an eligible "
        "institution under PM-Vidyalaxmi; 2-3 short bullets of PM-Vidyalaxmi benefits; the student can approach the "
        "nearest bank branch with the SRU admission letter and fee structure; then ONE question (e.g. how to apply).",
        "RULES: banks decide every loan, amount, interest rate and timeline: never promise approval, never quote an "
        "interest rate, processing fee or approval time. SR University has NO verified bank tie-up: a bank named is an "
        "example, never a partner. Rankings support the answer; they do not guarantee a loan. Never ask for Aadhaar, "
        "PAN, bank statements, OTPs, passwords or document uploads in this chat. No counsellor, callback or campus "
        "visit offer unless the student asks. Official portal: https://pmvidyalaxmi.co.in/",
    ]
    if ask.sru_eligibility or ask.banks:
        lines.append(_listing_line())
    if ask.amount:
        lines += amount_lines(ask.amount, t)
    if ask.income:
        lines += income_lines(ask.income, t)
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
        lines.append("A loan after a scholarship is sized on the fee still payable after SRU's merit scholarship and "
                     "concessions (SRU's own awards, not government scholarships); the bank decides the amount and "
                     "confirms how other benefits combine.")
    if ask.banks:
        lines.append(f"Bank asked about ({', '.join(ask.banks)}): the student can ask that bank's nearest branch; SR "
                     f"University has no verified tie-up with it; the bank sets its own rates and terms.")
    if ask.state_scheme:
        lines.append(f"Telangana ePASS (https://telanganaepass.cgg.gov.in/): post-matric scholarships and tuition fee "
                     "reimbursement for eligible SC, ST, BC, EBC, minority and differently abled students within the "
                     "income limits; depends on domicile, category, income, course and admission route (management "
                     "seats generally not eligible). Whether an SRU seat qualifies, and how much, is NOT verified: say "
                     "so and point to the Admissions Office ({config.ADMISSIONS_PHONE}) and the ePASS portal. Never promise it. "
                     "Other states: the student's own state scholarship portal.")
    if ask.central_scheme and not ask.income and t.get("csis_income_limit"):
        lines.append(f"PM-USP CSIS: full interest subsidy during the moratorium on loans up to "
                     f"{lakh(t.get('csis_loan_limit') or 0)} for family income up to "
                     f"{lakh(t['csis_income_limit'])}, approved technical/professional courses at NAAC-accredited "
                     f"institutions or NBA-accredited programmes; not with another scholarship or fee reimbursement.")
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
    ask = read(understood(message or ""))
    return [label for label, keep in _CHIPS if keep(ask)][:4]
