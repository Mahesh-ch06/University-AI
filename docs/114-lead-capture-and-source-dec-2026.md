# Lead capture and lead source (Dec 2026)

Admin > Leads missed most students who shared a mobile number, and did not say where a lead came from. This change
makes every number a student shares under the consent line an admissions lead, and records the page the student was
on. No database schema change: the source is stored in the existing `prospective_leads.metadata` (JSONB) column.

## What was wrong

| Problem | Cause | Fix |
| --- | --- | --- |
| Numbers saved, no lead | Since 17-18 Dec, a number added in the fee step, with "Save my number" or typed in the chat was saved only on the chat profile (production logs: 12-20 profile saves a day against 0-4 new leads). | The contact form shows the consent line and the server saves the lead in the same request (`PUT /api/v1/agent/profile` with `lead`). A typed number in reply to the fee step is saved the same way. |
| Lead lost when the second request failed | The form saved the profile, then sent `POST /api/v1/leads` without waiting for the result. A closed tab or a network drop lost the lead. | One request. The form waits for the server to confirm the number. If the lead save itself fails (database or rate limit), the consent is kept and the lead is saved at the start of the student's next message. |
| Fee calculator number not a lead | The calculator's mobile number box saved the profile only. | It sends `lead.reason = "fee_calculator"`. |
| Wrong programme | A lead without a programme was shown as "B.Tech CSE". "Engineering" was read as CSE. | No programme stays empty. "Engineering" / "B.Tech" is "B.Tech". CSE needs CSE, computer, software, data science, AI/ML or cyber. |
| Same student twice | Repeats were matched on the exact phone text ("+91 98765 43210" and "9876543210" were two students). A shared number and a callback became two leads. | Numbers are stored as 10 digits (Indian numbers) and matched on the last 10 digits. One open lead per student (see below). |
| Wrong chat on a lead | A lead without a chat was linked to any chat that contained the number, including the bot's own messages and other days. | A lead saved from the chat links the chat only when it belongs to the same browser session. For a lead without a chat, the admin list looks only at students' own messages, from 1 day before to 2 hours after the lead, and records when nothing matches so it does not search again. |
| Source pill always "Chat" | The admin table compared `source` with `"calculator"`, a value never stored. | The pill shows what the student asked for (see labels below). |

## Consent

The form text is: "SR University’s admissions team may contact you on this number about admissions." The fee step
adds "I’ll show your fee details after you add your number." The server stores the same words in
`metadata.consent_text`, with `metadata.consent = true`. A number saved before this line existed is never turned into a
lead. Those students were told saving a number would not request a call.

PR #191 (merged 21 Dec) had added "Saving your number does not request a callback." under the fee, scholarship
and profile-phone forms. Those forms now show the consent line instead, because each number they save becomes a
lead. The fee and scholarship forms still save no course of interest (#191).

Cancelling ("don't call me") withdraws the shared-number lead too.

## One open lead per student

Requests from the same mobile number in the last 7 days that are still `new` join one lead. The type never goes down:

| `metadata.request_type` | Admin label | Rank |
| --- | --- | --- |
| `mobile_shared` | Number saved | 1 |
| `fee_enquiry` | Fee details (or Fee calculator); also the scholarship form | 2 |
| `conversational_lead` | Chat contact | 3 |
| `callback` | Callback request | 4 |
| `campus_visit` | Campus visit | 4 |

A callback and a campus visit stay two leads. `metadata.request_types` lists every request in order.
`metadata.contact_form` says which form or step captured the number (`fee`, `fee_calculator`, `scholarship`,
`profile_phone`, `chat`, ...). Public `POST /api/v1/leads` callers cannot set `request_types`, `contact_form`,
`consent_text` or `attribution` in `metadata`.

## Where the lead came from

The browser sends `attribution` with every request that can save a lead (chat messages, the contact form, the public
lead form):

| Field | Meaning |
| --- | --- |
| `page_url` | The page the student is on. In the widget, the website page around it (`widget.js` passes `host_page`), never the widget itself. |
| `landing_url` | The first page of this browser visit. |
| `referrer` | The outside site that sent the student (same-site navigation is ignored). |
| `utm_source`, `utm_medium`, `utm_campaign`, `utm_term`, `utm_content` | Campaign tags of the first page that had them. |
| `channel` | `widget` or `page` (srubuddy.in). |

Privacy: links keep only the origin, the path and the `utm_*` tags. Every other query value, the `#fragment` and any
login details are dropped, in the browser (`frontend/src/utils/attributionCore.ts`) and again on the server
(`backend/app/schemas/lead.py`, `LeadAttribution`). Links are at most 1,000 characters, tags 150. A bad link is dropped,
never refused: a student's lead must not fail because of a strange link. The first touch is kept: a later request
never replaces a lead's saved attribution.

Admin > Leads > Captured shows the date and time, the page as a link (opens in a new tab; only `http`/`https` links are
made clickable), the landing page when different, and what sent the student: the campaign, "Referred by <site>",
"Website widget" or "SRU Buddy page". Leads saved before this change show "Source page not recorded".

The CSV export adds `Request Type`, `Captured On Page`, `Landing Page`, `Referrer`, `UTM Source`, `UTM Medium`,
`UTM Campaign`, `UTM Term`, `UTM Content` and `Channel` at the end (existing columns keep their positions).

## API changes

- `PUT /api/v1/agent/profile`: optional `lead` = `{reason, consent: true, pending_question?, conversation_id?,
  attribution?}`. With a saved number, the server records the consent and saves the lead. The response adds
  `lead_saved` (boolean). `consent` must be `true` (HTTP 422 otherwise). The per-address lead limits of
  `POST /api/v1/leads` apply.
- `POST /api/v1/agent/stream`: optional `attribution` (as above).
- `POST /api/v1/leads`: optional `attribution`. `name` stays required on this public form. Phone numbers are
  normalised (Indian numbers to 10 digits).

## Checking after a deploy

1. Open the widget on a website page with `?utm_source=test`, add a mobile number in the fee step: Admin > Leads shows
   one lead, "Fee details", with that page and "test".
2. Ask for a callback in the same chat: the same lead becomes "Callback request" and keeps the first page.
3. `SELECT metadata->'attribution'->>'page_url' AS page, count(*) FROM prospective_leads WHERE created_at > now() -
   interval '1 day' GROUP BY 1 ORDER BY 2 DESC;`

Tests: `backend/tests/test_lead_capture_source.py`, `frontend/scripts/test-lead-attribution.mjs`,
`frontend/scripts/test-widget.mjs`.
