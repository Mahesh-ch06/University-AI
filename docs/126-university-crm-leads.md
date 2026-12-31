# Leads for SR University's own CRM

Date: 31 Dec 2026

The CRM team gave SRU Buddy a "publisher" account in the university's CRM (crm.sru.edu.in). SRU Buddy can add a lead
there and gets back the lead's reference and a sign-in link for the applicant, who finishes the application and pays on
the university's own pages. No payment passes through SRU Buddy. This CRM is not the staff console at crm.srubuddy.in.

**Status:** the connection is ready. The chat does not use it yet, so no student's details are sent.

| Part | File |
|---|---|
| What is sent and what comes back | `backend/app/schemas/university_crm.py` |
| The call and its safety rules | `backend/app/services/university_crm.py` (`create_lead`) |
| Tests, against a stand-in | `backend/tests/test_university_crm.py` |

## Setting

`UNIVERSITY_CRM_TOKEN` is the publisher key from the CRM team. Set it on the Render Web Service only. Never write it in
code, documents, a pull request or a chat. Without it nothing is sent. If the key has been seen by others, ask the CRM
team for a new one; references of leads stay valid.

## What is sent

`POST https://api.sru.edu.in/publisher/save-leads` with the key in the `auth-token` header. The fields go in this order:

| Field | Rule |
|---|---|
| `name` | required |
| `email` | required, a valid address |
| `mobile` | required, 10 digits for India |
| `phone_code` | `91` unless another country is given |
| `course` | required, the **exact** course name of the CRM |
| `city` | optional |
| `state_code` | required for an Indian number, two letters; not sent for other countries |
| `utm_source` | always `SRU_Buddy` |
| `utm_medium` | `lead-form` |

## What the answer means

| The CRM's answer | SRU Buddy |
|---|---|
| One lead saved, with its reference | saved: `publisher_lead_id` is kept exactly as returned |
| HTTP 200 with "0 saved", or HTTP 4xx | not saved: the CRM's reason, without personal details |
| No connection | not saved: nothing was sent |
| Answer lost, HTTP 5xx or unreadable | **may be saved**: look in the CRM before sending the lead again |

A lead is sent once and never repeated automatically. The CRM cannot recognise a repeated request, so a second try could
create a second lead.

`direct_login_url` opens the applicant's own account. Treat it like a password: show it only to that applicant, never log
it or show it in a list. It is dropped when it is not an https page of sru.edu.in.

## Needed before students' details are sent

From the CRM team:

1. The list of exact course names for every programme on the fee card.
2. The list of state codes (Telangana: `TS` or `TG`; Odisha, Chhattisgarh and Uttarakhand also have two codes in use).
3. What happens when the same mobile number or e-mail address is sent twice.
4. The daily limit of leads.
5. What the applicant sees behind the sign-in link, how long it works, the application fee and whether a discount applies.
6. Which messages the CRM sends to a new lead.

In SRU Buddy:

- The CRM requires an e-mail address. The chat asks for name and mobile number only, and an address is never made up, so
  the student has to give it (the form of [the application preview](97-online-application-preview-dec-2026.md) has it).
- The student's consent, an entry in [DATA_PRIVACY.md](../security/DATA_PRIVACY.md), and a place for the reference and
  the result beside the lead in the staff console.

Later changes of a lead go to the same address with `publisher_lead_id` and only the changed fields. Each attempt, also a
change, counts towards the daily limit. After an application or payment, the course can be changed in the CRM only.
