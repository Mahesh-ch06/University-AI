# The lighter and the standard model compared

Date: 1 Jan 2027. Audit finding SB-13: "compare light and standard model, and minimal and higher reasoning, on the same golden
questions. Change only where answers get clearly better."

**Result: no change of model and no higher reasoning.** The wrong answers came from our own checks, not from the model. Those
checks are corrected here.

## How it was measured

`evals/compare_models.py` asks every question once with each setting in the same run. The reading step is shared, so only the
model that writes the answer differs. The answers were read and graded without the name of the setting; the key was opened
afterwards. The automatic score finds missing facts only, so it was not used for the decision.

## First run: 76 questions, four settings

| Setting | Real faults (read by hand) | Automatic score | Half of the answers within |
|---|---|---|---|
| Light, minimal reasoning | 4 | 68 of 76 | 0.8 s |
| Light, low reasoning | 5 | 64 of 76 | 1.6 s |
| Standard, minimal reasoning | 1 | 71 of 76 | 1.7 s |
| Standard, low reasoning | 1 | 70 of 76 | 1.8 s |

The four faults of the light model looked like a reason to switch. Each one was traced:

| Question | What the student saw | Cause |
|---|---|---|
| Late to the hostel a second and third time | The ₹500 fine was missing | The fee rule hid fines (docs/133) |
| Credits of a B.Tech with honours | "hasn’t confirmed the current student count" | The source check removed 176 (160 + 16), and the gap text was chosen from the words "how many ... student" |
| Later drives with an offer of 5 LPA | 10 LPA was cut out | The package check did not know the rule "double the current offer" |
| Hot water at 10 in the morning | "hasn’t confirmed whether there is hot water" | The source check took "10:00 AM" for an invented time |

The standard model writes longer answers that repeat the source, so these checks hit it less often.

Low reasoning brought no better answer with either model.

## Second run: 21 questions, light and standard

18 new questions apply one rule to a given time or mark ("Is 73% attendance enough?", "Is there hot water at 8 in the
evening?"), plus the three above. One fault in 42 answers: hot water at 10, before the correction below.

After the corrections the same 21 questions were asked again. All 42 answers had the right facts.

| Setting | Automatic score | Half of the answers within | Words |
|---|---|---|---|
| Light | 20 of 21 | 1.3 s | 30 |
| Standard | 21 of 21 | 2.5 s | 47 |

The point the light model lost: it forbade loud music at 10:30 PM without naming the silence hours. Two other remarks:

* "Udayam 6 gantalaki hostel lo hot water vastunda?" got an English answer from the light model. Buddy had read the question as
  English, because these words were missing from its Telugu word list. That is corrected too.
* The standard model added that headphones are allowed. The handbook does not say that.

## What is corrected

* **Worked-out figures** (`citations.worked_out`): a sum is accepted when this turn's passages give both figures and one of them
  is "N additional ... credits". Double an offer is accepted when the student named the offer and the passages give that rule.
* **The time asked about** (`citations.spoken_times`, `at_that_time`): "10 in the morning" and "raat 9 baje" count as the student's
  own time. A yes or no about that time must fit the hours in the source: "not available at 10:00 AM" stays, "available at
  10:00 AM" is removed.
* **Weekdays and weekends**: "Saturday" is supported by a line about weekends, and a list item keeps the topic of the heading
  above it. The roll-call time on a Saturday was removed before.
* **Telugu in English letters** (`lingo/detect.py`): everyday words for times and for "may I" (udayam, sayantram, gantalaki,
  varaku, vastunda, vellocha ...). Of 2,386 recorded questions and answers two are read differently, and both are Telugu. A
  reply in the wrong language is then translated by the check that was already there.
* **Student count text** (`guidance.py`): "How many credits does a student have" is no longer a question about the number of
  students. "How many CSE students do you have?" still is.
* The golden question about special concessions expected 20; the fee card and the handbook say 15.

## Corrected in the review before the release

The rule about times was tried with every hour from 5 AM to 10 PM for six services, asked in words and in figures, and answered
with yes and with no (1,552 answers). The first version kept a wrong "the gym is open at 5:00 AM" ("gym" was too short a word to
be compared) and still removed a right "the library is not open at 5:00 AM". Both are corrected: all 776 wrong answers are
removed and all 776 right ones stay. The version before this page kept 366 of the wrong ones. Two extras ("16 additional
credits" and "20 additional credits") are no longer added up to a total.

When a line gives different hours for different days, only the hours of the day in the answer count: "the library is open at 7 PM
on Sunday" is removed when the weekend hours end at 5 PM.

## Limits

* A line such as "Library: Monday to Friday 8 to 8; Saturday and Sunday 9 to 5" does not name the library again in its second
  half. A wrong yes about Sunday is removed when the hour was asked in words, but not when it was typed as "6:00 PM", as before.
* "The bus is not running on Monday" passes although the source says "Monday to Saturday": "bus" is too short a word for the
  comparison of days. That was so before.

* Each question was asked once per setting and run. Small differences between settings are not proof.
* A yes or no is compared with the hours only when the sentence is plain. With "only", "until", "after" or "late" in it, the check
  gives no verdict and the sentence is treated as before.
* Library hours and the attendance rule are answered by code. The hours are right, but "Is it open at 9 PM?" gets the list of
  hours and no plain yes or no.
* A wrong sum still passes if the figure stands elsewhere in the sources (docs/127).

## Run it again

GitHub Actions, "Live eval": `compare-models` (all questions, four settings, about 40 minutes) or `compare-cases` (21 questions, two
settings, about 8 minutes). Nothing in the settings, the database, the API or the stored index has changed. To undo: revert the
commits of this page.
