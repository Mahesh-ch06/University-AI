# Name and mobile number before any fee, and no marks card (2 January 2027)

The university's request of 2 January 2027, with a screenshot of the card "Enter your marks" (Marks / Percentage, "Marks obtained",
"Maximum marks"):

1. Remove that card.
2. The name and the mobile number are both compulsory. Without them no fee is shown.
3. Ask for the name firmly after 2 to 3 messages.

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

## 2. Both details before a fee

`details_forms.contact_missing(profile)` is the one place that says what is missing: `name` (two letters or more) and `phone` (a valid
mobile number). `contact_required` is true while anything is missing, and every lock uses it: the question at the start of a turn, the
model's tools, the check of the finished reply, `POST /calculate`, `GET /programs` and `GET /fee-config`.

- The form asks only for what is missing: the name first, then the number. The name can be typed in the chat too.
- A question that waits is answered as soon as both are there, in either order. The details themselves never replace it.
- A student from before this rule who has a number and no name is asked for the name.
- The calculator window asks for the same details.
- "Not now" closes the form. The student can ask about other things; no fee is shown.
- "Why do you need my name?" gets its reason while the form stays open, and "I don't want to give my name" closes it, as the same words about
  the number already did (`interaction.asks_why_details`, `details_forms.declines_details`; read only while the form is open).
- Fines and penalties, food prices, stipends and packages stay open to everyone.
- Saving the details is not a request for a call. The box about being contacted stays separate and optional.

## 3. The name by the third message

`interaction.settle` asks for the name after two real answers, as before, and now at the latest with the reply to the third message.
Greetings and repeated questions count as messages (`messages_seen`, for the whole chat). The question stands beside the answer, and nothing
else goes on until a name is given (docs/113).

It waits for the next answer when the reply is a step of a check, a form, a refusal, a goodbye, a message from an upset student or an
approved "Why choose SRU" answer.

## Found on the way

- The question beside the name was cut at "B.Sc." ("What would you like to know about B.Sc."): a degree is no longer read as the end of a
  sentence (`suggestion_policy`).
- "Continue estimate" typed under the name question was saved as a name.
- A name said in Telugu or Hindi script ("నా పేరు ఆశ", "मेरा नाम आशा है") was not understood when typed in the chat.

## Checks

`backend/tests/test_name_and_number_before_fees_jan2027.py`; `frontend/e2e/contact-timing.spec.ts` and `calculator.spec.ts`. Older tests that
described a fee after the number alone now give a name as well.
