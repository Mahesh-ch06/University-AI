# SRU Buddy email library

SRU Buddy creates each message on the backend. Resend receives the finished subject, HTML, plain text and inline PNGs for delivery. The repository holds all template defaults, artwork and layout. Supabase stores only the fields a Super Admin changes, plus revision metadata. Deploy the same version of the frontend and backend. Existing Resend template IDs can be removed after cutover.

## Set up the sender

1. Complete [staff access setup](119-crm-staff-access.md), including the two incremental SQL upgrades if starting at `q7r8s9t0u123`. From `r8s9t0u1v234` apply only [crm_email_library.sql](../supabase/crm_email_library.sql). Code defaults can still send on the staff-only schema. Publishing needs `s9t0u1v2w345`.
2. Check [Domains in Resend](https://resend.com/domains). For verified `srubuddy.in`, choose `accounts@srubuddy.in`. If only `mail.srubuddy.in` is verified, use e.g. `accounts@mail.srubuddy.in`. Keep click and open tracking off for account mail. Restrict your sending key to this domain.
3. In **Render → university-ai-luwe → Environment** set `RESEND_FROM_EMAIL` to the bare address and `RESEND_API_KEY` to the sending key. Save and deploy. Keep the key on the FastAPI Web Service only. There is nothing to upload to Resend. You can use your personal email for the Resend dashboard and the initial CRM owner separately.
4. With the example sender, recipients see **SRU Buddy <accounts@srubuddy.in>**. The first setup link goes to the configured owner. Invitations and resets go to the relevant staff member. Sign-in emails never contain a password. Replies use the sender address, so arrange forwarding or a mailbox with your mail host if needed.
5. After first sign-in, open **Staff access → Email templates**. Check **From**, choose a staff template and select **Send test to me**. Confirm with a fresh authenticator code. Tests include a banner in the message and no setup or reset ticket. Verify arrival, images and sender in the inbox. Check Resend for delivery status. A configured sender or an accepted request alone cannot prove inbox delivery.

## Edit in the dashboard

- Search all 32 designs, filter by category and switch between desktop and phone previews. Samples use fictional data and disabled links. **Download HTML** and **Copy HTML** include the images as data URLs and keep placeholders for reuse. These exports are snapshots.
- Choose **Edit template** to change the subject, heading, message, note or button text. Keep staff subjects plain. The server controls URLs and identity rows. Use only the listed text fields, for example `{{Name}}` and `{{Role}}`. Keep `{{Update}}` in the Staff update message. Never put secrets or personal records into saved copy.
- Select **Update preview**, review the sample and enter a fresh authenticator code. **Save template** affects future staff messages. **Save draft** updates an admissions preview only. Concurrent changes are rejected. Reopen the library to review the latest version.
- Choose a previous version or **Restore defaults**, preview and save again. This appends a revision. The last 50 revisions are available in the editor. Fields without overrides follow current code defaults, including when reviewing older versions. Use Git history for previous code and artwork.
- Staff messages cover invitations, password recovery, sign-in details, activation, password changes, account edits, staff updates, suspension, restoration, revoked sessions and assignment transfers. You may pause automatic activation confirmations, account edits and transfers. Security messages cannot be switched off here.
- The 21 admissions designs support preview, editing and export. No student messages are sent. They require verified recipients, approved data and the conditions listed on each design before enabling delivery.

## Edit the source

In [backend/app/services/mail](../backend/app/services/mail), edit the following files and redeploy the backend.

| File | What it controls |
| --- | --- |
| `layout.html` | Shared HTML, mobile rules, colors, spacing, header, banner, actions and footer. Keep the Python string.Template slots such as `$heading`, `$rows` and `$url`. Use `$$` for a literal dollar sign. |
| `row.html` | One table row with `$label` and `$value`. |
| `staff.json` | Wording, subjects and trigger descriptions for the 11 staff emails. Keep the event keys stable. |
| `admissions.json` | The 21 admission designs, fields, rows and fictional sample data. Keep the array order stable because the index identifies saved drafts. |
| `assets/sru.png`, `assets/book.png`, `assets/buddy.png` | Replace the PNGs with your artwork. Keep filenames or update the matching double-quoted `src="cid:filename.png"` references in the HTML. |

[mail_catalog.py](../backend/app/services/mail_catalog.py) escapes substitutions, generates plain text, includes matching images by Content-ID and builds the library. No remote image server is needed. [mail_versions.py](../backend/app/services/mail_versions.py) merges saved changes with defaults. Restore defaults if an existing override hides a code change. [staff_delivery.py](../backend/app/services/staff_delivery.py) calls the Resend SDK with bounded retries and one idempotency key for the same send. Resend processes the rendered message, including any one-time link. Restrict dashboard access.

## API

These paths are relative to `/api/v1/admin/crm` and require a Super Admin session.

| Method | Resource | Result |
| --- | --- | --- |
| GET | `/mail` | Designs, current and default copy, image data, revision and edit availability |
| GET | `/mail/{key}/history` | Recent versions with editor and timestamp |
| POST | `/mail/{key}/preview` | Validated sample HTML using the supplied copy |
| PUT | `/mail/{key}` | Save `content` with expected `revision` and fresh TOTP `code` |
| POST | `/access` | Action `test` with a staff `test_template` and fresh `code` sends to the signed-in Super Admin |

Use a disposable migrated PostgreSQL database for the [staff tests](119-crm-staff-access.md#api). The automated tests use simulated delivery.
