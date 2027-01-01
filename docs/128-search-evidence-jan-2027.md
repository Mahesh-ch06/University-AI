# Giving Gemini the right evidence

Date: 1 Jan 2027. Stage 2 of the audit of 1 Jan 2027 (findings SB-02, SB-03, SB-14, SB-15 and the search part of SB-08).

Before Gemini answers, the code looks for passages in the approved handbook, the stored FAQ and the uploaded documents. The
right passage was often found and then lost again on the way to the model. This page says what is different now.

## What changed

| Finding | Before | Now |
|---|---|---|
| SB-02 | A passage was cut to 550 letters. "M.Tech: 4 semesters, 8 semesters" arrived without the heading "Maximum Duration", or the needed row was missing. | A passage has up to 1,800 letters. If it is still longer, it is cut at whole lines. A table keeps its heading row and the rows that fit the question, with a note that it has more rows. |
| SB-03 | The keyword hits were mixed in twice and only three passages were used. Something found by meaning only, such as an uploaded document or an FAQ answer, had no place left. | The two searches are merged once. Copies of one passage count as one. A single question gets six passages, several questions up to eight. |
| SB-14 | Two passages with the same first 160 letters counted as one. Half of the hostel section was lost. | The whole text is compared. |
| SB-15 | In a question with two parts, a fee table could come in although nobody asked about fees. | The fee filter also checks the passages chosen for each part. |
| SB-08 (search) | Only the first three parts of a question were looked up in the index. | Every part that gets an answer is looked up (six at most). |

Not changed: the handbook text, the stored index (nothing was embedded again), the prompt, the fee calculator, the rule that
the mobile number comes before any fee, and the approved "Why choose SRU" answers.

## Stored FAQ answers that are left out

**Since 1 January 2027 these answers are deleted, not only left out: see docs/129.**

FAQ answers now reach the model much more often, so wrong ones matter more. Seven contradict newer approved material or state
something the university has not confirmed. `knowledge.still_valid()` leaves them out when they are found.

| FAQ answer | Why it is left out |
|---|---|
| Mess timings (breakfast 7:15 to 8:45 ...) | Handbook 04, 09 and 15: breakfast 7:30 to 8:30, lunch 12:00 to 2:00, snacks 5:00 to 6:00, dinner 7:30 to 8:30 |
| "Some programs require an entrance exam" | `fact.admissions.routes_and_entrance` |
| "I'll share the correct application fee" | The fee card lists no application fee for UG and PG |
| "The Astra School of Business is headed by Dr. Gurunadham Goli" | Handbook 12 and the faculty pages: the Dean is Prof. Damarla Ramesh Babu |
| "The cafeteria is open throughout the day" | Handbook: 8:30 AM to 6:00 PM |
| "Most cafeteria outlets accept UPI ..." | Payment methods are not confirmed (docs/123) |
| "... may also provide vegan ..." | Vegan food is not confirmed (docs/123) |

All other office holders in the FAQ agree with the handbook or the faculty pages, where those name them. One needs a word from the
university: the FAQ calls Dr. J. Ajayan Dean of PG Studies, the faculty pages call them Dean, Visiting Faculty and Professor of
Practice. That answer is deleted too (docs/129).

The list is `REPLACED_TEXT` in `knowledge.py`. A correction belongs in the handbook.

## Questions that never reached the search

* "Maximum duration for M.Tech?" was answered with the normal length (2 years). The regulations now answer it: 8 semesters.
* "How many faculty members does SRU have?" was read as a search for a person called "members". It now gives the number of
  profiles in the faculty directory.

## Two fee questions

"Is CSE costlier than ECE?" was answered before the mobile number was given. "Which fee is less, CSE or ECE?" got a long
comparison first, and the form named one course only. Both now show the number form first, and it names both courses.
"Compare CSE and ECE" and "Is CSE harder than ECE?" need no number, as before.

## Measurements

Is the text that answers the question among the passages the model gets?

| Questions | Before | After |
|---|---|---|
| Golden questions with a handbook source (78) | 63 | 72 |
| Stored FAQ questions (186) | 28 | 175 |
| Single rows of handbook tables (130) | 50 | 127 |

Nothing that was found before is missing now. The FAQ count was 181 before the answers above were left out.

How to read these figures:

* **They are about the evidence, not about Gemini's answers.** No real model was called.
* The meaning search ran with a small local model in place of `gemini-embedding-001`, on a copy of the index.
* The FAQ and table questions use the words of the source, so they show the best case. Students write differently.
* Six golden questions are still missing: four in Telugu or Hindi script (the local model cannot read them), the CGPA formula
  (it is found, but the check expects another spelling) and "Where is the placement cell?" (a short label in a long passage).

The passages for a golden question have about 5,200 letters now, 1,700 before; the longest measured are 9,500. Our own code needs
about 12 ms, 6 ms before. Gemini reads more text, so the first words can come a little later; that needs a check with the real
model. A question with five or six parts makes up to seven look-ups in the index, four before. They run at the same time.

## Settings and undo

| Setting | Now | Before |
|---|---|---|
| `AGENT_PASSAGE_CHARS` | 1800 | 550 |
| `AGENT_PASSAGES` | 6 | 3 |

Both can be set on the server without a code change. The merge, the left-out answers and the fee questions are undone by
reverting the commit. There is no migration and no new dependency.

## Tests

`backend/tests/test_search_evidence_stage2.py` covers the audit tests T03 to T08, T18 (search) and T25, the table excerpts, the
copies, the left-out answers, the settings and the fee questions. `test_search_fanout_is_bounded` now allows one search for the
whole question and one for each of six parts; it allowed four, which was finding SB-08.

## Also fixed here: a piece of a source mark was visible for a moment (1 January 2027)

Since docs/127, a live answer waits for the end of a sentence that has a figure. The digits inside an internal source mark
("[Pa3f1]") counted as a figure too. When the mark stood behind the full stop, the student saw "[Pa" until the final text replaced
it. In a check with a stand-in for Gemini this happened in 10 of 12 answers, and in none after the change. The final text was
always right. `citations.without_marks` now blanks the marks before `Checker.live_cut` looks for figures.
