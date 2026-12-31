# Leads for SR University's own CRM

Date: 31 Dec 2026

The CRM team gave SRU Buddy a "publisher" account in the university's CRM (crm.sru.edu.in). SRU Buddy can add a lead
there and gets back the lead's reference and a sign-in link for the applicant, who finishes the application and pays on
the university's own pages. No payment passes through SRU Buddy. This CRM is not the staff console at crm.srubuddy.in.

**Status:** the connection works. On 31 Dec 2026 the real CRM saved one test lead with the owner's own details, sent by
`create_lead`. The chat does not use it yet, so no student's details are sent.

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
| `course` | required, the **exact** course name of the CRM (list below) |
| `city` | optional |
| `state_code` | required for an Indian number, the CRM's own code (below); not sent for other countries |
| `utm_source` | always `SRU_Buddy` |
| `utm_medium` | `lead-form` |

## What the answer means

| The CRM's answer | SRU Buddy |
|---|---|
| One lead saved, with its reference | saved: `publisher_lead_id` is kept exactly as returned; `system_id` (such as `SRU27…`) finds the lead in the CRM |
| HTTP 200 with "0 saved", or HTTP 4xx | not saved: the CRM's reason, without personal details |
| No connection | not saved: nothing was sent |
| Answer lost, HTTP 5xx or unreadable | **may be saved**: look in the CRM before sending the lead again |

A lead is sent once and never repeated automatically. The CRM cannot recognise a repeated request, so a second try could
create a second lead.

`direct_login_url` opens the applicant's own account on applicant.sru.edu.in. Treat it like a password: show it only to
that applicant, never log it or show it in a list. It is dropped when it is not an https page of sru.edu.in.

## Exact course names

The example in the CRM team's document, "Bachelor of Science (B.Sc.)", is refused: "Invalid Course Name". The names below
are the course menu of the public form on admission.sru.edu.in, which uses the same CRM (read on 31 Dec 2026).
"B.Tech. (CSE)" was accepted; the others have not been tried.

| Programme on the fee card | Course name in the CRM |
|---|---|
| `btech_cse` | `B.Tech. (CSE)` |
| `btech_ai_robotics` | `B.Tech. in AI and Robotics` |
| `btech_ece` | `B.Tech. in ECE` |
| `btech_eee` | `B.Tech. in Electrical and Electronics Engineering` |
| `btech_mech` | `B.Tech. in Mechanical Engineering` |
| `btech_civil` | `B.Tech. in Civil Engineering` |
| `btech_biotech` | `B.Tech. in Biotechnology & AI` |
| `btech_food_tech` | `B.Tech. Food Technology` |
| `btech_engg_physics` | two courses: `B.Tech. in Engineering Physics with AI, Robotics & Space`, `B.Tech. in Applied Chemistry in AI, NanoRobotics & Drug Discovery` |
| `btech_iep` | `International Engineering Program (IEP)` |
| `bsc_agri` | `B.Sc. (Agriculture)` |
| `bsc_cs` | `B.Sc. Computer Science (Hons.)` |
| `bsc_maths_ai` | `B.Sc. (Hons.) in Mathematics and AI` |
| `bsc_physics` | `B.Sc. Physics` |
| `bsc_chemistry` | `B.Sc. Chemistry` |
| `bsc_hospitality` | `B.Sc. in Hospitality and Event Management` |
| `bdes` | `B.Des` |
| `bba`, `bba_specialised` | `BBA` |
| `bca` | `BCA (Hons.)` |
| `bcom` | `B.Com.` |
| `mba` | `MBA` |
| `mba_agri` | `MBA in Agri Business Management` |
| `mca` | `MCA` |
| `mtech` | `M.Tech.` |
| `msc` | two courses: `M.Sc. (Computer Science)`, `M.Sc. (Agriculture)` |

## State codes

The CRM uses the codes of `backend/app/sru_agent/home_states.py` (Telangana is `TG`) except these:

| State | CRM | home_states.py |
|---|---|---|
| Chandigarh | `CD` | `CH` |
| Dadra and Nagar Haveli and Daman and Diu | `DN` or `DD`, two entries | `DH` |
| Nagaland | `NG` | `NL` |
| Odisha | `OR` | `OD` |
| Uttarakhand | `UT` | `UK` |

## Needed before students' details are sent

From the CRM team:

1. What happens when the same mobile number or e-mail address is sent twice.
2. The daily limit of leads.
3. What the applicant sees behind the sign-in link, how long it works, the application fee and whether a discount applies.
4. Which messages the CRM sends to a new lead.
5. Notice before a course name changes: a lead with an old name is refused.

In SRU Buddy:

- The CRM requires an e-mail address. The chat asks for name and mobile number only, and an address is never made up, so
  the student has to give it (the form of [the application preview](97-online-application-preview-dec-2026.md) has it).
- The student's consent, an entry in [DATA_PRIVACY.md](../security/DATA_PRIVACY.md), and a place for the reference and
  the result beside the lead in the staff console.

Later changes of a lead go to the same address with `publisher_lead_id` and only the changed fields. Each attempt, also a
change, counts towards the daily limit. After an application or payment, the course can be changed in the CRM only.
