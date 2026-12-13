# Fee card of 12 Dec 2026, hostel fees and the IEP brochure (v4.21.0-beta.1)

## Why

The Admissions Office sent the official 2027-28 fee card (`FEE_CARD_ADMISSIONS_12_12_26.pdf`, "Official Tuition Fee
Structure & Merit Scholarship, Academic Year 2027-28") and the 2026 brochure for the International Engineering
Programme (`SRU_IEP_NEW_2026.pdf`). The fee card replaces the earlier fee circular. The owner asked for every fee
figure to follow it (hostel included), for old fee data and old answers to be removed, and for the IEP to be added.

## One source, as before

`backend/app/sru_agent/fee_policy_2027_28.json` is still the only place a fee amount is written. It now names the
fee card (`policy_id: sru-fee-card-2027-28-dec-2026`, `source_date: 2026-12-12`). Generated from it:

- `frontend/src/data/feeConfig.json` and `feeCases.json`, plus handbook pages 08 and 09:
  `python scripts/export_fee_config.py`
- `frontend/e2e/fixtures/engine-btech-cse-92.json`: `python scripts/export_e2e_fee_fixture.py` (hostel list now
  includes the AC 2-sharing room)

## What changed on the fee card

| Item | Earlier circular | Fee card of 12 Dec 2026 |
|---|---|---|
| Merit slabs and UG/PG tuition | as listed | unchanged, except M.Sc.: ₹1,00,000 → **₹1,50,000** a year |
| Examination fee | ₹5,000 once (Year 1) | **₹2,500 every semester** |
| Enrolment fee | ₹5,000 (Year 1, Sem 1) | unchanged |
| Other academic / university charges | ₹15,000 a year | unchanged (label only) |
| Application form fee | ₹1,100 | **not on the card: removed** everywhere (engine, calculator, cards, API types) |
| Specialisation fee | ₹30,000 a year from Year 2 | unchanged |
| Transportation (bus) | ₹30,000 a year | unchanged; "varies depending on distance" |
| Hostel | not on the circular (handbook figures, "pending confirmation") | **official**, boys and girls alike: Non-AC 4-sharing ₹1,20,000; Non-AC 3 ₹1,30,000; AC 4 ₹1,35,000; AC 3 ₹1,45,000; **AC 2-sharing ₹1,60,000 (new)**; may rise up to ₹10,000 a year |
| Hostel one-time charges | electricity deposit only | registration ₹5,000; electricity deposit ₹5,000 (Non-AC) / ₹10,000 (AC); refundable caution deposit ₹5,000 |
| Special concessions | 20 categories (₹10,000 to ₹50,000); 2 at most below 40% merit with a ₹1,44,000 combined cap, 1 at 40% | **15 categories**: ₹50,000 (lost both parents, international sports, children of SRU staff), ₹20,000 (50%+ disability), ₹15,000 (the other 11). UG and MBA: at most 2, the second only while merit + both concessions stay within 40% of standard tuition; other PG: 1 |
| Special scholarships | none | Chancellor's Merit Scholarship (100% tuition, JEE Main top 1,000), QS Ranking Merit Scholarship (laptop worth ₹85,000, JEE Main top 20,000), Early Admission Special Gift (first 300 on-campus admissions) |
| Terms | 2 lines | 5 lines (scholarship applies to the standard fee; lateral entry gets the same structure, scholarship and concessions) |

Programme names were updated to the card's wording (for example "B.Sc. (Hons.) Agriculture (ICAR-accredited)",
"B.Tech International Engineering Programme (IEP): CSE / ECE", the longer MBA and M.Tech lists).

Worked check (B.Tech CSE, 92%, no hostel): Semester 1 ₹1,41,500 (tuition ₹1,19,000 + enrolment ₹5,000 + other
charges ₹15,000 + examination ₹2,500), Semester 2 ₹1,21,500, first year ₹2,63,000. B.Tech CSE standard fee:
Semester 1 ₹1,92,500, Semester 2 ₹1,72,500, full course ₹14,99,000.

## Engine and answer changes

- `fees.py` / `fee_plan.py` / `fee_journey.py`: the examination fee is charged every semester
  (`schedule.exam_fee_every_semester`); the AC 2-sharing room (`ac_2`) is a hostel choice everywhere (tool enum,
  `HOSTEL_CHOICES`, chips, frontend modal); hostel one-time charges are added in Year 1, Semester 1; concessions use
  the new amounts and the 40% band rule; a typed concession name ("Only girl child from Telangana") is recognised as
  the answer to the concession step (`agent._names_a_concession`).
- Hostel answers (`quick_facts`, `card_service`, `fee_flow`) quote the card's room prices. "Meals included" comes from
  the student-life handbook, not the card: listed for management confirmation.
- `affordability.py`: Semester 2 is labelled "tuition + examination fee" (it is no longer tuition only).
- Chip caps raised from 6 to 7 where the hostel step offers five rooms + "No hostel" + "Show fee".
- `dialogue._broad_program`: availability words are stripped only when a programme was named (fixes "B.Tech
  programmes offered" being read as a branch question after the agriculture fix).
- Golden item `adm-appfee` now expects "no application fee on the card".
- `memory.ANSWER_CACHE_VERSION` is now `4.21.0`, so no answer cached under the old fee card (or a loan answer with
  figures) is served again after the deploy.

## Old data removed

Application-fee lines in `Cards.tsx`, `FeePlanCards.tsx`, `ScholarshipCalculatorModal.tsx`, `feeCalculator.ts` and
`api.ts`; "fee circular" wording; the old hostel figures; the ₹1,44,000 cap; the old concession labels. About 77 tests
that asserted the old card's figures were updated to the new card (each now reads the expected value from the card).
The early-bird application advert's default text (₹550 / ₹1,100) is still in `Cards.tsx`, off by default, and listed
for management confirmation.

## IEP brochure

- Handbook page `17_international_engineering_programme_iep_2026.md` (registered in `ingest_handbook_docs.py`) and
  `fact.international.iep`: start B.Tech at SRU and finish in the USA, CSE or ECE, 3+1 or 2+2; partners named in the
  brochure (UMass Lowell, University of Missouri, University of Central Missouri, Saint Louis University, University
  of New Haven); the brochure's own claims attributed as such; tuition at SRU from the fee card (₹3,40,000 a year,
  +₹10,000 a year).
- Not in the brochure, so answered as "could not be verified": US fees and living costs, visa, English tests, transfer
  CGPA, credit transfer, seat numbers.
- Tests: `backend/tests/test_iep_brochure_2026.py`.

## Re-index

Handbook pages 08, 09, 17 and 18 changed, so the committed index was rebuilt with
`python scripts/rebuild_handbook_index.py` (docs/71) and `chroma.sqlite3` + `handbook.sha256` committed.

## Needs management confirmation

- Meals included in the hostel fee (the card does not say).
- Ph.D. fee and application fee: not on the card, so not quoted.
- The early-bird application advert text (₹550 / ₹1,100), off by default.
- Which programmes the ₹30,000 specialisation fee applies to (the calculator applies it to B.Tech CSE only).
- Payment schedule of bus, hostel and concessions (the calculator places them in Semester 1).
