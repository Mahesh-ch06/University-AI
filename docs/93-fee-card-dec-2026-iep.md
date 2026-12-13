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

## Programmes offered (exactly the fee card)

- `backend/app/sru_agent/programme_catalogue.py` reads which programmes SRU offers from the fee card data
  (`fee_policy_2027_28.json`): `offered()` names the card programme(s) a question is about, `not_on_card()` names a
  programme that is NOT on the card (M.Sc Physics, MBBS, pharmacy, law, B.Tech IT, B.Arch, ...) with the closest card
  programmes as alternatives, and `model_note()` gives the model the same check.
- `quick_facts`: "Do you have agriculture / B.Des / fashion design / data science?" answers **Yes** with the card's
  programme or specialisation and its duration; a programme not on the card is answered plainly as not on the card,
  with the closest programmes that are; a fee or seat question for it adds the Admissions Office number. A
  specialisation the card doesn't list under a branch ("EEE robotics") is corrected ("Mechanical lists Robotics and
  Automation"). Clubs, labs and facilities ("is there a robotics club?") are not answered as programmes.
- The old fixed "not offered" list (`_NOT_OFFERED`) and the hand-written programme lists in `responses.py`,
  `card_service.py`, `prompts/system.md` and `prompts/rag.md` were replaced by lists built from the card (handbook 06
  section 8; handbook 10 section 2 now points there). M.Sc Physics/Chemistry/Statistics, M.A. English and B.Tech CSE
  with Gaming or Precision Agriculture are not on the card and are no longer named as offered.
- B.Des: the card prints "B.Des. (Design) Interior Design, Fashion Design", so the fee data names it
  "B.Des (Interior Design, Fashion Design)" and both are treated as its specialisations.
- Agent route (`agent.py`): a plain "do you have X?" about a card programme now gets this deterministic answer even
  when the programme name matched (before, "is agriculture available?" went to the model, which said no). A facility
  question that names a degree ("is there a library for MBA?", "wifi in the B.Tech block") is not treated as a
  programme question, and a subject the card doesn't list under a programme ("M.Tech network security") is answered
  with the card's specialisations and the Admissions Office number, never with "yes". "B.Tech programmes offered"
  (the welcome chip) keeps the B.Tech overview.
- Programme overviews (`responses.py`: all programmes, AI/robotics/quantum programmes) are built from the card's
  programme names, so they change when the fee data changes.
- Tests: `backend/tests/test_programme_availability_dec2026.py`.

## JEE Main rank offers and special offers

- The card's offers are in `special_scholarships` (fee policy): Chancellor's Merit Scholarship (100% merit
  scholarship on tuition fee only, JEE Main rank in the top 1,000), QS Ranking Merit Scholarship (a free laptop worth
  ₹85,000, JEE Main rank in the top 20,000) and the Early Admission Special Gift (first 300 students who complete
  their admissions on campus, presented by the Area Director).
- A JEE Main RANK is read as `jee_rank` (`fee_intake.read_jee_rank`), never as an EAPCET rank or a JEE percentile;
  `fees.calculate_fee(..., jee_rank=)` applies 100% to tuition only for a top-1,000 rank (undergraduate only) and
  returns `jee_rank_offers` with flags (checked against the rank card; whether both offers combine is confirmed by
  Admissions). The merit slabs still use the JEE Main percentile or marks.
- `quick_facts`: "free laptop?", "Chancellor's scholarship?", "gift for early admission?" and "any special offers?"
  are answered in the card's words; the gift answer says the card doesn't name the gift. "Can I get two concessions?"
  quotes the card's rule (UG and MBA: at most two, the second within the 40% band; other PG: one).
- A yes/no question ("will SRU give me a free laptop?") starts "Yes, for students who qualify.", because every
  offer has a condition (a JEE Main rank, or being among the first 300 admissions).
