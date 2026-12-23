# Counsellor queue and placement review

19 December 2026, updated 23 December 2026

## Admissions workflow

Open **Follow-ups** in the staff dashboard. The queue shows the oldest open questions first. Each question has its own owner, age and activity times in IST. **Assign** accepts a counsellor name. The shared admin credential authorises access. The owner is a staff-entered label and does not verify an individual’s identity.

1. Assign the question to a counsellor.
2. If university confirmation is needed, select **Await university** after forwarding the question. Record **University replied** when the response arrives.
3. Call the student. Select **Mark student reached** only after successful contact. Direct callbacks can go from assigned to reached.
4. Select **Resolve**. The resolved list displays only the final four digits.

The dashboard records staff actions. It does not send email, initiate calls, forward a message to a department or promise a response time. Use the existing lead cancellation process if the student withdraws. Withdrawn requests disappear from all staff queue views on refresh. Reload before dialling if the page has been open for a while. Automatic refresh runs every minute.

Each student sees a voluntary callback offer for a university detail that SR University hasn’t confirmed. The reply says so plainly (“SR University hasn’t confirmed …”) and never says “awaiting confirmation”: nothing reaches the university until staff forward the question (decision D1, 20 December 2026). A new offer requests only missing name and mobile fields, uses a masked number and requires explicit submission. English, Hindi and Telugu have local form labels, errors and dismissal controls. Hindi and Telugu also support Latin script. Only a saved request receives confirmation.

## API and storage

Both endpoints require the existing X-Admin-Key header. Responses use Cache-Control no-store. Never put credentials or contact details in query strings.

| Endpoint | Behaviour |
| --- | --- |
| GET /api/v1/admin/follow-ups | Optional status, owner, page and size. Status defaults to open. Other views are unassigned, assigned, waiting, ready, reached, resolved and all. Page sizes range from 1 to 50, default 10. Counts use the owner filter. Topics cover all owners. |
| PATCH /api/v1/admin/follow-ups/{id} | Send action, the current integer version and `staff`, the name of the person at the screen. Use assign with owner, or wait, reply, reach or resolve. `topic` corrects a mislabelled request and `note` adds a private note; both need a note and a name. A stale version, closed request or invalid transition returns 409. Missing and withdrawn requests return 404. Reload before retrying. |
| GET /api/v1/admin/reviewed-answers | The latest reviewed answers: draft, approved, withdrawn, and whether each one is live today. |
| POST /api/v1/admin/reviewed-answers | Save a draft with topic, question, answer, source, scope, the university owner, first and last day, and the staff name. |
| PATCH /api/v1/admin/reviewed-answers/{id} | `approve` or `withdraw`, with the current version and the staff name. |

Apply Alembic revision o5p6q7r8s901 before serving the queue and p6q7r8s9t012 before serving history and reviewed answers (it only adds). The Supabase installation script includes the same schema and idempotent backfill. The new counsellor_followups table uses row-level security, a cascading lead reference and a partial unique index on open lead, topic and question. Staff activity times use timezone-aware timestamps. Lead and task writes commit together. The migration imports outstanding consented chat callbacks from update_questions on new leads. Historical questions without reliable categories use Other enquiries. A downgrade drops the task table and its history. Back up staff data first.

The public leads endpoint discards queue-specific metadata. Only confirmed in-chat questions enter the workflow. A repeat on an open lead preserves distinct questions and coalesces the same open question. After resolution a new request can start a fresh task.

### History and reviewed answers (23 December 2026)

- The page asks for “Your name” once and writes it beside every change. It is typed by staff and does not prove who they are.
- Each request shows the student’s question, what came before it, what SR University has not confirmed and the language of the chat. Filters by topic, age and counsellor stay after a refresh.
- A staff note is private and never becomes an answer. A reviewed answer is written on purpose, with a source and dates, and needs approval. Buddy uses it only for the same question and only between its dates. An expired or withdrawn answer stops at once.
- The topic table counts four different things: gaps, offers, requests and students reached.

**Unanswered topics** counts offers on non-superseded student messages and consented questions created in the last 30 days. Only controlled topic labels are aggregated. Raw messages and phone numbers never enter the topic breakdown. General callback requests are excluded. Resolved tasks still count. Older backfilled tasks may lack a matching recorded offer. These counts measure questions, not unique students or conversion rates.

