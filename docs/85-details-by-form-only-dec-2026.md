# 85. Details by form only, never asked twice (Dec 2026)

App version 4.20.3-beta.1. Prompt version 2026-12-11.4 (the prompt stays under its 10,000-character budget: a line that repeated "one question at a time" was removed).

## What went wrong (11 Dec chat export)

- **Name and number asked in text, again and again.** When the browser held the student's details but the server's
  copy was missing (an earlier save had failed), every message got "Before I can help, please share your full name
  and 10-digit mobile number" as plain text, with no form to fill in.
- **The model asked for details in text.** For example "Share your board name and percentage or rank" and
  "EAPCET rank or intermediate percentage?", with no form under the reply.
- **Asked again after the marks.** After "560/1000, MPC" the scholarship steps still asked "Step 1 of 4: which
  board?" and then "are you still studying, or have you finished Intermediate?". 560 out of 1000 already says
  TS / AP Intermediate, completed.
- **The affordability flow asked two things in text in one message:** the programme and "your 10+2 marks (%) or
  entrance rank".

## The one rule

The student's name, mobile number, marks, rank and board are entered in forms. A reply never asks the student to
type them, and never asks again for a detail that is already known.

`backend/app/sru_agent/details_forms.py` is the single place that decides which form goes with a reply.

| Reply asks for | Card attached | When |
| --- | --- | --- |
| name and/or mobile number | `contact_details_form` (`missing`: `name`, `phone`) | the detail is not on the server profile |
| board | `counsellor_board_selection` | no board known |
| marks, percentage, rank, percentile | none since 2 January 2027 (docs/137); the guided check has its own marks step | |

- Only the board form follows from the words of a reply.
- Nothing is added when a matching card is already there.
- Replies the code writes attach their card themselves: the contact gate, "talk to a counsellor" without
  details, and the "I have not saved anything yet" honesty check.
- The model's replies get the card from `forms_for_reply` (a safety net). The prompt rule FORMS ONLY
  tells the model to say "please fill in the form below".

## Marks settle the board and status

`fee_intake.infer_from_marks(known)` runs before the scholarship steps choose what to ask:

| Marks given | Board | Status |
| --- | --- | --- |
| out of 1000 | Telangana / AP State Board | completed |
| out of 470 | Telangana / AP State Board | studying (1st-year marks, projected) |
| out of 45 | IB | completed |
| any other total, or a percentage | not inferred (CBSE/ICSE and state-board slabs differ, so asked once) | completed |

What the student said is never overwritten.

The step label counts what is already known. With the marks given first, the group step is "Step 4 of 4", not
"Step 1".

## The contact form in the chat (frontend)

When a reply carries a `contact_details_form` card, `ChatPage` does one of two things:

1. **This browser already holds a valid name and number:** it saves them again with `saveStudentDetails`, removes
   the gate message, and sends the student's question again, once. A second gate for the same question shows the
   form instead, so there is never a loop.
2. **Otherwise:** it opens the inline contact form (`ChatLeadForm`) with the question held. Once the form is
   submitted, the question is sent.

`RenderCard` draws nothing for this card type, because the chat shows its own form.

On the server, a held question (`gate_pending`) is cleared once the details are complete and a real question
arrives, so a later "hi" never repeats an old question.

## Affordability flow

The flow asks one thing at a time, in a form:

- No programme yet: the UG/PG card asks for the programme.
- Programme known: a marks card asks for the marks, with no chips.

`_extract_percent` reads the form's "430 out of 470" as 91.49%. It used to read it as 43%.

## Tests

- `backend/tests/test_details_by_form_only_dec2026.py`: the model's text asks get their form; known details
  get none; the gate replies with the card and "form below"; marks out of 1000 or 470 settle the board and
  status; chat 11 (560/1000, MPC) calculates without asking again.
- Updated to the new rule: `test_scholarship_counselling_workflow.py`, `test_agentic_admission_journey.py`
  (17-19), `test_natural_conversation_branch_guidance.py` and `test_affordability_and_level_filtering.py`.

## Contact timing (14 Dec 2026)

> Since 2 January 2027 a fee needs the name **and** the mobile number, and the name is asked by the third message (docs/137). Where
> this section says "without a number", read "without a name or a number".

The student is no longer asked for a name or number before the first answers. The details are asked when they help:

| When | What is asked | Can the student skip it? |
| --- | --- | --- |
| first two answers | nothing | not asked |
| after two answers (no name saved yet) | the name only, in one small form. The question follows the topic: "I can tell you more about hostel life. What should I call you?" (docs/113) | no: the chat input stays closed until the name is given; the card comes back after a reload |
| a question about fees, scholarships, concessions, payment or cost | the name and the 10-digit mobile number, whichever is missing | no since 2 January 2027: "Not now" is gone, and the name comes first, then the number (docs/137) |

**Rule: without a mobile number, no fee details.** Three layers enforce it:

1. **The gate** (`agent._run_turn`): `details_forms.needs_phone(message)` recognises fee questions in English, Roman
   Telugu, Hindi and Tamil ("fees entha", "kitni fees", "kattanam evlo", "scholarship") and in native script (₹, ఫీజు,
   शुल्क, கட்டணம்...). With no number saved, the reply is the form with a short line ("Happy to help with the fees!
   Please add your 10-digit mobile number in the form below...") and the question is held (`gate_pending`). Once the
   number is saved, the held question is answered. Questions about packages, marks, seats, time or distance
   ("how much is the highest package") are not fee questions.
2. **The tools** (`tools.run_tool`): with no number, `calculate_fee`, `share_fee_estimate` and
   `get_special_concessions` return `needs_mobile_number` instead of figures, and programme tools withhold their fee
   fields.
3. **The reply** (`agent.run_agent`): while the lock is on, any fee card is dropped before it is sent; if one was
   dropped, the answer is replaced with the mobile-number line and the form.

A number with the wrong length gets "That number has 9 digits, so it doesn't look like a mobile number...".

The fee calculator window asks for the same details before it shows anything.

**Frontend** (`ChatPage.tsx`, `ChatLeadForm.tsx`):

- `ChatLeadForm` has a `mode="name"` (name step only, no skip, saved with `saveStudentDetails`, no lead created)
  and a `reason` (`"fee"` shows "Thanks, Kiran! Your mobile number" and a fee line). The phone step has "Not now"
  (`onSkip`), which closes the form and drops the held question.
- The name card opens after two answers when the browser has no name; `sru_name_asked` in session storage keeps it
  open after a reload. The old "details before the first message" check is removed.

Tests: `backend/tests/test_contact_timing_dec2026.py` (fee words in each language, no ask on the first message, the
phone form for a fee question, "Not now", a wrong number, tools refusing without a number, the reply lock) and
`frontend/e2e/contact-timing.spec.ts` (name card after two answers with no skip, kept after reload, phone form with
"Not now", held question answered once the number is given).
