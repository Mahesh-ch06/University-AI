# SRU Buddy staff access on Render

Use email for sign-in. The staff handle is an internal identifier for assignments and the audit trail. The public student chat and widget have no new login requirement. Enabling `CRM_EMAIL_AUTH` replaces both forms of legacy admin key access for this backend. Check any scripts that depend on a shared admin key before switching.

## Database upgrade

1. Back up PostgreSQL and verify recovery. Run `SELECT version_num FROM public.alembic_version;` in the intended Supabase project.
2. From `q7r8s9t0u123`, run [crm_staff_access.sql](../supabase/crm_staff_access.sql) as one query in Supabase SQL Editor to reach `r8s9t0u1v234`.
3. From `r8s9t0u1v234`, run [crm_email_library.sql](../supabase/crm_email_library.sql) as one query to reach `s9t0u1v2w345`. Expect `history_rls = true`. Skip any step already installed. From there, run [crm_remembered_browsers.sql](../supabase/crm_remembered_browsers.sql) as one query to reach `t0u1v2w3x456`. Expect `browsers_rls = true`. The next revision, `u1v2w3x4y567` (registrations, docs/126), has no SQL file of its own: the backend applies it. Alternatively use `alembic upgrade head` from the backend instead of SQL. With `RUN_MIGRATIONS_ON_START=true` the backend does this by itself when it starts. For an unrelated revision, reconcile migration history first. Reserve full_schema.sql for a new database.
4. Expect five built-in roles and zero primary owners on an unused installation. One pending primary owner is created on the first matching setup request. Do not insert credentials or identities manually.

The migration creates `crm_users`, `crm_roles`, `crm_sessions`, `crm_invitations`, `crm_security_events`, `crm_access_limits`, `crm_mail_versions` and `crm_browsers`. It enables row-level security and revokes browser-role access. Use the backend database role. The optional `crm_work.assignee_id` references a staff UUID. Old text labels grant no access. Reassign older leads explicitly. No student or training records are deleted. The primary owner has a unique index and must keep the Super Admin role.

## Resend

