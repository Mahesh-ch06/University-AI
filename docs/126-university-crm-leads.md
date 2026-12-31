# Registering with SR University from the chat

Date: 31 Dec 2026

A student fills in one form in the chat. The details go to the university's own CRM (crm.sru.edu.in), which answers with
the student's number there and a sign-in link to their own application on applicant.sru.edu.in. The CRM team gave SRU
Buddy a "publisher" account for this. That CRM is not the staff console at crm.srubuddy.in.

**Payment is not part of it.** The CRM team has not set it up for SRU Buddy yet (the owner, 31 Dec 2026). The form says
nothing about paying or an offer, and SRU Buddy never takes card or UPI details. What was started is on the branch
`feat/application-payment-on-hold`: unfinished, untested and not to be merged as it is.

## What a student sees

1. A button **Register with SR University** under the newest answer that leads to admission: a fee, or an answer that
   names admission.sru.edu.in. The full-page chat also has it in the side menu. Nothing opens by itself.
2. One form: programme (the one of the latest fee), full name, mobile number, e-mail address, state, city, and a consent
   box that starts empty.
3. **Check your details**, then **Register**.
4. **You're registered**, with the number in the CRM and **Open my application**, which opens the student's own
   application in a new tab. From then on the button reads **Continue my application**.

| How it ended | What the student reads |
|---|---|
| `registered` | the number and the way to the application |
| `already_registered` | the CRM knows this mobile number: sign in with e-mail and password at applicant.sru.edu.in |
| `refused` | the CRM did not take the details: change them, or use the university's own form |
| `unclear` | no clear answer: try again in a minute, which is safe |
| `unavailable` | registration is not possible from the chat now: the university's own form |

The form takes Indian mobile numbers. A student abroad gets a link to the university's own form. The CRM would take
other countries' numbers too (`phone_code`), but nobody has tried it.

## On or off

Registration is open when both are true:

- `UNIVERSITY_CRM_TOKEN`, the publisher key from the CRM team, is set on the Render Web Service. Never write it in code,
  documents, a pull request or a chat. If others have seen it, ask the CRM team for a new one.
- The switch **Register with SR University in the chat** is on (staff console, **Agent control**; `registration_enabled`
  in the settings, on by default).

When it is closed the button and the menu entry are not there, and nothing is sent.

## Parts

| Part | File |
|---|---|
| The form | `frontend/src/components/registration/`, `frontend/src/services/registration.ts`, `frontend/src/utils/registrationForm.ts` |
| Routes and limits | `backend/app/api/v1/registration.py` |
| One registration from start to end | `backend/app/services/registration.py` |
| The call to the CRM and its safety rules | `backend/app/services/university_crm.py`, `backend/app/schemas/university_crm.py` |
| Course names, states and cities of the CRM | `backend/app/services/university_crm_lists.py` with its two `.json` files |
| Tests, all against a stand-in | `backend/tests/test_registration.py`, `backend/tests/test_university_crm.py`, `frontend/scripts/test-registration-form.mjs`, `frontend/e2e/registration.spec.ts` |

| Route | Use |
|---|---|
| `GET /api/v1/registrations/options` | whether it is open, the menus, the consent text |
| `GET /api/v1/registrations/cities/{state_code}` | city names to suggest |
| `POST /api/v1/registrations` | register: `name`, `mobile`, `email`, `course`, `state_code`, `city`, `consent: true` |
| `POST /api/v1/registrations/continue` | the sign-in link again, for the browser that registered |

## Rules

- **Our own lead first.** The details are saved as a lead of SRU Buddy before anything is sent, so the admissions team
  has them whatever the CRM answers.
- **Consent.** Nothing is sent without it. Only the form can send: the AI model has no tool for it.
- **One attempt at a time per mobile number**, also from two tabs. Six attempts a day per browser and per number, and the
  lead form's limits per network. Every attempt counts towards SRU Buddy's daily limit in the CRM.
- **The sign-in link works like a password**, and it works again and again. It goes only to the browser that registered,
  on request again for 7 days. It is never stored, logged or shown to staff. A new chat drops it from the page; "Not
  {name}?" ends the way back on the server too.
- **A lead is sent once** and never repeated by the server. When the answer is lost the student may try again: the CRM
  refuses a number it already has, so there is no second lead.
- **One address only**, over https, without redirects. The log holds the outcome, never personal details.

## Table

`university_registrations` (migration `u1v2w3x4y567`), one row per mobile number: `phone`, `email`, `course`,
`session_id`, `lead_id`, `status` (`sending` or a result above), `reference` (the CRM's own id for later changes),
`system_id`, `reason` (for staff, without personal details), `created_at`, `updated_at`. Row Level Security is on
without policies. A row goes with its lead.

## Staff console

- **Leads:** the request type **Registration**, also as a filter. The filter finds a student who asked for a call as well.
- **Details:** "University registration" with the result, the number in the CRM (such as `SRU27…`), the course and, when
  it did not work, the reason. The activity list has an entry too.
- "No clear answer from the CRM" means the lead **may** be there: look for the mobile number in the CRM.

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
| `utm_medium` | always `chatbot`: the CRM team lets us choose it |

## What the answer means

| The CRM's answer | SRU Buddy |
|---|---|
| One lead saved, with its reference | registered: `publisher_lead_id` is kept exactly as returned; `system_id` finds the lead in the CRM |
| "already registered" | the CRM has this mobile number, from SRU Buddy or from elsewhere |
| HTTP 200 with "0 saved", or HTTP 400, 409 or 422 | refused: the CRM's reason, without personal details |
| No connection, or the key or the daily limit refused | unavailable: nothing was saved |
| Answer lost, HTTP 5xx or unreadable | unclear: it **may** be saved |

`direct_login_url` is dropped when it is not an https page of sru.edu.in. Later changes of a lead go to the same address
with `publisher_lead_id` and only the changed fields. Each attempt, also a change, counts towards the daily limit.

Seen with the owner's test lead on 31 Dec 2026: the CRM saved it, returned the same link on every change, took `chatbot`
as the medium, and refused the same mobile number a second time.

## Exact course names

The example in the CRM team's document, "Bachelor of Science (B.Sc.)", is refused: "Invalid Course Name". The names below
are the CRM team's own list of 31 Dec 2026, 27 courses, and the same as the menu of the public form on
admission.sru.edu.in. "B.Tech. (CSE)" was accepted; the others have not been tried. When the CRM team renames a course,
change `university_crm_lists.json`: a lead with the old name is refused.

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

The CRM team's list of 31 Dec 2026 has 37 entries. The codes are those of `backend/app/sru_agent/home_states.py`
(Telangana is `TG`) except these:

| State | CRM | home_states.py |
|---|---|---|
| Chandigarh | `CD` | `CH` |
| Dadra and Nagar Haveli and Daman and Diu | `DN` or `DD`, two entries | `DH` |
| Nagaland | `NG` | `NL` |
| Odisha | `OR` | `OD` |
| Uttarakhand | `UT` | `UK` |

The CRM team also sent a list of countries with three-letter codes. The CRM's API has no field for a country, so nothing
uses it.

## To ask the CRM team

1. The daily limit of leads for SRU Buddy.
2. Which messages the CRM sends to a new lead, and how the student gets a password for applicant.sru.edu.in.
3. Notice before a course name changes.
