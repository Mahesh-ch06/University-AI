# Lead capture and lead source (Dec 2026)

Students can view fees after saving a valid mobile number. An unchecked admissions contact box is optional. A student can enter a number in chat or a form and keep the quote private. The same policy applies to the calculator and the embedded widget. There is no schema migration.

## Consent

- The optional box reads “SR University’s admissions team may contact you on this number about admissions.” Editing the number clears the selection. A checked form submits the number and `lead.consent = true` in one `PUT /api/v1/agent/profile` request. The server saves the form wording, source and consent. Missing, false or numeric consent in a lead object fails validation. Omit the entire lead object for a profile-only save.
- A phone typed into chat, a profile sync, a calculation or a model tool remembering contact details grants no contact permission. The calculator sends marks to admissions only on a confirmed callback. A saved phone is not proof of identity.
- `POST /api/v1/leads` requires a name, phone and an explicit JSON boolean `true` in `metadata.consent_given` or `metadata.consent`. Contradictory values fail validation. Update any external form before release. The chat and calculator follow this rule. Staff follow-up tasks still require a confirmed chat offer.
- Identical phone submissions in the same session within 30 seconds reuse a successful contact receipt. A pending retry needs the same number and recorded consent. Cancellation takes precedence over a deferred write. A new number cannot inherit pending consent. Use a fresh opt-in for legacy pending records with no bound phone.
- The fee and scholarship forms do not infer a course. A lead without a programme stays empty. The programme “Engineering” maps to B.Tech. CSE needs a relevant branch or specialisation.
- Cancelling contact withdraws the saved request. A student can still access their fee estimate.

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
"Website chat button" or "SRU Buddy page". Leads saved before this change show "Source page not recorded".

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
