# SRU Buddy follow-up and project audit

18 December 2026, updated 23 December 2026

## Student experience

Answer the parts SR University can confirm. Identify the open question in one sentence, keep useful links or practical advice and offer a call. Avoid references to missing sources, an email, a promised deadline or an escalation that has yet to happen.

For example, a question about this week's menu can still receive the verified meal options. The student can ask a counsellor to check the current menu or choose **Not now** and continue the chat.

- The offer comes first and shows the question that staff would get, complete enough to understand without the chat. The fields open only after **Request a call**. There is no offer without a stated gap or a request, and none after a technical failure.
- With no contact details, the form asks for a name and mobile number.
- With one field already saved, only the missing field appears.
- When a mobile prompt interrupts a scholarship question, submitting the form or typing the number resumes that question. Any follow-up keeps the question as its subject. If the student changes topics, the new question takes priority. Sharing a number alone never requests a call.
- With both on file, the form shows the last four digits and asks for permission to call. The student can change the saved number in Settings.
- **Request a call** sends the question to Admissions. Buddy confirms only after the queue returns a saved reference. **Not now** dismisses the offer without submitting anything, also on the server (`POST /api/v1/agent/callback-offer/decline`). No call is offered for the next five questions. The declined question is kept until the next one, so “actually, please call me” brings back the same question.
- “Please do not call me” withdraws an open request and stops offers until the student asks for a call. Fee access stays.
- If saving fails, Buddy offers a retry. A lost acknowledgement can be retried with the same offer, and one offer never creates two requests. A newer question supersedes an unanswered offer.

## What the audit found

| Area | Finding and correction |
| --- | --- |
| Replies and streaming | The prompt and several fixed replies discussed gaps in university records. The revised wording keeps verified facts, removes those disclaimers and checks unsupported callback or email promises before displaying the answer. |
| Follow-up context | A short clarification such as “during placements” made little sense by itself. A short refinement can carry the immediately preceding unresolved question to the counsellor. |
| Fee prompts | The last letters of “covers 2027–28” matched the currency abbreviation Rs. Currency words now require a word boundary. Asking about an admission year or an unavailable fee PDF should leave the fee intake closed. |
| Admissions queue | The old default could assign B.Tech CSE to a general hostel enquiry. A follow-up without a course now uses **General enquiry**. A known programme is retained. Staff can read the question in Leads and the counsellor case. |
| Interaction | The follow-up form takes priority over optional name, home-state and social prompts. Only the latest reply has an active form. A failed request releases the duplicate-tap guard so the student can retry. |
| Release tests | The test model did not stop background video indexing. The test server now skips startup vector writes, disables telemetry and restricts outgoing connections to the local test database and cache. The production server is unchanged by this test setup. |

## API and storage

The public widget uses `POST /api/v1/agent/stream`. An eligible answer includes a `counsellor_update` card in the stream and final card list. It carries an opaque `offer_id`, a `missing` array containing any required `name` and `phone` fields, and a nullable `phone_last4`.

The button submits the same session and conversation IDs, `source=button`, the chat label “Request a counsellor update” and a `counsellor_update` object. The object contains the offer ID, boolean `consent=true`, the displayed suffix if applicable and just the missing fields. It cannot be combined with an academic form, home state, edit or reply. A typed message cannot submit this offer. The server checks the current conversation, saved number and contact fields. Contact form values stay out of the visible transcript.

The existing callback service stores an open `chat_inquiry` in `prospective_leads`. The existing JSON metadata holds `request_type=callback`, consent and `update_questions`. The server binds the question to the offer, masks mobile numbers and email addresses in it, and limits the stored question to 500 characters. A repeat request on the same open callback keeps distinct questions. No schema migration, new provider or email integration is required.

## Verification and limits

- Replayed 80 student questions locally with a scripted model to check routing, topic continuity, cards and accidental actions. This exercise cannot establish the accuracy of live Gemini wording.
- Ran the backend suites, production web build, lint, frontend checks and Chromium journeys. The cases cover fresh and returning students, declined requests, invalid details, stale offers, duplicate submissions, save failures, stream cleanup, academic-year handling and staff visibility.
- Ran four browser journeys with the real application, a local model double, Redis and PostgreSQL. A separate database check verified a single new callback for the synthetic hostel question with the correct question and **General enquiry** label.
- The test environment does not dial a phone or confirm production deployment. Admissions staff own the callback after checking with the university. The form labels are currently English. Detection of open questions in freely generated answers depends on wording and language.

## Recommended next work

1. Assign ownership of open follow-ups in Admissions. Track age, whether a counsellor reached the student and which questions recur. Agree on a response target before publishing one.
2. Prioritise verified, dated answers to recurring questions about hostel visitor meals, current menus, intake dates, transfer rules and programme-specific fees. Include a review date and university contact for each item.
3. Add localised form labels and native-language review of unresolved answers. Include conversational Telugu and Hindi, mixed-language questions and short corrections in the evaluation set.
4. After deployment, check the live widget on mobile with an authorised test identity. Verify one consented request in Admissions, decline another and confirm no second request was created.

## Interrupted replies and evaluation

The same wording check applies when a response stops after a partial stream. A temporary service outage alone does not count as a missing university fact.

The evaluation previously treated every generic busy reply as a quota error because the message mentioned rate limits. It can now retry a single unanswered question after 10 and 20 seconds when telemetry confirms a service outage or timeout. It keeps attempt history and the original run deadline. An answer, a tool call, a card, multiple turns or a rate limit rules out this retry. An unresolved outage still stops the run. The questions, required facts, thresholds and fee and consent checks are unchanged.

## Follow-up audit on 19 December 2026

- A standalone “Call me back” opens the consent form even when the model is unavailable. A general request sets the optional card flag `callback_only=true` and uses “General admissions callback” in the queue. A request immediately after an unanswered question keeps that question instead.
- A question about a different course can now offer a call while preserving the student's selected programme. Hypothetical scenarios and pending confirmations remain separate. A previous offer expires when the student changes the subject.
- Checked additional replies about seats, campus visits, accessible buildings, programme fees and scholarship conditions. The wording check keeps useful facts such as what a scholarship excludes and removes unsupported promises to call or email. It leaves legitimate information about verification emails intact.
- A callback or visit needs a saved reference before Buddy confirms it. Background profile saves now run in order for each session within a worker, so an older write cannot finish after a newer one in that queue.
- Added a fifth browser journey for a direct callback on a 320-pixel screen. The local database check found one consented question and one consented general callback, with no additional row for the declined offer. The database schema and live evaluation thresholds are unchanged.

### Compatibility with the student widget

The public programme catalogue and placement follow-ups from PR #177 remain available. A student can browse a programme without entering a phone number. For a missing placement median, unique student count or laundry allowance, Buddy keeps confirmed details and offers a call. The release suite now includes the anonymous programme and placement journey as well as both callback cases.
