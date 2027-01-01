# Checking the numbers in an answer

Date: 1 Jan 2027. Stage 1 of the audit of 1 Jan 2027 (findings SB-01, SB-06 and SB-11).

Gemini writes the answer. Before a student sees it, the code compares its numbers with the official data. Three kinds of
wrong numbers still got through, and one kind of right number was changed. This page says what is checked now.

## What changed

| Finding | Before | Now |
|---|---|---|
| SB-01 | A student with a 20% scholarship asked "What if I get 90%?". The right answer, 25%, was changed to 20%. | The marks in the sentence are looked up in the official slab table. A right percentage stays, a wrong one is corrected. "You get a 25% scholarship" is still corrected to the student's own 20%. |
| SB-06 | "SRU is ranked 45th" or "the highest package is 65 LPA" passed when the sentence had no source id. | Ranks, packages, counts and dates are looked up in the sources of this answer, then in the approved material. Only the sentence without support goes. |
| SB-11 | "B.Tech ECE costs ₹2,10,000" passed, because ₹2,10,000 is on the fee card (for B.Des). "Fee difference between CSE and ECE" could show one course only. | An amount must belong to the course it is written beside. A question that compares courses gets the calculator's price of each one before the answer is written. |

Not changed: the fee calculator, the fee data, the slabs, the rule that the mobile number comes before any fee, and the
approved "Why choose SRU" answers.

## How it works

`answer_check.check()` still runs first and compares every rupee amount with the fee engine. New beside it:

1. **`fee_statements.scholarships()`**: percentages. If the board is not known, the state board and the CBSE slab both count
   as right.
2. **`fee_statements.course_prices()`**: prices beside a course name, in sentences, lists and tables. A wrong one is
   replaced by the fee card's tuition. Hostel and bus totals count only when the talk is about them.
3. **`fee_statements.courses_compared()` and `comparison()`**: "Is ECE cheaper than CSE?", "bba and bca fees". The prices
   and the difference go into the prompt as *PRICES OF THE COURSES THEY COMPARE* and count as a source of the answer. If
   Gemini does not answer, the student gets these prices in one sentence. Without a mobile number the form comes first, as
   before. "ECE kanna CSE fee ekkuva na" is such a comparison too; it was read as a worry about the cost.
4. **`typed_figures.check()`**: ranks, packages and stipends, counts from 20 up beside a known noun (patents, startups,
   clubs ...), day-and-month dates and founding years. The approved material is the handbook, the verified facts, the
   ranking tables, the placement data and the university FAQ. It is read once at start-up (about a second).

If a wrong rank was what the student asked for, SRU's official results in that ranking take its place. "About", "around",
"over" and "+" allow a rounded figure.

**Live text.** While an answer is being written, a figure is held back until its sentence is complete and checked, so no
number appears and then disappears. The end of such a sentence can come a moment later than before.

## Limits

- A package said of the wrong branch, or a NIRF band said of the wrong category, is not found if the figure itself is in
  the sources.
- Counts under 20 and counts beside other nouns are not checked.
- Numbers written as words ("forty-fifth") are not checked.
- A figure worked out from two others (160 + 16 credits, double an offer) is accepted only as described in docs/132.

## Tests

- `backend/tests/test_answer_numbers_stage1.py` (audit tests T01, T02, T13, T14, T15 and T22, and the cases that failed).
- 1,330 recorded Gemini answers to 500 made-up questions: no answer with right figures was changed. With one figure
  changed on purpose, 393 of 396 were found (dates 5 of 5, counts 38 of 38, packages 57 of 57, ranks 293 of 296).
- 1,105 handbook and fact texts: none was marked wrong.

These answers were recorded earlier. Nothing was sent to Gemini for this work.

## Switch and undo

- `AGENT_CHECK_FIGURES=false` switches off part 4 and the live waiting for it. Parts 1 to 3 have no switch.
- To undo everything, revert the change. There is no database change and no new package.
- `PROMPT_VERSION` is `2027-01-01.1`, so stored answers made with the earlier prompt are not reused.
