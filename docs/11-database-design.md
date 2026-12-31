# Database Design

[Staff schema and migration from q7r8s9t0u123](119-crm-staff-access.md#database-upgrade)

See the [CRM tables, migration order and retention rules](118-admissions-crm.md#database-upgrade).

The [email library](120-resend-email-library.md) stores Super Admin copy changes in `crm_mail_versions` at revision `s9t0u1v2w345`. Each row is keyed by template and revision and records the editor and timestamp. The backend reads the latest changes over the code defaults.

`crm_browsers` (revision `t0u1v2w3x456`) holds the staff browsers that gave an authenticator code in the last 14 days (`staff_access.REMEMBER`): a SHA-256 digest of a random token, the staff account and the two dates. See [staying signed in](119-crm-staff-access.md#staying-signed-in).

## Core tables

### users
- id
- name
- email
- role
- password_hash or external_auth_id
- created_at
- updated_at

### conversations
- id
- user_id
- title
- created_at
- updated_at

### messages
- id
- conversation_id
- role
- content
- model
- created_at
- metadata

### documents
- id
- title
- source
- document_type
- status
- created_at
- updated_at

### document_versions
- id
- document_id
- version
- checksum
- effective_date
- publication_date
- storage_location
- indexed_at
- active

### feedback
- id
- user_id
- conversation_id
- message_id
- rating
- comment
- created_at

Use migrations. Production startup does not create tables automatically; run
`cd backend && alembic upgrade head` during deployment. Set `AUTO_CREATE_SCHEMA=true`
only for local development against a disposable database. Add indexes based on actual query patterns.

### Performance indexes

The conversation history paths use these composite indexes:

- `conversations(session_id, updated_at)` for the sidebar's newest-first session listing.
- `messages(conversation_id, created_at, role)` for chronological conversation history.
- `messages(conversation_id, role, created_at)` for bounded user-message profile extraction.

They are created by the Alembic migration `g7h8i9j0k123_add_conversation_query_indexes`.


### v4.15.0: durable conversation state (no schema change)

The structured state of each conversation (open fee step, marks, programme, selections) is also kept in the existing
`user_memories` table, so a student who returns after Redis has expired continues at the same step:

| `memory_key` | `memory_value` |
| --- | --- |
| `cstate.<conversation id>` | `{"__pieces__": n}` (index row) |
| `cstate.<conversation id>#0` … `#n-1` | the state as JSON, in pieces of 240 characters |

Written in the background, one writer per conversation, the latest state always last (`memory._flush_state`);
read on a cache miss (`agent_profile_store.load_conversation_state`). Lead merging: a repeat callback / visit request
from the same mobile number (status `new`, < 7 days, same `metadata.request_type`) updates that `prospective_leads`
row and counts `metadata.repeat_requests` instead of inserting a second row. Only a repeat from the lead's own chat
(same `conversation_id`) updates its fields. A repeat from another chat, or with no chat, only fills in fields that
are still empty (anyone can type any mobile number); a different value is kept for staff instead: the name in
`metadata.repeat_name`, the chat in `metadata.repeat_conversation_id`, and programme, marks, home state, hostel interest
or a metadata key in `metadata.repeat_updates` (the latest such request). These `repeat_*` keys and
`last_requested_at` are written by the server only; a request that sends them has them dropped.

## Row Level Security (v4.18.0, migration `j0k1l2m3n456`)

Every table in `public` has Row Level Security enabled with no policies, and the Supabase API roles (`anon`,
`authenticated`) have no privileges on the tables. Supabase's REST API therefore cannot read or change any app data
with the public anon key. The backend connects to Postgres as the table owner, which RLS does not restrict, so the
API works as before. A database event trigger enables RLS on tables created later (where the role may create event
triggers; otherwise a new table's migration must enable it). The migration runs automatically when the API starts.

### verified_exemplars (migration `l2m3n4o5p678`)
- `id` (UUID PK)
- `question` (TEXT)
- `answer` (TEXT)
- `created_at` (TIMESTAMPTZ)
- `updated_at` (TIMESTAMPTZ)

Persists admin-approved Q&A exemplars in PostgreSQL so `auto_seed.sync_persisted_exemplars()` restores them into ChromaDB on ephemeral container restarts.

### prospective_leads: home state and hostel interest (migration `m3n4o5p6q789`, docs/74)
- `home_state` (VARCHAR(100), nullable): an approved name from `app/sru_agent/home_states.py` (28 states, 8 UTs,
  "Outside India")
- `hostel_interested` (BOOLEAN NOT NULL DEFAULT FALSE)
- `hostel_interest_at` (TIMESTAMPTZ): when the interest was first confirmed
- `state_captured_at` (TIMESTAMPTZ): when the student last gave their home state
- indexes `idx_leads_home_state (home_state)` and `idx_leads_hostel_interest (home_state) WHERE hostel_interested = TRUE`

Idempotent (`ADD COLUMN IF NOT EXISTS`), no data changed, RLS unchanged. The profile keeps the same values under
`agent.home_state`, `agent.hostel_interested`, `agent.hostel_interest_at`, `agent.state_captured_at` and
`agent.state_form_declined`; they are copied to the student's leads by mobile number.

### Adaptive language (migration `n4o5p6q7r890`, docs/75)

The student's language settings live in their profile (`user_memories`, `agent.` keys, `agent_profile_store.DURABLE_KEYS`):
`preferred_language` (BCP 47, e.g. `te`; absent = auto-detect), `preferred_script` (ISO 15924: `Latn` = English
letters, `Telu`, `Deva`, ...), `auto_language_switch` (false = locked), `language_preference_updated_at`,
`last_detected_language` (automatic, never a choice), `language_onboarding` (`completed` / `skipped`) and
`preferred_language_other` (a language typed under "Other"). Per conversation (`cstate.`): `active_conversation_language`,
`active_response_script`, `language_detection_confidence`, `language_override` (a temporary "Explain in English").
The profile is the source of truth; the browser keeps a copy only for the first paint.

* `prospective_leads`: `preferred_language VARCHAR(16)`, `preferred_script VARCHAR(8)`, `last_detected_language
  VARCHAR(16)`, `language_preference_updated_at TIMESTAMPTZ` (all nullable), index `idx_leads_preferred_language`.
* `turn_telemetry`: `detected_language`, `response_language`, `response_script`, `language_confidence`, index
  `idx_turn_telemetry_language (created_at, response_language)`. No message text is stored.
* `language_preference_events` (new): `id`, `session_id`, `previous_language`, `new_language`, `previous_script`,
  `new_script`, `auto_language_switch`, `source` (`onboarding` / `settings` / `chat`), `created_at`. RLS on, no policy,
  no rights for `anon` / `authenticated`. Deleted with the profile (`DELETE /api/v1/agent/profile`).

The same schema for the Supabase SQL Editor: `supabase/adaptive_language.sql` (idempotent, additive only).

### Staff follow-up history and reviewed answers (migration `p6q7r8s9t012`, docs/108 and 116)

Only adds, so the version before it also runs on this schema. Do not downgrade for a rollback: it would delete the history.

* `counsellor_followups`: `detail VARCHAR(500)` (what is not confirmed), `context VARCHAR(300)` (what came before the
  question), `language VARCHAR(24)`, `offer_id VARCHAR(32)` with a unique index: one offer gives one request.
* `counsellor_followup_events`: one row per staff change (`task_id`, `action`, `staff`, `old_value`, `new_value`, `note`,
  `created_at`). Deleted with its request.
* `reviewed_answers`: `topic`, `question`, `answer`, `source`, `scope`, `owner`, `effective_from`, `expires_on`, `status`
  (`draft`, `approved`, `withdrawn`), `version`, and who created, approved and withdrew it and when. `task_id` is
  optional and becomes empty when the request is deleted.
* Row Level Security is on for both new tables, with no policies.

### Registrations with the university (migration `u1v2w3x4y567`, docs/126)

`university_registrations`: one row per mobile number that was sent to SR University's CRM from the chat. `phone` (unique),
`email`, `course`, `session_id` (empty after "Not {name}?"), `lead_id` (the row goes with its lead), `status` (`sending`,
`registered`, `already_registered`, `refused`, `unclear`, `unavailable`), `reference` and `system_id` (the CRM's ids),
`reason`, `created_at`, `updated_at`. The student's sign-in link is never stored. Row Level Security is on, with no
policies. The migration only adds, so the version before it also runs on this schema.

### Supabase SQL Editor: the complete schema (updated 31 Dec 2026)

`supabase/full_schema.sql` is the whole schema at the Alembic head (22 migrations, 36 tables plus `alembic_version`),
for running by hand in the Supabase SQL Editor. It is generated, not hand-written:
`backend/scripts/make_supabase_schema_sql.py` turns a `pg_dump --schema-only` of a database built with
`alembic upgrade head` into additive, re-runnable SQL (the steps are in that script's docstring).

* Only adds: `CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`, constraints and indexes only when missing,
  `user_memories.memory_value` changed to `text` only if it is not text yet. No `DROP`, no `DELETE`; existing rows stay.
* Row Level Security on every table, no policies, no rights for `anon` / `authenticated` (as migration
  `j0k1l2m3n456`), and the event trigger that turns RLS on for tables created later.
* Sets `alembic_version` to the head, so `alembic upgrade head` at start-up has nothing left to apply.
* The paused CRM tables are not in it (they are not migrations on `main` yet).
* `tests/test_supabase_full_schema_sql.py` fails when a model table or column, or a new Alembic head, is missing
  from the file: regenerate it with every new migration.

The backend already runs `alembic upgrade head` at start-up (`RUN_MIGRATIONS_ON_START`), so on a database it has
started against, this script normally changes nothing. It is for a new or restored database, or to check one.
