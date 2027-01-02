# Attendance: one rule, and only when asked (2 January 2027)

The university's answer of 2 January 2027: the Condonation Board can excuse 10% and nothing more, and Buddy must not bring up
attendance unless the student asks about it.

## The rule

- At least **75% attendance** in each course.
- For a genuine reason, the Condonation Board can excuse up to **10%**, so **65%** is the lowest it can accept, with proof and a fee.
  It is the same for every school. The old wording "10% to 25%" (pages 02 and 07) and the separate line for Agriculture are deleted.
- Placement training (CRT) keeps its own rule of 90%. "Is 73% attendance enough for placements?" is no longer answered with the 75% rule.

## Only when asked

| Before | Now |
|---|---|
| Exam, grading, CGPA and credit answers ended with "Would you like to know how much attendance you need as well?" | No such question. An "ok" after it used to bring the whole rule |
| "What is the exam pattern?" added "Just keep your attendance up…" | Only the exam pattern |
| "Why is SRU bad?" named the 75% rule as a drawback | Only what the ranking does not tell |
| The long answer on evaluation listed the rule and offered a button for it | Neither |
| The model named attendance by itself: as one of the academic rules, as a reason not to join | `prompt.ATTENDANCE_RULE` goes to the model with the handbook passages and every search result (prompt version 2027-01-02.1). It is not in the permanent instructions, which have a size limit; `prompts/system.md` v2.7 |

## When it is asked in Telugu or Hindi

"attendance entha kavali?" and "kitni attendance chahiye?" were answered with a request for the mobile number: "entha" and "kitni" alone
count as asking a price. Attendance, credits, CGPA, SGPA and backlogs are now on the list of words that are not about money
(`details_forms._NOT_MONEY`). Course, hostel and bus prices still need the number.

"What is an R grade?" still says that it is given for too little attendance: that is its meaning.

## Checks

`tests/test_attendance_only_when_asked_jan2027.py`; real-model questions in `evals/student_questions.txt` ("attendance not asked").