1. Confirm that the exact sending domain or subdomain is verified. Use a dedicated transactional sender. Check SPF, DKIM and DMARC. Disable open and click tracking for security emails to preserve the URL fragment and avoid redirecting single-use links.
2. Pick a sender on that exact domain. For example, set `RESEND_FROM_EMAIL=accounts@srubuddy.in` if Resend shows **srubuddy.in** as verified. The Resend account login has no effect on this address. Configure a mailbox or forwarding separately for replies.
3. Create a [Resend API key](https://resend.com/api-keys) with **Sending access** restricted to the verified domain. Save the value directly on the backend. See [Resend setup](https://resend.com/setup.md) and the [email library](120-resend-email-library.md).

The backend sends the completed subject, HTML, text and inline images using the official Python SDK. It uses one idempotency key per attempt and bounded retries for network failures, 429s and server errors. The staff log records acceptance and the provider email ID when available. Confirm final delivery, bounces and complaints in Resend. There is no delivery webhook. No template upload, SMTP integration or serverless function is required.

## Render settings

Use **Render Dashboard → university-ai-luwe → Environment → Add Environment Variable** on the FastAPI Web Service. Its settings are managed outside render.yaml. Keep secrets out of the static site, Vite variables, source control, logs, screenshots and chat. Restrict dashboard access and enable MFA on the infrastructure accounts.

| Backend variable | Value |
| --- | --- |
| `CRM_OWNER_EMAIL` | The sole initial owner's exact inbox. Double-check before first use. |
| `CRM_SECURITY_KEY` | Independent high-entropy secret with at least 32 characters. Generate a random value in Render or a password manager. Back it up privately and keep it identical across instances and deploys. |
| `CRM_LOGIN_URL` | Canonical HTTPS address of the staff page, including its existing hash route, e.g. `https://example.org/#staff`. Match the frontend's `VITE_ADMIN_PATH`. Omit query parameters, quotes and the ticket. Use a trusted first-party origin. |
| `CRM_SUPABASE_URL` | Project root `https://<project-ref>.supabase.co` for the same deployment. Keep the existing PostgreSQL `DATABASE_URL` separately. The "API URL" that Supabase shows ends in `/rest/v1/`; leave that part out, or no staff email is sent. |
| `CRM_SUPABASE_SECRET_KEY` | Supabase project secret API key (`sb_secret_…`) or legacy service_role key for Auth administration. Treat it as privileged. A publishable/anon key cannot do this. |
| `RESEND_API_KEY` | The domain-restricted sending key. This Web Service is the only place that needs it. |
| `RESEND_FROM_EMAIL` | Bare address on the verified domain, e.g. `accounts@mail.example.org`. The application adds the SRU Buddy display name. |
| `CRM_CLEANUP` | Keep `false` through testing. Follow [data controls](118-admissions-crm.md#administrator-access-and-deletion) before opting in. |
| `CRM_EMAIL_AUTH` | Initially `false`. Set to `true` once both services, SQL and the above settings are ready. |
| `APP_ENV` and `APP_DEBUG` | `production` and `false` respectively. |

Deploy the same reviewed commit on the Web Service and the `srubuddy` Static Site. The static build still uses its public `VITE_API_BASE_URL` and `VITE_ADMIN_PATH`. The route is discoverable and provides no authorization. Allow the exact frontend HTTPS origin in CORS. Keep TLS and the trusted reverse proxy configured so Uvicorn sees HTTPS for staff requests. A 403 with “Use HTTPS for staff access” calls for checking proxy settings, including `FORWARDED_ALLOW_IPS` for trusted peers. Avoid accepting forwarded headers from arbitrary clients. Verify `TRUSTED_PROXY_HOPS` for the deployed ingress.

Enable the email provider in Supabase Auth. If the Auth project is dedicated to these staff accounts, disable public registrations. Review the impact on other applications first. A Supabase identity alone grants no CRM privileges. A pre-existing verified identity must supply its current password on enrollment. A CRM password reset updates that same Supabase identity across applications. Prefer a dedicated Auth project when identities must be isolated.

## First sign-in and verification

1. Save and deploy. Check `GET /api/v1/crm-auth/mode` over HTTPS returns `"email":true`. Confirm the shared key is rejected. Remove obsolete shared secrets and the legacy staff registry once cutover is confirmed. Protect against rolling back to a build with legacy keys enabled.
2. Open the staff page directly in a new tab. Select **First sign-in** and enter the configured owner email. The response is deliberately the same for unknown addresses. Verify the message in Resend and the inbox. Follow the most recent link on the expected domain, set a unique password of at least 12 characters and at most 72 UTF-8 bytes, select **Continue**, scan the QR code with a trusted TOTP app (Google Authenticator, Microsoft Authenticator or similar) and enter its six digits. **Can’t scan?** shows the same key to type in. On a phone, **Open authenticator app** adds the account without scanning, and **Paste** fills in the code copied from the app, here and at every sign-in. Store an encrypted recovery copy of the setup key. Avoid shared devices.
3. Sign in with the email and password, then with the next 30-second authenticator code. See [signing in](#signing-in). Verify one primary owner under **Staff access**. Changing the owner environment value later cannot create another owner or transfer control.
4. After the initial owner is verified, invite a trusted second Super Admin if needed. Test an assigned-only account with synthetic records. Verify it sees only assigned students, lacks staff controls and loses access after suspension. Test password reset and sign-out on all devices. Check that student chat still works.
5. If setup fails, check deployment versions, origin, clock, sender, API key permissions and Resend events. Each new request replaces previous links. A pending invitation may be resent. Revocation cancels current links and sessions. Suspend an account to prevent future sign-ins and requests. For a lost authenticator, use the secured backup or a separately verified operator recovery process. Password reset retains MFA. There is no built-in bypass. Losing the encryption key prevents authentication. Rotate it only with a tested re-encryption or re-enrollment plan.

## Roles

| Role | Scope |
| --- | --- |
| Super Admin | Full CRM including inviting other Super Admins, editing roles, suspending staff, resetting by email, transferring assignments, security history, private exports and gated cleanup. The primary owner cannot be suspended or demoted. |
| Admin | Students, chats, follow-ups, reports, feedback, knowledge, settings and masked exports. |
| Manager | Students, chats, follow-ups, reports, feedback and masked exports. |
| Counsellor | Assigned students only, their timeline, recent conversation and follow-up notes. |
| Analyst | Aggregate reports and their CSV downloads. |
| Custom | Select modules. Assigned-only access is exclusive. Masked student or chat exports require the relevant module. Staff administration, private exports and deletion remain reserved. |

Treat student, chats, follow-up, knowledge and settings permissions as sensitive. Team names are labels. They do not restrict row access. Sign-in history is available under **My security**. Privilege changes invalidate sessions.

## Signing in

1. **Email and password.** A wrong one gets "The email or password is not correct.", also for an address without access. A remembered browser is in now.
2. **The code**, on every other phone, computer or browser. The server hands out a ticket for this step, which stands for the right password: it is encrypted, belongs to one account and is good for ten minutes. The page keeps it in `sessionStorage`, so a phone that drops the page while the authenticator app is open comes back at the code. The password is not kept.

Rules for a code (`staff_access.spend`), the same for sign-in, setup, staff changes, email publishing and permanent cleanup:

- The current code is good, and so are the one before and the one after it. This covers typing time, a slow line and a clock that is up to 30 seconds off.
- Each code works once per person. On a second device within the same 30 seconds the reply is "That code was already used. Wait until your app shows a new one…". A code that does not belong to the account gets "That code did not match…". The person stays at the code in both cases.
- A wrong password does not use up a code.

Every person can be signed in on several phones and computers at the same time. Two accounts can be remembered in the same browser.

**Limits:** after eight failures for an account, or 32 from one internet address, within ten minutes, the server answers 429 until the ten minutes are over. Only failures count, and a complete sign-in clears those of the account.

**When someone cannot sign in**, the security history tells which step failed: `sign_in_failed` (password or address), `sign_in_wrong_code` or `sign_in_code_used_before`. Repeated wrong codes mostly mean an old **SRU Buddy** entry in the app (use the one that was added last) or a phone that does not set its time automatically.

## Staying signed in

| What | How long | Where it is kept |
| --- | --- | --- |
| Session | Four hours at most. A page refresh keeps it. A tab that was away for more than ten minutes, or was closed, asks for the sign-in again. | `sessionStorage` of that tab (`sru_staff_session`), and a SHA-256 digest in `crm_sessions` |
| Remembered browser | 14 days from the last authenticator code (`staff_access.REMEMBER`), so about two codes a month. Later sign-ins do not extend it. | `localStorage` (`sru_staff_browser`, one entry per account under a digest of its email address), and a SHA-256 digest in `crm_browsers` |

- The code step offers **Don't ask for a code on this browser for 14 days**, ticked at first. Untick it on a shared computer. While the browser is remembered, the email and password are enough. The password is always asked and is never stored.
- The token of a remembered browser belongs to one account. It is refused for any other account and for a wrong password, under the same limit on attempts.
- These forget the remembered browsers of an account: **Sign out everywhere**, a new password, a suspension, a role change and revoked access. A normal sign-out keeps them. Editing the permissions of a custom role ends its sessions only.
- Staff changes, email template publishing and permanent cleanup always need a fresh code.
- Only a refusal by the server ends an open session. A lost connection or a restarting server does not send staff to the sign-in page.
- Both tokens can be read by a script that runs on the page. The content security policy and the escaping of all student text protect them. Nothing from another website may be added to the staff page.

## API

All paths are relative to `/api/v1`. Staff sessions are opaque tokens in `X-Admin-Key` over HTTPS. The server checks the current membership and grants at each protected request. Unknown admin handlers are denied. Keep tokens, ticket URLs, passwords, authenticator seeds and codes out of logs.

| Method and path | Purpose |
| --- | --- |
| GET `/crm-auth/mode` | Select email or legacy sign-in. `remember_days` is how long a browser is remembered. |
| POST `/crm-auth/request` | Request first setup or a reset by email. Rate limited, generic 202. |
| POST `/crm-auth/link` | Validate a ticket without consuming it. Enrollment returns a temporary authenticator setup key (`secret`) and the same key as an `otpauth://` address (`uri`). The page draws the QR code itself with the `uqr` package (MIT, no further packages), so the key is never sent to another website. |
| POST `/crm-auth/activate` | Consume ticket with password and fresh TOTP. Revoke sessions. |
| POST `/crm-auth/login` | Email and password, with the `browser` token if there is one. A remembered browser gets a short-lived CRM session. Otherwise 428 with a `ticket` for the next step. 401 means that the email or password is wrong. Pages from before 30 Dec 2026 also send `code` and `remember` here and get the session directly. |
| POST `/crm-auth/code` | `ticket` and TOTP (`code`) to a short-lived CRM session. With `remember` the answer holds a `browser` token. 403 means that the code was wrong or already used, 401 that the ticket is over. |
| GET `/admin/crm/permissions`, `/admin/crm/session/log` | Current permissions and personal security events. |
| POST `/admin/crm/session/logout` | Revoke this session or use `?everywhere=true`. |
| GET or POST `/admin/crm/access` | Super Admin panel or MFA-protected action. Actions are invite, resend, reset, edit, suspend, restore, revoke, role, transfer, details, notice and test. |
| GET `/admin/crm/mail` | Super Admin email library and HTML exports. |
| GET `/admin/crm/mail/{key}/history` | Latest 50 saved versions. |
| POST `/admin/crm/mail/{key}/preview` | Validate and render sample copy without sending. |
| PUT `/admin/crm/mail/{key}` | Save copy with the current revision and a fresh authenticator code. |
| GET `/admin/crm/directory` | Eligible assignees for student managers. |
| GET `/admin/crm/assigned` | Current user's assigned roster. |
| GET or POST `/admin/crm/assigned/{lead_id}` | Read an assigned record or append a follow-up note. |

Supabase Auth handles password storage. The backend stores hashes of random tickets and sessions, and encrypts TOTP seeds using Fernet from cryptography. The email-validator dependency validates addresses. No service credentials are returned to the client. For regression testing, use an empty, migrated disposable PostgreSQL database as `CRM_TEST_DATABASE_URL` with `pytest -q tests/test_staff_access.py`. The provider calls are simulated. Run `npx playwright test staff-access admissions-crm` from the frontend.