- Golden set: `unk-free-laptop` was an "unanswerable" item (no laptop offer existed in November). The 12 Dec 2026
  card prints the QS Ranking Merit Scholarship, so it is now a factual item (category `scholarships`, source handbook
  08: laptop, ₹85,000, JEE Main rank in the top 20,000). The golden set now has 11 unanswerable items.
- Tests: `backend/tests/test_jee_rank_and_special_offers_dec2026.py`.

## Rankings

The card's ranking strip is in the fee policy (`rankings`), handbook 08 and the verified facts: THE World University
Rankings 2027, 7th among private universities in India (801-1000 band); QS World University Rankings: Asia 2027, 19th
among private universities in India (701-710 band); NIRF 2025, 91st in the Engineering category and the 101-150 band in
the University category; ICAR, first private university in Telangana and Andhra Pradesh to achieve ICAR accreditation
for both College and Program. The NIRF University band was added to `fact.rankings.nirf_engineering_2025`, the
"why SRU" answer and the strengths card.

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

Handbook pages 01, 05, 06, 08, 09, 10, 11, 12, 14, 17 and 18 changed, so the committed index was rebuilt with
`python scripts/rebuild_handbook_index.py` (docs/71) and `chroma.sqlite3` + `handbook.sha256` committed.

## Live check after the deploy (13 Dec 2026): hostel fees said "couldn't verify"

The production check on a442efc found the hostel-fee answer correct (₹1,20,000 to ₹1,60,000 a year, ₹5,000
registration, from the hostel fee card) but followed by "I couldn't verify this in SR University's official sources"
in English and in Telugu. The model had put a handbook passage id after the sentence, and the support check
(`citations.supports`, docs/59 finding 8) found the three amounts in no window of six neighbouring lines: handbook 08
lists them in two short tables (room fees, then one-time charges), and each table's header and `|---|` rows used up
the window. With no supported sentence, the agent added the note.

Fixed in `citations.py` and `response_builder.py`:

- a table's `|---|` rows are not lines, and up to eight neighbouring lines are read together, so a claim over two short
  neighbouring tables is supported; an amount that is in neither table is still caught;
- this turn's fee cards (`calculate_fee`, `fee_breakdown`, `fee_plan`, `fee_summary`, `special_concessions`) and the
  fee tool results are sources marked `tool`: they have no id the model can cite, so when the passage the model named
  does not support a sentence, a fee card or tool result with the same amounts does, and the source shown is
  "SR University Fee Card 2027-28". A wrong amount is not on the card and still gets the note; other cards (a campus
  tour) are never a source for amounts.

Tests: `backend/tests/test_citations.py` (two tables, the card backing up a mis-tagged sentence, a wrong amount, and the
agent turn for "What is the hostel fee per year?").

## Needs management confirmation

- Meals included in the hostel fee (the card does not say).
- Ph.D. fee and application fee: not on the card, so not quoted.
- The early-bird application advert text (₹550 / ₹1,100), off by default.
- Which programmes the ₹30,000 specialisation fee applies to (the calculator applies it to B.Tech CSE only).
- Payment schedule of bus, hostel and concessions (the calculator places them in Semester 1).
- What the Early Admission Special Gift is; whether the Chancellor's Merit Scholarship is renewed every year (and how
  the yearly increase applies to it); whether the laptop and the Chancellor's scholarship are given together; whether
  the rank limits use the JEE Main CRL rank; whether they apply to the IEP.
- "BBA / B.Sc. in Hospitality and Event Management": the data reads it as plain BBA and B.Sc. Hospitality at the same
  fee; confirm whether the BBA is BBA in Hospitality.
- Ph.D.: not on the card; answered as offered from the handbook, fee not quoted.
- Programmes listed before but not on this card (M.Sc Physics, M.A. English, B.Tech CSE Gaming / Precision
  Agriculture): confirm they are discontinued for 2027-28.
- NAAC grade: some older texts say NAAC 'A'; the NAAC answer asks students to confirm with Admissions.
