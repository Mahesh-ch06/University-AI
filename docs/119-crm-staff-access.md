# SRU Buddy staff access on Render

Use email for sign-in. The staff handle is an internal identifier for assignments and the audit trail. The public student chat and widget have no new login requirement. Enabling `CRM_EMAIL_AUTH` replaces both forms of legacy admin key access for this backend. Check any scripts that depend on a shared admin key before switching.

## Database upgrade

1. Back up PostgreSQL and verify recovery. Run `SELECT version_num FROM public.alembic_version;` in the intended Supabase project.
2. If the result is `q7r8s9t0u123`, run [crm_staff_access.sql](../supabase/crm_staff_access.sql) as one query in Supabase SQL Editor. Alternatively run `alembic upgrade r8s9t0u1v234` from the backend with the correct database configured. Use one method only. If already on `r8s9t0u1v234`, skip this step. For another result, reconcile the migration history before continuing. Reserve full_schema.sql for a new database.
3. Expect revision `r8s9t0u1v234`, five built-in roles and zero primary owners on an unused installation. One pending primary owner is created on the first matching setup request. Do not insert credentials or identities manually.

The migration creates `crm_users`, `crm_roles`, `crm_sessions`, `crm_invitations`, `crm_security_events` and `crm_access_limits`. It enables row-level security and revokes browser-role access. Use the backend database role. The optional `crm_work.assignee_id` references a staff UUID. Old text labels grant no access. Reassign older leads explicitly. No student or training records are deleted. The primary owner has a unique index and must keep the Super Admin role.

## Resend

