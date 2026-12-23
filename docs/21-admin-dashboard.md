# Admin Dashboard

See the [admissions dashboard, filters and data controls](118-admissions-crm.md).

## Documents
- Upload
- Validate
- Process
- Reindex
- Activate/deactivate
- View metadata
- View ingestion errors

## Operations
- View service health
- View ingestion jobs
- View feedback
- View aggregate usage/latency

## Conversation Audit & Model Improvement
- View all user chat conversations with search, pagination, and feedback filtering (All chats / Helpful / Not helpful / No feedback)
- Inspect full conversation dialogue threads including user questions, AI responses, model metadata, and retrieved source citations
- "Save as approved answer" stores a checked question-and-answer pair in the `verified_exemplars` collection (ChromaDB +
  PostgreSQL). SRU Buddy retrieves it as a reference when a similar question comes in; it does not retrain the model.
- Export conversation logs for offline fine-tuning and benchmark evaluation
- Prune/delete test or spam conversations

Access to user conversations requires authorization via `X-Admin-Key`.


## Hostel Interest & Regional Insights (Dec 2026, docs/74)

Admin > Leads > "Hostel & regions" view (the list opens first; see Dashboard layout below): unique hostel-interested students, from Telangana, other states / UTs, Outside India,
states represented, not provided and the state completion rate; a schematic tile map of India (select a tile to
filter the leads), the top states and Telangana vs out-of-state, for the last 7 or 30 days, all time or custom dates.
The leads table shows each lead's home state and hostel interest (with their times); filters for home state, hostel
interest and dates apply to the table and to Export CSV, which has the four new columns.

## Language & Regional Insights (Dec 2026, docs/75)

Admin > Leads > "Languages" view: students who chose a language, chatting students without a choice, students
who chatted, preference changes; preferred languages (chosen) beside languages detected in messages (automatic),
reply script (English letters vs native), mode (adapt vs locked), preference changes and their source, reply
languages per day (top three + Other, table view, hover values), language by home state with search; filters for
7 / 30 days / all time / custom dates, language and home state; CSV export. Only database rows are shown: nothing is
estimated or filled in. The leads table shows the chosen language and script with its date, and the detected
language labelled as detected; a Preferred Language filter reaches the list and the CSV. Language is never used to
infer ethnicity, religion, culture or admission suitability.

## Dashboard layout and wording (Dec 2026 UX pass)

Frontend only: no API, database or chat-answer change, and nothing was removed.

- **Leads** opens on the list. Three views sit in a tab switch at the top: Leads (with the count), Hostel & regions,
  Languages. Selecting a state tile in Hostel & regions filters the list and switches back to it.
- Four KPI cards with plain captions: All leads (students who shared a mobile number), From the chat, From the fee
  calculator, New today.
- Search and every filter carry a visible label (Programme, Lead source, Admission status, Home state, Hostel interest,
  Preferred language, Captured from, Captured to). "Clear filters" appears when any filter is set. On phones (720px and
  narrower) the filters fold behind a "Filters" button that shows how many are active.
- The leads table has eight columns (Student with phone, e-mail and follow-up; Programme with score; Source; Home state
  / hostel; Language; Captured; Status; Actions) and fits a 1280px laptop without sideways scrolling: Inspect and
  Live sit one above the other. On phones each lead is a card.
- Source shows what the student asked for (Callback request, Campus visit, Fee details, Fee calculator, Number saved,
  Chat contact). Captured shows the page the lead came from as a link, the first page of the visit when different, and
  what sent the student (campaign, referring site, website widget). Leads with no name show "Name not given". See
  `docs/114-lead-capture-and-source-dec-2026.md`.
- Dates use the Indian order (20 Dec 2026); times keep "am"/"pm" on the same line.
- Ratings read "Helpful" / "Not helpful" with an icon, never emoji alone. Feedback shows a 220-character answer preview
  with "Show full answer".
- Status pills are sentence case with darker text for contrast in light and dark themes.
- The "wants to talk to a counsellor now" alert is a full-width bar under the header, announced politely to screen
  readers, with its countdown hidden from them.
- The phone tab strip fades at the edge that has more tabs, so it is clear it scrolls. When the section changes, the
  open tab is centred in the strip, clear of the fade (before, it stopped at the edge with its end under the fade), and
  the strip no longer jumps back while the admin scrolls it.
- Student chats on phones (560px and narrower): the search box takes the full width, the feedback filters wrap under
  it and "Export all chats" sits on its own row. The search hint is "Search topic, mobile or session ID"; its label
  for screen readers still lists everything it searches.
- Overview: six KPI cards, a four-step guide ("How to improve SRU Buddy's answers") and the "Add an approved answer"
  form with labelled fields.
