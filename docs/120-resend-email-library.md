# SRU Buddy email library

Super Admins can open **Staff access → Email templates**. The library contains 11 staff messages and the 21 admissions drafts from the supplied gallery. It supports search, desktop and phone previews, template variables, HTML downloads and copy. The previews use fictional data with disabled links. Sending uses a template published in Resend. The CRM cannot edit the hosted template or read API credentials.

## Publish the staff layout once

1. Follow [staff access setup](119-crm-staff-access.md) for the database, staff URL, owner, encryption key and Supabase Auth. This feature uses the existing `r8s9t0u1v234` schema. Deploy both services from the same reviewed version. Check the static website serves `/email/sru.png`, `/email/book.png` and `/email/buddy.png` over public HTTPS.
2. Download **SRU-Staff.html** from the setup kit or from any staff preview. For a first deployment you can also export it from the backend folder with the command below. Check the three absolute image paths point to the canonical static website. The generator takes the hostname from `CRM_LOGIN_URL` and defaults to srubuddy.in.
3. Open [Resend Templates](https://resend.com/templates), choose **Create template** and drag in the HTML. Use your verified sender and a default subject such as *SRU Buddy staff access*. The backend supplies the specific subject for each event. Check all eight string variables below. Keep tracking off to protect links. Publish and copy the template ID.
4. On the Render FastAPI **Web Service**, set `RESEND_STAFF_TEMPLATE_ID` to that ID. Keep the domain-restricted sending key in `RESEND_API_KEY`, and a bare address on the verified domain in `RESEND_FROM_EMAIL`. These are backend settings. The static site hosts only public branded images. Save and deploy. The new ID takes priority. Until set, the two original template IDs can still serve invitations and password resets. Other staff notifications require the new ID.
5. Confirm first sign-in works. Use **Send test to me**, confirm with a fresh authenticator code and check both the Resend delivery event and inbox. The test sends the sign-in instructions to the current Super Admin. It never creates a recovery link. Check a new invitation and a reset with authorized test accounts. Confirm the button opens the expected staff URL and the ticket disappears from the address bar. Reusing a consumed link must fail.

```sh
python -c "from pathlib import Path; from app.services.mail_catalog import catalog; Path('SRU-Staff.html').write_text(catalog().master,encoding='utf-8')"
```

| String variable | Meaning |
| --- | --- |
| `HEADING` | Banner title |
| `STAFF_NAME` | Staff display name |
| `MESSAGE` | Introductory text and inbox preview |
| `ACCOUNT_EMAIL` | Sign-in email address |
| `ACCESS_ROLE` | Current staff role |
| `NOTICE` | Safety or next-step instructions |
| `CTA` | Button label |
| `ACTION_URL` | Server-generated button target |

The literal button link in the source is `{{{ACTION_URL}}}`. Do not hardcode a ticket, password, authenticator code, or real email address into the template. Check the [Resend import guide](https://resend.com/docs/dashboard/templates/create-template) and [variable guidance](https://resend.com/docs/dashboard/templates/template-variables).

## Which messages are sent

| Message | Recipient and condition |
| --- | --- |
| Account invitation | Pending staff or first owner setup. A single-use 24-hour link lets the recipient set a password and enroll an authenticator. |
| Forgot password | Active staff requesting recovery or selected by a Super Admin. A single-use 15-minute link requires the current authenticator. |
| Sign-in details | Selected active staff member. Contains the email, role and normal portal URL. |
| Staff update | A short plain-text message to one selected active staff member. Keep it free of private data. |
| Account activated or password changed | Sent after successful setup or reset, respectively. |
| Account updated | A Super Admin edits the active member's profile or assigned role. |
| Access suspended or restored | The affected previously activated member. A suspended account receives no sign-in link. |
| Sessions revoked | A Super Admin closes an active member's sessions and pending links. |
| Students reassigned | The recipient of a nonempty bulk transfer. Student details stay in the CRM. |

For a manual send, select the message and recipient, then confirm with a fresh authenticator code. Tests always use the current operator. Login links use the configured HTTPS page. A new invitation or reset replaces earlier links. Forgot password and First sign-in share a privacy-preserving endpoint. The account status selects the correct email and unknown addresses get a generic response.

## Safety and delivery records

`GET /api/v1/admin/crm/mail` returns the library only to a Super Admin. `POST /api/v1/admin/crm/access` accepts the additional MFA-protected actions `details`, `notice` and `test`. The server selects the recipient from the staff directory. A notice is limited to 500 characters. No arbitrary HTML, recipient list or user-supplied button URL is accepted. Invitations and resets use the existing ticket records. Other notices record the member, action, result and provider ID on acceptance in **Activity log**. An accepted request is not proof of inbox delivery.

Automatic notices run after the database change commits. Transient failures use bounded retries with an idempotency key. A worker restart can interrupt a background task. There is no durable mail queue or delivery webhook. Check Resend for bounces, failures and final delivery. A mail failure does not reverse a security change.

Admissions templates are available for review and export only. Every draft shows the condition from the original email map. Verified recipient, consent, accurate quotes and authoritative application, booking, invoice, settlement and decision events are needed before automating those sends. No sample amounts, dates or student names are sent.
