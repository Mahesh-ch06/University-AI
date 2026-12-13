# Education loans and financial assistance (v4.21.0-beta.1)

## Why

Students asked "is there any loan facility with Canara Bank?", "PM Vidyalaxmi ki eligible aa?", "can I get a 15 lakh
loan?". Before this change loans were answered "not on the fee card", or the model offered a callback. The owner's
brief ("SRU Buddy — Education Loan & Financial Assistance Module Update") asked for PM-Vidyalaxmi, bank and
government-scheme answers from verified sources, with regression tests, and no production deploy before validation.

## Owner's rule: no loan figures (13 Dec 2026)

The owner sent a sample answer and ruled: **a loan answer never states a loan amount, a loan limit, an income limit
or an interest rate** ("up to ₹7.5 lakh", "up to ₹10 lakh", "up to ₹5 lakh"), even when the student asks for one or
names one. The bank and the PM-Vidyalaxmi portal give the figures. Two facts are stated: SR University's **91st rank
in NIRF 2025 (Engineering)** and the scheme's **75% government-backed credit guarantee to lenders**.

A general "can I get a loan?" answer follows the owner's outline, in the model's own words and the student's
language:

1. Students joining SR University can explore education loans through central government schemes, nationalised
   banks, private banks and other financial institutions.
2. SR University secured the 91st rank in NIRF 2025 (Engineering) and is listed as an eligible institution under the
   PM-Vidyalaxmi Scheme.
3. PM-Vidyalaxmi in 2-3 bullets: collateral-free and guarantor-free loans for eligible students; 75% credit guarantee
   to lenders; apply through the PM-Vidyalaxmi portal.
4. Bank loans: the nearest SBI, PNB, Union Bank, Canara Bank, HDFC, ICICI, Axis Bank or other branch, with the SR
   University admission letter and fee structure.
5. One line on other financial assistance, then one short question.

A specific question (documents, one bank, eligibility, management quota, a state scheme) gets that answer only.

## Where it lives

| Piece | File |
|---|---|
| Facts (statements without figures, sources, verification dates, `answer_policy`) | `knowledge_base/verified_facts.json`: `fact.finance.pm_vidyalaxmi`, `fact.finance.bank_loan_options`, `fact.finance.government_assistance`, `fact.finance.loan_documents` |
| Handbook (both indexes) | `backend/data/handbook/18_education_loans_pm_vidyalaxmi.md`, registered in `ingest_handbook_docs.py` |
| Understanding and turn note | `app/sru_agent/education_loans.py`: `is_loan_question` (English, Roman Telugu/Hindi, native scripts via the lingo gloss), `read` (amount, income, quota, merit, scholarship, documents, how to apply, state/central scheme, collateral, bank names), `turn_note`, `chips` |
| Wiring | `response_builder._loan_note` (turn notes), `followups` (loan chips, topic "loans"), `agent` (a loan question skips the affordability/concession steps), `quick_facts` (no canned loan reply) |
| Guard | `answer_check._drop_loan_figures`: on a loan turn, removes each sentence or list line that states a ₹/Rs amount, an "N lakh/crore" figure or an interest percentage, unless the amount is from this turn's fee calculation or a fee-card head. A figure the student typed is removed too ("with a ₹6 lakh income you qualify" is limit talk). The answer is never emptied. |
| Prompt | `prompts/system.md`: banks are examples, never partners; never promise a loan or state any loan amount, loan limit, income limit or interest rate |

The turn note adds, only when asked: the eligible-institution evidence (SBI list verified; PNB list of 2 Dec 2026 as
reported by SR University; "listing is not a loan approval"); "the bank decides how much it lends" for a named
amount; "help with interest depends on family income and other conditions, checked by the portal and the bank" for a
named income; management quota (not eligible under PM-Vidyalaxmi, regular bank loans may be); merit; loan after a
scholarship (on the fee still payable, no rupee amounts restated); named bank (no verified tie-up); Telangana ePASS
(never promised; SRU seat coverage not verified); PM-USP CSIS; documents (to the bank or portal, never the chat);
how to apply.

## Honesty and privacy rules

- Banks decide every loan, amount, rate and timeline: never promise approval.
- SR University has **no verified bank tie-up**. A bank named is an example. The Canara Bank ATM on campus is a
  facility, not a tie-up.
- Telangana fee reimbursement for SRU seats is **not verified**: never promised; the Admissions Office and the ePASS
  portal confirm.
- SRU Buddy never asks for Aadhaar, PAN, bank statements, OTPs, PINs, bank login details or document uploads.
- No counsellor, callback or campus-visit offer on a loan turn unless the student asks.

## Sources (checked 12 Dec 2026)

- PIB, Cabinet approval of PM-Vidyalaxmi, 6 Nov 2024 (PRID 2071134).
- PM-Vidyalaxmi portal: https://pmvidyalaxmi.co.in/
- State Bank of India's PM-Vidyalaxmi eligible-institution (QHEI) list, Oct 2026 (SR University, AISHE U-1318).
- NIRF 2025 (Engineering: 91st).
- myScheme: PM-USP Central Sector Interest Subsidy.
- Telangana ePASS: https://telanganaepass.cgg.gov.in/

## Tests

`backend/tests/test_education_loans_module.py`: knowledge without figures; institutional eligibility; Engineering
rank never "overall"; the owner's outline; amounts below, equal to and above ₹7.5 lakh get the same note with no
figure; incomes at the old boundaries get the same note with no bracket; reading amount and income (ranks and phone
numbers are not money); recognition in English, Roman Telugu/Hindi, Telugu, Hindi and Tamil; merit vs management
quota; loan after a scholarship; named banks not partners; state and central schemes; multi-intent; documents;
routing to the model; chips; the answer check removing ₹7.5 lakh / 8 lakh / 3% interest / Rs 10,00,000 from the owner's
sample while keeping the rank and the 75% line; student-typed figures removed; fee figures kept in a fee-and-loan turn;
an end-to-end turn with a stand-in model. Also `test_chat_audit_dec12_2026.py` and `test_v4151_quick_facts.py`.

## Needs management confirmation

- Punjab National Bank's eligible-institution list of 2 Dec 2026 (a copy for the record).
- Whether SR University seats are covered by Telangana fee reimbursement.
- Which letters SR University issues for a loan (admission letter, fee structure, bonafide) and how quickly.
- Any bank partnership (none is verified).