1. Confirm that the exact sending domain or subdomain is verified. Use a dedicated transactional sender. Check SPF, DKIM and DMARC. Disable open and click tracking for security emails to preserve the URL fragment and avoid redirecting single-use links.
2. Publish **two** templates in [Resend Templates](https://resend.com/templates). Each needs a subject and one string variable named `ACTION_URL`. Bind it to the button link using the editor's variable picker, or use `href="{{{ACTION_URL}}}"` in template HTML. No password or authenticator key belongs in an email. Use the same verified sender on the templates and backend.

   | Template | Suggested subject | Button | Expiration |
   | --- | --- | --- | --- |
   | Invitation | Set up your SRU Buddy staff account | Set up account | 24 hours |
   | Password reset | Reset your SRU Buddy staff password | Reset password | 15 minutes |
3. Copy the two published template IDs. Create a [Resend API key](https://resend.com/api-keys) with **Sending access** restricted to the verified domain. Save the value directly on the backend. Use the [Resend setup guide](https://resend.com/setup.md) and [template guide](https://resend.com/docs/dashboard/templates/create-template) for provider details.

The backend uses the official Python SDK. It sends the template ID and action URL, with one idempotency key per attempt and bounded retries for network failures, 429s and server errors. The staff log records acceptance and the provider email ID when available. Confirm final delivery, bounces and complaints in Resend. There is no delivery webhook. No separate SMTP integration, DNS change for an already verified domain, inbound mailbox or serverless function is required.

## Render settings

Use **Render Dashboard → university-ai-luwe → Environment → Add Environment Variable** on the FastAPI Web Service. Its settings are managed outside render.yaml. Keep secrets out of the static site, Vite variables, source control, logs, screenshots and chat. Restrict dashboard access and enable MFA on the infrastructure accounts.

| Backend variable | Value |
| --- | --- |
| `CRM_OWNER_EMAIL` | The sole initial owner's exact inbox. Double-check before first use. |
| `CRM_SECURITY_KEY` | Independent high-entropy secret with at least 32 characters. Generate a random value in Render or a password manager. Back it up privately and keep it identical across instances and deploys. |
| `CRM_LOGIN_URL` | Canonical HTTPS address of the staff page, including its existing hash route, e.g. `https://example.org/#staff`. Match the frontend's `VITE_ADMIN_PATH`. Omit query parameters, quotes and the ticket. Use a trusted first-party origin. |
| `CRM_SUPABASE_URL` | Project root `https://<project-ref>.supabase.co` for the same deployment. Keep the existing PostgreSQL `DATABASE_URL` separately. |
| `CRM_SUPABASE_SECRET_KEY` | Supabase project secret API key (`sb_secret_…`) or legacy service_role key for Auth administration. Treat it as privileged. A publishable/anon key cannot do this. |
| `RESEND_API_KEY` | The domain-restricted sending key. This Web Service is the only place that needs it. |
| `RESEND_FROM_EMAIL` | Bare address on the verified domain, e.g. `accounts@mail.example.org`. The application adds the SRU Buddy display name. |
| `RESEND_INVITE_TEMPLATE_ID` | Published invitation template ID. |
| `RESEND_RESET_TEMPLATE_ID` | Published password reset template ID. |
| `CRM_CLEANUP` | Keep `false` through testing. Follow [data controls](118-admissions-crm.md#administrator-access-and-deletion) before opting in. |
| `CRM_EMAIL_AUTH` | Initially `false`. Set to `true` once both services, SQL and the above settings are ready. |
| `APP_ENV` and `APP_DEBUG` | `production` and `false` respectively. |

Deploy the same reviewed commit on the Web Service and the `srubuddy` Static Site. The static build still uses its public `VITE_API_BASE_URL` and `VITE_ADMIN_PATH`. The route is discoverable and provides no authorization. Allow the exact frontend HTTPS origin in CORS. Keep TLS and the trusted reverse proxy configured so Uvicorn sees HTTPS for staff requests. A 403 with “Use HTTPS for staff access” calls for checking proxy settings, including `FORWARDED_ALLOW_IPS` for trusted peers. Avoid accepting forwarded headers from arbitrary clients. Verify `TRUSTED_PROXY_HOPS` for the deployed ingress.

Enable the email provider in Supabase Auth. If the Auth project is dedicated to these staff accounts, disable public registrations. Review the impact on other applications first. A Supabase identity alone grants no CRM privileges. A pre-existing verified identity must supply its current password on enrollment. A CRM password reset updates that same Supabase identity across applications. Prefer a dedicated Auth project when identities must be isolated.

## First sign-in and verification

1. Save and deploy. Check `GET /api/v1/crm-auth/mode` over HTTPS returns `{"email":true}`. Confirm the shared key is rejected. Remove obsolete shared secrets and the legacy staff registry once cutover is confirmed. Protect against rolling back to a build with legacy keys enabled.
2. Open the staff page directly in a new tab. Select **First sign-in or forgot password?** and enter the configured owner email. The response is deliberately the same for unknown addresses. Verify the message in Resend and the inbox. Follow the most recent link on the expected domain, set a unique password of at least 12 characters and at most 72 UTF-8 bytes, enroll the manual setup key in a trusted TOTP app and enter its six digits. Store an encrypted recovery copy of the setup key. Avoid shared devices.
3. Wait for the next 30-second authenticator code and sign in. A code is accepted once across setup, sign-in, staff changes and permanent cleanup. Keep clocks synchronized. Verify one primary owner under **Staff access**. Changing the owner environment value later cannot create another owner or transfer control.
4. After the initial owner is verified, invite a trusted second Super Admin if needed. Test an assigned-only account with synthetic records. Verify it sees only assigned students, lacks staff controls and loses access after suspension. Test password reset and sign-out on all devices. Check that student chat still works.
5. If setup fails, check deployment versions, origin, clock, sender, template publication, API key permissions and Resend events. Each new request replaces previous links. A pending invitation may be resent. Revocation cancels current links and sessions. Suspend an account to prevent future sign-ins and requests. For a lost authenticator, use the secured backup or a separately verified operator recovery process. Password reset retains MFA. There is no built-in bypass. Losing the encryption key prevents authentication. Rotate it only with a tested re-encryption or re-enrollment plan.

## Roles

| Role | Scope |
| --- | --- |
| Super Admin | Full CRM including inviting other Super Admins, editing roles, suspending staff, resetting by email, transferring assignments, security history, private exports and gated cleanup. The primary owner cannot be suspended or demoted. |
| Admin | Students, chats, follow-ups, reports, feedback, knowledge, settings and masked exports. |
| Manager | Students, chats, follow-ups, reports, feedback and masked exports. |
| Counsellor | Assigned students only, their timeline, recent conversation and follow-up notes. |
| Analyst | Aggregate reports and their CSV downloads. |
| Custom | Select modules. Assigned-only access is exclusive. Masked student or chat exports require the relevant module. Staff administration, private exports and deletion remain reserved. |

Treat student, chats, follow-up, knowledge and settings permissions as sensitive. Team names are labels. They do not restrict row access. Sign-in history is available under **My security**. Privilege changes invalidate sessions. Sessions last at most four hours and a reload requires a new sign-in. Browser storage does not persist staff tokens.

## API

All paths are relative to `/api/v1`. Staff sessions are opaque tokens in `X-Admin-Key` over HTTPS. The server checks the current membership and grants at each protected request. Unknown admin handlers are denied. Keep tokens, ticket URLs, passwords, authenticator seeds and codes out of logs.

| Method and path | Purpose |
| --- | --- |
| GET `/crm-auth/mode` | Select email or legacy sign-in. |
| POST `/crm-auth/request` | Request first setup or a reset by email. Rate limited, generic 202. |
| POST `/crm-auth/link` | Validate a ticket without consuming it. Enrollment returns a temporary authenticator setup key. |
| POST `/crm-auth/activate` | Consume ticket with password and fresh TOTP. Revoke sessions. |
| POST `/crm-auth/login` | Email, password and TOTP to a short-lived CRM session. |
| GET `/admin/crm/permissions`, `/admin/crm/session/log` | Current permissions and personal security events. |
| POST `/admin/crm/session/logout` | Revoke this session or use `?everywhere=true`. |
| GET or POST `/admin/crm/access` | Super Admin panel or MFA-protected action. Actions are invite, resend, reset, edit, suspend, restore, revoke, role and transfer. |
| GET `/admin/crm/directory` | Eligible assignees for student managers. |
| GET `/admin/crm/assigned` | Current user's assigned roster. |
| GET or POST `/admin/crm/assigned/{lead_id}` | Read an assigned record or append a follow-up note. |

Supabase Auth handles password storage. The backend stores hashes of random tickets and sessions, and encrypts TOTP seeds using Fernet from cryptography. The email-validator dependency validates addresses. No service credentials are returned to the client. For regression testing, use an empty, migrated disposable PostgreSQL database as `CRM_TEST_DATABASE_URL` with `pytest -q tests/test_staff_access.py`. The provider calls are simulated. Run `npx playwright test staff-access admissions-crm` from the frontend.
