# Admissions conversations

The full page and the embedded widget use the same chat state and calculator. This update keeps the published university data, eligibility checks, fee engine and existing applicant contexts. It requires no migration.

## Contact timing

- Count typed questions and selected tiles. Ignore form submissions, technical acknowledgements and immediate duplicate inputs. Store a digest of the last counted input and the count with the conversation.
- Offer a single name field on the second or third meaningful interaction if the profile has no name. In the usual scholarship sequence the programme selection is the third turn. Saving or skipping the name reopens the pending step. General answers can include a separate, nonblocking `name_invitation` on the stream's `done` event.
- For a direct fee question, collect a mobile number before answering. For a scholarship calculation, gather the programme-specific academic inputs first. The existing fee calculator checks readiness. Store the pending inputs and use the same calculator when the student returns. A mobile prompt takes priority over a name prompt.
- The public fee requirement applies even with a legacy `optional` or `value_first` setting. A saved number must pass the existing mobile format check. This check does not establish ownership by SMS. Saving a number grants no callback consent.

## Chat API

The following paths are relative to `/api/v1/agent`. Preserve the session and conversation when submitting a contact form.

1. Submit the field requested by `contact_details_form` through `PUT /profile`. Wait for success before resuming.
2. Send a `POST /stream` turn with `source` set to `button`, the current `conversation_id`, a short display message and the optional `contact_action` below. A skip needs no profile update. Do not combine this field with another form, edit or quoted reply.
3. Render the server's next question or result. The server checks the stored profile and pending state. The action alone cannot unlock a result.

| Action | Behaviour |
| --- | --- |
| `name_saved` | Acknowledge the saved name and return to the open question. |
| `name_skipped` | Continue without repeating the invitation. |
| `phone_saved` | Resolve the pending fee question or prepared estimate. |
| `phone_skipped` | Keep the question available through the resume action and offer public topics. |

Without a saved mobile number, `POST /calculate` returns HTTP 403 with `needs_mobile_number`, and `GET /programs` omits tuition. The chat stream filters numeric disclosures, nested cards and tool output. Translated control labels retain their canonical selection values.

## Estimate and follow-up

The merit result opens the existing concession picker. It accepts the supported selections or an explicit decline. Supporting documents are checked by Admissions. Readiness alone cannot reduce the amount due. Hostel choices and the day scholar's bus preference feed the existing fee summary. Transport stays unpriced until the route is confirmed. The first-year estimate and the projection after approval have separate totals and semester breakdowns.

An unanswered question can offer a counsellor update. Only confirm a request after the consented action succeeds. A declined request creates no callback.

## Regression checks

Use disposable, migrated PostgreSQL and Redis services. Run `python -m pytest -q` from `backend`. The tests in `tests/test_admissions_conversation.py` replay the exported selections with synthetic contacts and compare the totals with the calculator. Keep the original conversation out of the repository.

From `frontend`, run `npm run lint`, `npm test`, `npm run build`, `npm run test:e2e` and `npm run test:release`. The release suite uses the local backend and a fixed test model. It covers the mobile and desktop controls, reload, resume and callback consent.
