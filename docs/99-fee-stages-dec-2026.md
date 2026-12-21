# Fee stages: the student's fee step by step (14 Dec 2026)

The owner's brief: the full fee breakdown on a phone was too much at once, and parents found it confusing. The fee is
now shown in three short steps. Each step is one card; the chips under it open the next.

| Stage | Card `type` | Shows | Chips |
|---|---|---|---|
| 1 | `fee_tuition` | The programme (and specialisation), the academic year, the **Semester 1 tuition** as the large figure (38px; 36px in a very narrow chat), the standard tuition struck through only when a scholarship is applied, "✓ Merit scholarship included" (only when applied), "Other mandatory charges are additional.", "Subject to university verification." No totals, breakdowns, percentages, savings or banners. | View payment schedule · My scholarship details · Check additional eligibility (only while special concessions are not explored) |
| 2 | `fee_schedule` | Semester 1 and Semester 2 tiles (side by side; stacked in a narrow chat) and the first-year total, "Includes applicable mandatory university charges" (and the hostel when chosen). | View complete fee breakdown · Education loan assistance |
| 3 | `fee_summary` | The existing complete fee card (v4.11.0). Since 15 Dec 2026 its headline is **Semester 1** and **Semester 2** side by side, with the first-year total (Semester 1 + Semester 2) under them: the owner asked that the two semesters are never shown added up as one amount "payable now". The answer and the share text follow the same order. | Unchanged |

## One calculator snapshot

All three cards are made from one `fee_journey.evaluate()` result: every stage card carries the whole snapshot plus
`stage`. Nothing is recalculated in the frontend and the model does no arithmetic. `snapshot_id` is a hash of the
numbers (not of the stage), so:

- the chat marks an earlier fee card "Outdated estimate" only when the numbers changed, not when the student opens
  stage 2 of the same estimate (`frontend/src/utils/messageActions.ts`, `isFeeOutdated`);
- replying to a stage 1 card is not told that "a newer estimate exists" because stage 2 of the same snapshot followed
  it (`backend/app/services/message_actions.py`, `reply_context`).

## Which stage opens

| The student | Stage |
|---|---|
| finishes the fee evaluation (marks, concessions, proof, hostel, optional day-scholar transport preference) or taps "Show my final fee" | 1 |
| asks for the payment schedule, instalments, a semester-wise split, or the **total** ("what is my total fee?", "how much in total?") | 2 |
| asks for the complete breakdown, a fee chart or "all the charges" | 3 |
| asked for a fee chart before the details were known (the chart is shown once they are) | 3 |
| asked for the lowest fee (the lowest-fee agent compares rooms, which only the breakdown shows) | 3 |
| changes a pricing detail after the fee (marks, hostel, programme) | the stage last shown, with the new numbers |

In the guided CSE example, a final score of 850/1000 in Telangana Intermediate MPC earns a 25% merit scholarship.
The assessment and first card show ~~₹1,70,000~~ **₹1,27,500** for Semester 1. A score of 580/1000 gives
**₹1,70,000** with no strike. Enrolment, university, examination, hostel and transport charges are excluded
from the first figure. An unapproved concession leaves that figure unchanged.

Plain course prices use the same tuition card with a standalone standard quote. The saved scholarship journey
remains available. Explicit annual tuition and fee structure requests keep their full figures.

## "My scholarship details"

A short explanation a parent can follow, every figure from the same snapshot: why the student gets it (the slab of the
fee card for the marks given; an estimate until the final marksheet when the marks are projected), what it reduces
(tuition per semester from the standard to the reduced amount, and how much less in the first year), what stays the
same (enrolment, examination and other university charges are paid in full), that it is checked at admission, and the
fee card's own term for later years: "Tuition fees are subject to an annual increase, irrespective of the scholarship
awarded." A pending special consideration is mentioned as pending.

## Decisions (defaults; the owner can change them)

- The special concession stays in **Semester 1** (`schedule.concession_semester: 1` in the fee data), and a
  **pending** concession is never deducted: it is noted on stages 1 and 2 as pending verification.
- The tiles are labelled "Semester 1" and "Semester 2" (no dates).
- Hostel charges fall in Semester 1 (`hostel_semester: 1`).
- An **estimated** scholarship (projected marks) is not deducted at stage 1; the card says it is an estimate until the
  final marksheet. Marks are projected only when the student is still in 1st or 2nd year. "12th 92%" or "my 12th
  marks are 92%" names which marks these are and no longer moves a student who chose "Completed Intermediate" back
  to 2nd year (`fee_intake.parse_details`). "I'm in 12th", "studying 12th", "2nd year" and "expected" still mean the
  marks are projected. The release journey found this: such a student was shown the standard tuition with the
  scholarship "not deducted".
- "The scholarship continues every year" is marked in the fee data as an unconfirmed assumption, so it is **not**
  said. The fee card's own term on annual increases is used instead.
- The fee stages follow the mobile-number rule (`docs/85`): without the mobile number no fee card is shown, and every
  stage card counts as a fee card for that lock (`details_forms.is_fee_card`).

## Files

- Backend: `backend/app/sru_agent/fee_journey.py` (`final`, `stage_card`, `snapshot_id`, `scholarship_details`, the
  stage questions), `response_builder.py` and `agent.py` (the new types are fee cards), `services/message_actions.py`.
- Frontend: `FeeTuitionCard` and `FeeScheduleCard` in `frontend/src/components/FeePlanCards.tsx` (+ CSS), the switch
  in `Cards.tsx`, `FEE_CARD_TYPES` and `isFeeOutdated` in `frontend/src/utils/messageActions.ts`.
- Tests: `backend/tests/test_fee_stages_dec2026.py`, `backend/tests/fee_stage_cards.py` (older fee tests accept any
  stage card, as all carry the same numbers), `frontend/e2e/fee-stages.spec.ts` (320, 390 and 1280 px, light and
  dark; `FEE_STAGE_SHOTS=<dir>` saves screenshots), `frontend/e2e/release/journey.spec.ts` (the real backend:
  stage 1, then the schedule, then the full breakdown, the hostel, sharing and reopening).

**20 Dec 2026:** Bus preference is collected only for day scholars after their hostel choice. The bus fee is unconfirmed and is never included in the tuition, schedule, breakdown or share total. See [the conversation and mobile fee regression plan](110-conversation-no-loops-mobile-fees-dec-2026.md).
