# SRU Buddy admissions CRM

This branch integrates [#208 mobile chat](117-mobile-chat-layout.md) and [#209 conversation and callback handling](116-conversation-intelligence-dec-2026.md). Use the integrated branch as a single development base. Both PR heads are already in its Git history. Avoid cherry-picking their diffs or applying a second version of the callback migration. Keep the existing chat and widget entry points. The dashboard's address is below.

## Address of the dashboard

**https://crm.srubuddy.in** opens the dashboard's sign-in page (24 December 2026, asked for by the owner). It is the same Render static site as srubuddy.in; the address alone decides what opens (`frontend/src/utils/consoleAddress.ts`).

* The old secret link on srubuddy.in and www.srubuddy.in leads there and keeps the chosen tab or chat. The page first asks whether the new address answers. Until its DNS record and certificate exist, the dashboard opens at the old link as before, so nobody is locked out. A link from a staff email (`?ticket=`) is finished at the address that opened it.
* The old link on srubuddy.onrender.com stays as a second way in, for a day when the domain itself has a problem.
* Staff sign in once more at the new address: a browser keeps the sign-in separately for each address. **Open student chat** opens srubuddy.in in a new tab and the dashboard stays signed in. A copied chat link opens that chat after the sign-in, when the role allows it.
* The address is easy to guess, and it was never the protection: the server checks every request. With [email sign-in](119-crm-staff-access.md) that is the password and the authenticator code; without it, a long random `ADMIN_API_KEY`. The page asks search engines not to list it.
* To set it up: add `crm.srubuddy.in` as a custom domain of the static site on Render, then a DNS record of type **CNAME**, name **crm**, value **srubuddy.onrender.com** where the domain is managed. Render issues the certificate by itself. The backend accepts the address through the default `CORS_ORIGIN_REGEX`; a deployment that sets its own value must add it.
* Once it answers, set `CRM_LOGIN_URL` on the backend to `https://crm.srubuddy.in`. Both the dedicated address and existing HTTPS links with a staff route work. The backend keeps one-time codes in the URL fragment for invitations and password resets.

Checks: `frontend/scripts/test-console-address.mjs`, `frontend/e2e/console-address.spec.ts` and `backend/tests/test_cors_and_proxy_config.py`.

## Daily use

* **Today** resets at midnight in Asia/Kolkata. The date is fixed. The dashboard refreshes while visible. Select a website for its traffic, or open a queue from the cards for reminders, unassigned leads and callback questions. The waiting queue is a live operational count.
* **Students** begins with today's captures. Select Yesterday, Last 7 days (including today), Last 30 days, Custom or All records. The chart is for new leads by capture date. The worklist has its own search and filters. Saved filters live in this tab and omit search text. The board shows the current page. Details includes the linked chat, owner, private notes, next action, reminder in IST, country, time zone, preferred contact hours and the last 100 activity entries. Check permission before making contact.
* **Student chats** uses message activity within the selected dates, including conversations first opened on an earlier day. **Follow-ups** retains the counsellor queue, topic and age filters and reviewed answers from #209. **Feedback** tracks which items staff have reviewed.
* **Sources & reports** shows hourly data for one day and daily data for longer periods. Select website, placement, channel, page, referring or landing host, campaign, source or medium. The two funnels require the same visit and chronological order. The table under the chart is also usable with a keyboard.
* **Export** uses the selected period and filters. Reports download as aggregate CSV. The server streams lead CSV and chat CSV, JSON or Markdown. The export covers matching records across pages. Masked downloads omit names, phone numbers and private message content. Private exports require a named administrator and an explicit selection. Handle all exports as confidential. Exporting does not create a restorable database backup.

| Today metric | How it is counted |
| --- | --- |
| Opened | Visits that opened chat. Hover, iframe preload and launcher visibility are excluded. A saved student message counts as an open when the browser sent no visit. A new visit starts after 30 minutes without a message. The two funnels use recorded visits only. |
| Clicked | Distinct visits with a supported in-chat action, such as fees or a programme. Launcher clicks and total clicks are separate. |
| Chatted | Distinct browser sessions with at least one saved student message, including resumed chats. |
| Active now | Sessions with a saved student message in the last five minutes today. This is an estimate. |
| New leads | New lead rows created today. A repeat request can add activity to an existing lead. |

A browser session can span placements, hours or days. The overall distinct count can be lower than the sum of the rows. These figures cannot identify unique people across devices. Existing messages and leads remain available. Opens and clicks can be measured only after the updated client and server start collecting events. Privacy controls, blockers and network errors can reduce coverage.

## Where a chat came from

One rule names the website of every message, reply and lead (`backend/app/services/crm_sources.py`). Reports, lists, filters, the lead panel and the lead CSV (last column, **Website**) all use it, so a number always opens the list it counts. The first line that applies is used. A website is never guessed.

1. The page saved with the message.
2. The nearest earlier page in the same conversation, or its first page. A reply carries the page of its question.
3. The page saved with the lead of that conversation. A lead uses its own page first, then the nearest message of its conversation.
4. On the full chat page only: the address where the same browser wrote another chat. A browser keeps its session ID separately for each web address, so the ID belongs to one address.
5. The kind of page, when only that was saved: **SRU Buddy page** (the full chat page) or **Website chat button** (the button on a website).
6. The reason: **Before tracking started** (saved before the first recorded event) or **Website not shared** (the browser sent no page).

The names in 5 and 6 are not websites. **Opened** and **Clicked** show a dash when nothing was recorded for them.

When tracking is off, or the browser asks not to be tracked, the message keeps only the website and path, with no visit ID.

`frontend/e2e/release/source-tracking.spec.ts` runs the real page, widget script, server and database. It visits each real address and checks that one chat adds exactly one opened and one chatted visit to that address. It covers the full page, the chat button, a plain iframe, Do Not Track, Global Privacy Control, blocked storage, blocked signals, a staff tab and a tab left open during an update.

### Chats named Unknown on 23 December 2026

The first version of this dashboard went live at 10:22 pm IST on 23 December. Chats written before that kept the kind of page but not its address. After that time, the server dropped the address when the browser sent no visit ID. The dashboard named both groups **Unknown**. The address is now kept without a visit ID. Older chats use the list above. Their exact address appears when the same browser chats again. It cannot be recovered any other way.

## Database upgrade

1. Back up PostgreSQL and verify a restore in staging. Pause old app workers during the change so older code cannot serve the previous direct delete endpoint. Check the current revision with `SELECT version_num FROM public.alembic_version;`.
2. Use **one** upgrade path. From `backend/`, install `requirements.txt` and run `python -m alembic upgrade head` using the server's migration connection. Use `AUTO_CREATE_SCHEMA=false`. The default `RUN_MIGRATIONS_ON_START=true` can also apply pending migrations. Set it to false when a dedicated migration job owns upgrades.
3. For manual Supabase SQL Editor upgrades, use [supabase/admissions_crm.sql](../supabase/admissions_crm.sql) **instead of** running Alembic. Run the entire script in one transaction. Its guard accepts only main at `o5p6q7r8s901` or #209 at `p6q7r8s9t012` with its callback tables. If the revision is different, inspect migration history and use Alembic. Never change the version number by hand. For a completely empty database, use Alembic from the beginning or [full_schema.sql](../supabase/full_schema.sql).
4. Verify the single head `q7r8s9t0u123`, then start the new backend and serve the new frontend and widget together. The migration has no student purge step. Keep credentials on the server. The API needs a database role with access to the tables. Row-level security is enabled on new tables, with no direct anonymous browser access.

The order is `o5p6q7r8s901 → p6q7r8s9t012 → q7r8s9t0u123`. The middle revision adds callback history and reviewed answers. The last adds `crm_events` and `crm_presence` for anonymous visit activity, `crm_work`, `crm_activity` and `crm_reviews` for staff work, and `crm_previews`, `crm_mfa`, `crm_audit` and `crm_retired` for maintenance. Saved message origins use `messages.metadata.origin`. Lead attribution uses `prospective_leads.metadata.attribution`. These are ordinary Postgres records, independent of the training and retrieval index.

## Widget and privacy

Set `VITE_API_BASE_URL` to the public backend origin before building the frontend. For each approved embedding page, give the updated script a stable placement label. Replace the two example origins below.

```html
<script defer src="https://chat.example.org/widget.js"
        data-api-base="https://api.example.org"
        data-placement="sru-srbuddy-widget"></script>
```

* Set backend `CRM_HOSTS` to comma-separated hostnames. The default covers srubuddy.in, www.srubuddy.in, srubuddy.onrender.com, university-ai-companion.vercel.app, sru.edu.in and its subdomains, including admission.sru.edu.in. Verify ownership and spelling before allowing alternatives such as admission.sr.edu.in or srbuddy.in. Use a placement label to distinguish widgets on the same host.
* Match the deployed origins in `CORS_ORIGINS` and check the app's frame-ancestors policy in `frontend/vercel.json`. The parent page must allow the script, frame and network requests to the API. Allow only approved origins. Use HTTPS. Test each live installation after clearing any cached older widget.
* Follow the site's consent policy. Disable collection with `CRM_TRACKING=false` on the server. Set `VITE_CRM_TRACKING=false` before building to disable client collection or use `data-tracking="false"` on an embed. The event client also respects Do Not Track and Global Privacy Control. These switches do not disable requested chat or lead storage. Avoid personal data in campaign codes and URLs.
* To verify, load the page without opening the launcher, open it twice, select one suggestion, send a test message and submit a test lead in staging. Check that the website and placement appear, one visit opened, one visit clicked, a chat was saved and the lead links to the correct thread.

## Administrator access and deletion

**Email access** follows the [staff setup and migration guide](119-crm-staff-access.md). With `CRM_EMAIL_AUTH=true`, both legacy methods are disabled. Only a Super Admin can perform cleanup, with a fresh authenticator code and `CRM_CLEANUP=true`. Use the preview and confirmation procedure in steps 4 and 5 below.

### Legacy key access

Keep a strong server-side `ADMIN_API_KEY`. Existing shared sign-in remains usable. Use separate keys for individual staff. Named keys grant the existing admin dashboard access, including existing administrative endpoints, so issue them only to trusted operators. The `staff` role limits the additional private export and cleanup capabilities. It does not provide read-only access to the legacy admin API.

1. On a trusted private machine, generate an independent random sign-in key per person with `secrets.token_urlsafe(32)`. Give it to that person through a secure channel. Store only `hashlib.sha256(key.encode()).hexdigest()` in the registry. For deletion administrators, generate a separate `pyotp.random_base32()` seed. Add it to their authenticator as a time-based 6-digit code with a 30-second interval. The Python dependency PyOTP implements this verification. Keep clocks synchronized.
2. Store the JSON object below as a backend secret named `CRM_STAFF`. Replace both placeholders. Use a unique actor name per person and a unique seed per administrator. Never expose the registry to Vite, source control, logs or a browser. Omit the seed for staff. Restart workers after changing or revoking a key.

```json
{"admissions_admin":{"role":"admin","key_sha256":"<64 lowercase hex characters>","totp":"<32 uppercase base32 characters>"}}
```

3. Leave `CRM_CLEANUP=false` until recovery and authorization have been tested. To enable cleanup set it to true on the backend. Ensure the production reverse proxy reports HTTPS correctly. Sign in with the named key. Shared keys cannot authorize cleanup or private exports.
4. In **Data controls** select old chats, lost leads or interaction events and a reason. The cutoff is exclusive at midnight IST. The selected date and later records stay. For a single thread use its chat menu. Review counts including dependent rows and protected records. Each preview covers at most 100 eligible parent rows, expires in five minutes and is bound to the operator. Type the exact displayed phrase and a fresh authenticator code. Failed codes are limited. A changed selection requires a fresh preview.
5. Confirmation deletes the previewed rows in a PostgreSQL transaction, checks the results and writes an audit receipt. A retry of a successful request returns the same receipt. Process further batches separately. Run during quiet periods because short table locks may delay writers. On lock contention or a stale preview, review the current data again.

Linked leads protect conversations. Pending tasks, related evaluations and recent activity can also exclude chats. Lead cleanup excludes suppression and hold flags, outstanding reminders and **any** counsellor follow-up, including completed tasks with reviewed answers. There is no blanket database reset. Training documents, indexes and reviewed answers are outside this operation. A chat cleanup is not a complete privacy erasure across a person's other records, backups, external logs or downloaded files.

## API

All paths start with `/api/v1`. Except for event submission, these calls require the existing `X-Admin-Key` header. Use the UI or the typed contracts in `backend/app/schemas/crm.py`.

| Method and path | Purpose |
| --- | --- |
| POST `/engagement` | Up to 20 typed events. Server timestamps, origin and host checks, rate limits and UUID deduplication. |
| GET `/admin/crm/report` | Inclusive IST dates `start` and `end`, up to 366 days. Optional `group` and `host`. Defaults to today. |
| GET `/admin/crm/sites` | Website names for the filters in Student chats and Students. |
| GET `/admin/crm/permissions` | Operator name and additional permissions. |
| GET or PATCH `/admin/crm/students/{lead_id}` | Timeline and staff work. Version conflicts return 409. |
| POST `/admin/crm/students/{lead_id}/contact` | Check consent and record contact reveal. |
| PATCH `/admin/crm/reviews/{feedback_id}?done=true` | Update feedback review. |
| GET `/admin/leads/export` or `/admin/conversations/export` | Filtered downloads. Masking is on by default. |
| POST `/admin/crm/cleanup/preview` and `/admin/crm/cleanup/confirm` | Impact preview and protected transaction. The old direct admin conversation DELETE returns 409. |

## Release checks and recovery

Run the backend suite against a disposable migrated PostgreSQL instance. Set `CRM_TEST_DATABASE_URL` to its async URL to enable the database integration tests. Never use a live database for tests. Run `npm ci`, `npm run lint`, `npm run build`, `npm test` and `npm run test:e2e` in `frontend/`. Review the mobile keyboard and the human language and live model checks listed in the two linked PR documents before production rollout.

To pause deletion, set `CRM_CLEANUP=false` and restart the service. To pause collection, set `CRM_TRACKING=false`. Keep the additive schema in place during an application rollback and block any legacy direct deletion route at the proxy. Do not downgrade or restore over live records without a reviewed recovery plan. A committed cleanup can only be recovered from a suitable backup.

## Notes from the merge review (23 December 2026)

* With only the shared `ADMIN_API_KEY`, exports are masked: no names, phone numbers or message text. Set `CRM_STAFF` (above) to give a named administrator private exports.
* A single chat can no longer be deleted with the shared key. Deletion needs `CRM_CLEANUP=true`, a named administrator and an authenticator code.
* The worklist shows the last four digits. **Show contact** opens the full number and records who opened it. A number is hidden when the student said no (**Do not contact**) or when no permission was saved with the enquiry (**No permission saved**, mostly enquiries from before 11 December 2026). The numbers stay in the database.
* A chat turn is dropped only when its conversation was removed by cleanup. When the first save of a new conversation fails, the turn creates it with the ID the student's page already has, so one chat stays one chat. A next question waits up to three seconds for a save that is still running.
