# 125. Ph.D. admissions, fellowships and the PhD office (29 Dec 2026)

SR University sent the text of its Ph.D. page, the two application forms and the phone numbers for Ph.D. questions, and asked
that the admissions helpline is not given for them.

| Question about | Contact |
|---|---|
| The Ph.D. | PhD office, 9618027788 |
| A post-doctoral fellowship (PDF) | PDF office, 8008826673 |
| Everything else | as before (admissions helpline 833 100 3030) |

## Where the facts are

`knowledge_base/verified_facts.json`: `fact.phd.programme`, `fact.phd.fellowships`, `fact.phd.fees`, `fact.phd.contacts`,
`fact.phd.research`. A new amount, link or number is changed there. What the Ph.D. regulations say (coursework, thesis,
plagiarism) stays in handbook 03. The fee amounts are only in the facts file, because every price waits for a mobile number.

| Fellowship | For whom | Form |
|---|---|---|
| Regular, ₹40,000 a month | all full-time applicants, also in CSE & AI | https://sraap.in/phd/student_login.php |
| Chancellor's, ₹1,00,000 a month | only full-time in CSE & AI, with strong coding skills and good knowledge of AI/ML applications | https://sraap.in/cphd/student_login.php |

## How a question is answered

1. `phd.read` finds which part of the Ph.D. is asked (18 parts such as eligibility, fees, fellowship, test, syllabus, seats), in English
   and in Telugu or Hindi, also in Roman letters. It also reads full-time or part-time, the fellowship, the subject and the marks.
2. When every word is understood, the checked answer is sent. When the question has something more in it, the model words the
   answer from the same facts (`prompts/phd_reply_v1.md`), and `phd.faults` refuses figures, links and offices that the facts
   don't have. Then, and when the model is not available, the checked answer is sent.
3. Short follow-ups stay with the Ph.D.: "fees", "how to apply", "Mathematics", "contact number". "For PhD" after "Is there an
   entrance test?" repeats that question for the Ph.D.
4. Questions about the library, thesis, coursework, hostel, placements and the like take the usual path, with these facts beside
   the handbook (`phd.note`).
5. `phd.own_office` is the last check on every reply: a Ph.D. answer never leaves with the admissions helpline. This also holds when
   the question didn't say "Ph.D." ("Is my stipend taxable?"). A reply about several offices keeps them all.
6. "What if I don't get that one?" is asked again with its subject ("PhD fellowships: ..."), and "What about part time?" repeats the
   question before it. "Can I do a part-time Ph.D.?" is a question of its own.

From the Ph.D. regulations Buddy also gives, only when asked: the fellowship runs for 3 years, and the scholar gives 8 hours a week of teaching or
laboratory assistance. The page of 29 Dec 2026 doesn't repeat this, so the answer names the regulations and the PhD office. Not known and never guessed:
whether the fellowship is taxable and on which day it is paid.

The duration is always 3–4 years, as on the Ph.D. page; the 6 years in the regulations are only the limit.

**Fee and fellowship.** The Ph.D. fee opens the mobile number form like any other fee. A fellowship is paid *to* the scholar, so
its amount is public. `fee_access.withhold` gets the two amounts as `paid`, so they stay in every language while a fee is cut.

**PDF.** "PDF office" or "apply for PDF" is the post-doctoral fellowship; "syllabus pdf" is a file.

## What was removed

The earlier assistantship amounts (₹50,000 for IIT/NIT/IIIT graduates, ₹25,000 with free hostel and meals), the general
admission portal as the Ph.D. form, and "the Ph.D. fee is confirmed by the Admissions Office" are gone from the handbook
(01, 03, 06, 08), `22_academic_pathways.md`, the prompts and the code.

## What Buddy says it doesn't know

The last date and test dates, the number of seats, the list of documents, and the subject lists of the schools other than Computer
Science & AI were not in the text. Buddy says so and gives the PhD office's number.

## To confirm with SR University

- **Work experience.** The page lists "minimum of 3 years of full-time work experience" next to the master's degree, without saying
  who needs it. Buddy says exactly that and names the PhD office.
- **Patents and publications.** The page says 400+ patents and 3,700+ publications. The approved figures elsewhere are higher (2,700+
  patents filed, 159 granted, 9,300+ papers), so the Ph.D. page's two figures are not shown.
- **Fellowship conditions.** Handbook 03 still has the conditions of the regulations (three years, eight hours of teaching a week, monthly
  report). They were not in the new text.

## A subject the information does not name

The information names four subjects (CSE, AI, Mathematics, Statistics) and only the number of programmes in the other schools. For "PhD in robotics" or
"PhD in law" Buddy names the five schools and sends the student to the PhD office (`phd._topic`). A model reply that says such a subject is offered or
"covered" by a school is not shown; the checked answer is sent instead (`phd.faults`).

A Ph.D. answer that leaves a detail open never offers a call from admissions: the PhD office answers it (`agent.py`, before `counsellor_updates.offer_for`).

## Real Gemini

`evals/student_questions.py --phd` (GitHub: Actions, Live eval, `students-phd`) asks 32 questions about the Ph.D. in English, Telugu and Hindi
and prints every answer. The flag `wrong_office` marks an answer with the admissions helpline. The first run (29 Dec 2026) showed one such answer, a
duration of "3 to 6 years", a date question answered without its second half, and one Telugu question answered in English. All four have tests now.

Tests: `tests/test_phd_admissions_dec2026.py`. A question that names a B.Tech or other fee and the Ph.D. fee together gets the
first fee; the Ph.D. fee is then a second question.
