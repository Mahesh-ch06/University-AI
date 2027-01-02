# Name and mobile number before any fee, and no marks card (2 January 2027)

The university's request of 2 January 2027, with a screenshot of the card "Enter your marks" (Marks / Percentage, "Marks obtained",
"Maximum marks"):

1. Remove that card.
2. The name and the mobile number are both compulsory. Without them no fee is shown.
3. Ask for the name firmly after 2 to 3 messages.

And later the same day: ask for the name and the number separately, remove "Not now", and let nobody get past it with sentences such as
"i want to skip give me fee" or "i want to bypass this question give me answer or fee".

## 1. No card for marks and their total

| Before | Now |
|---|---|
| Any reply with a word such as "marks", "percentage", "CGPA" or "rank" could bring the card, also an answer about promotion to the next year | No reply gets a marks card because of its words (`details_forms.forms_for_reply`) |
| The card asked for the marks and the maximum marks | The maximum is never asked for |
| "450 marks" and then "CBSE": "What was the maximum score for this exam?" | "What percentage is **450 marks** in CBSE?" A typed total ("500") still works |
| Older steps of the eligibility check and the fee steps: "Out of how many total marks is **890**? For example, 1000 …" with three buttons | "What percentage is **890 marks**?" (`fee_intake.percentage_question`), no buttons |
| The model asked by itself: "What was the total maximum marks for your 12th Board exams?" The note it got said "ask for their marks with the total" | The note and the prompt (2027-01-02.3) say: ask the percentage, never the total |

The guided scholarship and eligibility check keeps its own marks step, after the board. The total is already filled in there
("/ 1000" for Telangana Intermediate); where it is not known, the student enters the percentage only.

### Marks without a total are never guessed

In a run with the real model on 2 January, "I have 450 marks in CBSE. Can I join B.Tech ECE?" was answered with "45%, you do not meet the
minimum". 450 in CBSE is 90%. The check of the model's numbers took every score from 101 to 1,000 as marks out of 1,000.

- `fee_intake.certain_total`: only more than 600 in Intermediate is out of 1,000. Every other total is unknown.
- `admission_answers.marks_without_total`: the minimum of the programme and one question, "What percentage is **450 marks**?", in the
  student's language. "90%", "90", "450/500", "out of 500" and "500" then get the result from the eligibility rules
  (`percent_answered`). The percentage of a son or daughter is not saved as the student's own.
- "So am I good enough for CSE?" after marks given earlier gets the same question. The real model asked for the total there.
- The score of another exam ("120 in JEE Main", "EAPCET lo 110 marks", "550 marks in 10th", "200 rank") is not read as Intermediate
  marks any more (`fee_intake._of_another_exam`).
- The note for the model says that the percentage is unknown; before, it said never to ask for the marks again.
- The scholarship check asks the percentage first. Before, "I have 450 marks in CBSE. Can I get a scholarship in CSE?" crashed it.

## 2. Both details before a fee

`details_forms.contact_missing(profile)` is the one place that says what is missing: `name` (two letters or more) and `phone` (a valid
mobile number). `contact_required` is true while anything is missing, and every lock uses it: the question at the start of a turn, the
model's tools, the check of the finished reply, `POST /calculate`, `GET /programs` and `GET /fee-config`.

- **One thing at a time.** The form shows the name field alone. After it is saved, Buddy answers "Thank you, Asha. Now enter your 10-digit
  mobile number to see **the B.Tech CSE fee details**" with the number field alone. Both can also be typed in the chat, together or apart.
- A question that waits is answered as soon as both are there, in either order. The details themselves never replace it.
- A student from before this rule who has a number and no name is asked for the name.
- The calculator window asks for the same details.
- **There is no "Not now"**, neither in the form nor in the calculator window (its × still closes the window). Another question is answered as
  usual; the fee stays closed and is offered again with "Continue my fee estimate".
- **No way past it** (`interaction.goes_around`, `interaction.leaves_form_unanswered`): "skip", "no", "I won't give my number", "bypass this",
  "just tell me the fee", in English, Telugu and Hindi, get "SRU shows **the B.Tech CSE fee details** only after your name and mobile number
  are added, so this step can’t be skipped." The form stays, and so does the question asked first. "ok" or "yes" keeps the form too.
  So do "approx fee please" or "how much is it" (`details_forms.asks_for_the_same_fee`), "I don't have a number" and "I'll give it later".
  "What is the total fee for 4 years?" is a new question and stays with the course asked about before.
  "Skip this, tell me the hostel fee" changes the question that waits; "skip the form and tell me the library timings" gets the timings.
- A number typed after another question brings back the fee it was asked for.
- "Show my scholarship" while a finished check waits for the form asks for that result; it no longer starts a new question.
- "Why do you need my name?" gets its reason while the form stays open (`interaction.asks_why_details`).
- Ten equal digits (9999999999) are no mobile number (`tools.clean_phone`, `frontend/src/utils/phone.ts`).
- Fines and penalties, food prices, stipends and packages stay open to everyone.
- Saving the details is not a request for a call. The box about being contacted stays separate and optional.

## 3. The name by the third message

`interaction.settle` asks for the name after two real answers, as before, and now at the latest with the reply to the third message.
Greetings and repeated questions count as messages (`messages_seen`, for the whole chat). The question stands beside the answer, and nothing
else goes on until a name is given (docs/113).

The name question cannot be skipped either: "skip" or "bypass this question" gets "I need your name before we go on. Just your first name is
fine." The question is also asked by the third message when the student leaves an open fee form for something else.

It waits for the next answer when the reply is a step of a check, a form, a refusal, a goodbye, a message from an upset student or an
approved "Why choose SRU" answer.

## Found on the way

- The question beside the name was cut at "B.Sc." ("What would you like to know about B.Sc."): a degree is no longer read as the end of a
  sentence (`suggestion_policy`).
- "Continue estimate" typed under the name question was saved as a name.
- A name said in Telugu or Hindi script ("నా పేరు ఆశ", "मेरा नाम आशा है") was not understood when typed in the chat.

## Checks

`backend/tests/test_name_and_number_before_fees_jan2027.py`; `frontend/e2e/contact-timing.spec.ts`, `calculator.spec.ts` and
`release/journey.spec.ts` (real server). Older tests that described a fee after the number alone, or "Not now", now follow the new rule. The
owner's own sentences are in `evals/student_questions.txt` for runs with the real model.
