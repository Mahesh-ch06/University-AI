# Admissions conversations

The full page and the embedded widget use the same chat state and calculator. This update keeps the published university data, eligibility checks, fee engine and existing applicant contexts. It requires no migration.

## Contact timing

- Count real exchanges: a question or choice that got an answer. Greetings, repeats, values given to a form step, refusals and form submissions do not count. The count is stored with the conversation (`interaction.py`).
- Ask for the name once, after two real exchanges and never later than the third message (docs/137), under a complete answer. It never appears with an open step, a question, a picker, a mobile form or a call offer, and never in place of the next step.
- **The name is compulsory once it is asked for (SRU, 23 Dec 2026).** The field takes the place of the message box. There is no “Not now”, and buttons, voice, reply and edit wait. New chat, the menu, the calculator page and closing the widget still work; a new chat keeps the question open. The server applies the same rule (`name_due` on the profile): any other message gets a short reply that fits it (`interaction.before_name`: a question is kept, “why my name?” gets the reason, “skip” is asked again) with the field again, and `held: true` on that card tells the page to send the question again once the name is saved. A sentence typed in the name field (“my name is Asha”) goes to the chat, which reads the name from it. Any real name is accepted, including unusual spellings; numbers, questions and words such as “skip” are not. A message from a student in distress is always answered.
- **The question follows the conversation (SRU, 23 Dec 2026).** It names what the student is talking about (“I can tell you more about hostel life. What should I call you?”), and so does the line after the name (“Nice to meet you, Asha. What else would you like to know about hostel life?”). `interaction.subject` finds the topic; the wording for each language is in `interaction_phrases.json` (`invite_about`, `what_next_about`, `topics`). With no clear topic the plain question is used.
- The stream carries `name_invitation` separately, and the saved turn keeps it so reopening the chat restores the field.
- For a direct fee question, collect the name and the mobile number before answering (both since 2 January 2027, docs/137). For a scholarship calculation, gather the programme-specific academic inputs first. The existing fee calculator checks readiness. Store the pending inputs and use the same calculator when the student returns. A mobile prompt takes priority over a name prompt, and declining it brings no name question on that turn. A fee question without a course asks for the course once the number is saved. Food prices, stipends and packages are public and never open the form.
- The public fee requirement applies even with a legacy `optional` or `value_first` setting. A saved number must pass the existing mobile format check. This check does not establish ownership by SMS. Saving a number grants no callback consent.

## Chat API

The following paths are relative to `/api/v1/agent`. Preserve the session and conversation when submitting a contact form.

1. Submit the field requested by `contact_details_form` through `PUT /profile`. Wait for success before resuming.
2. Send a `POST /stream` turn with `source` set to `button`, the current `conversation_id`, a short display message and the optional `contact_action` below. A skip needs no profile update. Do not combine this field with another form, edit or quoted reply.
3. Render the server's next question or result. The server checks the stored profile and pending state. The action alone cannot unlock a result.

| Action | Behaviour |
| --- | --- |
| `name_saved` | Acknowledge the saved name and return to the open question. |
| `name_skipped` | Sent by older pages only. The name is asked for again. |
| `phone_saved` | Resolve the pending fee question or prepared estimate. |
| `phone_skipped` | “No problem.” Keep the question; the student can return to it in any words. |

Without a saved name and mobile number, `POST /calculate` returns HTTP 403 with `needs_mobile_number`, and `GET /programs` omits tuition. The chat stream filters numeric disclosures, nested cards and tool output. Translated control labels retain their canonical selection values.

## Estimate and follow-up

The merit result shows Semester 1 tuition and opens the existing concession picker. The regular tuition appears crossed out beside the reduced figure only for an applied scholarship. A preliminary result or a score below the scholarship cutoff shows only the standard tuition. Programme admission requirements still apply.

A plain course price uses the same tuition display. A request for annual tuition or a fee structure still returns those details. Neither changes an ongoing scholarship estimate.

When a parent names a child, “Maa abbayi fee entha?” and “Mere bete ki fee kitni hai?” follow the same path as “What is my son’s fee?”. The calculator uses that child's saved results. A hypothetical score or another child's marks stay separate. The mobile requirement still applies.

The picker lists special concessions. It accepts the supported selections or an explicit decline. Supporting documents are checked by Admissions. Readiness alone cannot reduce the amount due. Hostel choices and the day scholar's bus preference feed the existing fee summary. Transport stays unpriced until the route is confirmed. The guided estimate opens at Semester 1 tuition only. “View payment schedule” reveals both semester payments and the first-year total. “View complete fee breakdown” opens the itemised charges and the separate projection after approval.

A detail that SR University has not confirmed can bring a call offer. It shows the exact question and opens the contact fields only after “Request a call”. Small everyday questions (food and its quality, meals, laundry, the gym, sports, the library, clubs, events, Wi-Fi, parking) bring no call offer (SRU, 23 Dec 2026); a student who asks for a call about them still gets one. Only confirm a request after the consented action succeeds. A declined request creates no callback, and no call is offered for the next five questions unless the student asks.

## Regression checks

Use disposable, migrated PostgreSQL and Redis services. Run `python -m pytest -q` from `backend`. The tests in `tests/test_acceptance_journeys.py`, `test_conversation_journeys.py` and `test_fee_access.py` follow the acceptance cases listed in [the conversation record](116-conversation-intelligence-dec-2026.md). The tests in `tests/test_admissions_conversation.py` replay the exported selections with synthetic contacts and compare the totals with the calculator. Keep the original conversation out of the repository.

From `frontend`, run `npm run lint`, `npm test`, `npm run build`, `npm run test:e2e` and `npm run test:release`. The release suite uses the local backend and a fixed test model. It covers the mobile and desktop controls, reload, resume and callback consent.