## Conversation audit

The expanded December review covered **400+ messages** (444 total, with 222 student questions and 222 replies). A local replay of the 222 questions used a synthetic profile, disabled lead writes and a scripted model. The transcript and the individual review notes remain outside the repository. This exercise checks routing. It cannot certify the answers a live model would generate.

An earlier review also covered a separate Mechanical Engineering journey. Its original replay ran 167 student turns in order with a synthetic profile and scripted provider. The merged starting point made 126 scripted calls. The revised local replay made 87, including zero for the last 32 turns. These figures describe routing, not production latency or factual accuracy. The live evaluation uses the repository’s separate golden set.

| Student turn | Behaviour |
| --- | --- |
| Explore UG & PG programmes | Show current study-level counts and the interactive programme picker. |
| Mechanical branch, Internships, full placement, highest package | Retain the placement branch separately from a fee estimate. Show the dated average, internship count, academic profile and recruiters. Keep the branch high separate from the university record. |
| All placement streams | Show all ten programme groups. The computed sum is 2,530 academic entries. CSE includes its specialisations once. ECE combines 323, 32 and 18 once, for 373. No hiring rate is inferred. |
| AI & ML | Ask for CSE or ECE and show the selected stream’s own score groups. Keep the exact differing score columns for MBA, BBA, MCA and Agriculture. |
| Distinct students placed or median | Offer a consented follow-up when unconfirmed. Never substitute enrolment, offers or internship counts. |
| CSSP, technical skills, corporate skills | Keep the training context and offer the other skill areas. |
| SRiX and funding | Distinguish the 2026–27 brochure’s registered startups, raised funds, disbursements and jobs from the earlier presentation. |
| Incomplete concession reply | Keep the category selection open without inventing a fee or opening a callback. |
| Repeated drawing prerequisite or off-catalogue intake query | Keep the unconfirmed requirement consistent and offer a follow-up. |
| Explicit new chat | Use the existing start-fresh action. Ignore a delayed contact replay from the previous chat. |

The supplied extract agrees with all ten academic tables and seven recruiter groups in the PR. See [the brochure evidence notes](106-placement-brochure-2026-27.md) for page 2 discrepancies. Do not change disputed person-to-employer associations without CSSP confirmation. The calendar year of the highest package differs from the graduation year. A logo is not proof of hiring.

### Visit requests

A standalone typed request to book or schedule a campus visit shows the verified admissions contact card. It cannot reserve a slot, initiate a callback or collect a number by itself. A supplied date, contact details, a cancellation or a second question still goes to the corresponding existing flow. The student can explicitly request a callback separately.

## Follow-up checks for 20 December 2026

- A drive cutoff, recruiter score or CRT attendance percentage is separate from an admission result. The shared details parser filters drive-only scores before profile or fee intake can save them. Explicit school results and ordinary answers to a marks question still use the fee engine.
- University-wide reports and single statistics can follow a branch enquiry. Keep the student’s programme for later and omit it from the university-wide answer. A branch question still needs its own evidence. The CSSP answer must distinguish academic table counts from hiring outcomes.
- The school scholarship flow explains the switch from a diploma discussion to a 10+2 check. It does not apply a school scholarship to lateral entry.
- Run `tests/test_placement_context_december.py` with the existing placement and study suites. The browser release journey checks that Reset Chat keeps the local contact, changes the session and drops the old placement branch. Repeating the same consent payload must leave a single staff task in the disposable database.

## Verification and release

Use a disposable PostgreSQL and Redis instance, apply migrations, and run the backend test suite. The browser release suite uses a scripted model, loopback origins and an ephemeral admin key. It verifies the mobile placement journey and a consented callback through resolution. The production build lazy-loads the fee-plan renderer. Run the frontend lint, tests, build, browser suite and release suite after changes.

After an authorised deployment, verify one consented callback and one declined offer using an approved test identity. Verify live wording in Hindi and Telugu with a native speaker. Admissions should review recurring university questions with the relevant departments before supplying dates, policy details or service commitments.

### Mixed student questions

Read school marks separately when the same message also mentions a recruiter cutoff, campus hiring or attendance. Asking about fees alongside a drive does not turn a recruitment score into a school result. A public highest-package employer question can include a year. Use the employer and package recorded for that year. A programme or unknown year must never inherit the overall high.
