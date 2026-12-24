# 122. CRM speed, refresh and lead data (24 Dec 2026)

SR University reported that the CRM was slow to show data, that Refresh gave no sign of working, and that a lead must
hold only what the student really gave.

## Why it was slow

The server and the database are far apart: each question to the database takes about 80 ms. A screen asked many small
questions one after another, and some of them read whole tables before cutting out one page.

| Change | Where |
| --- | --- |
| Read-only screens skip the extra begin / rollback trips | `db/session.py` `only_reading`, `api/v1/deps.py` |
| The page is cut first, then details are read for those rows only | `lead_service.py`, `admin_service.py`, `followup_service.py` |
| Several counts are one query | `crm_reports.py`, `crm_sources.py`, `language_service.py` |
| One shared poll for waiting students instead of one per component | `admin/useLiveRequests.ts` |

Measured on made-up data with 80 ms per trip, before → after, in milliseconds. The live gain will differ.

| Screen | Before | After |
| --- | --- | --- |
| Students | 2,475 | 183 |
| Students, one website | 2,307 | 282 |
| Today, today only | 1,006 | 289 |
| Today, 30 days | 2,912 | 912 |
| Chats | 1,179 | 471 |
| Chats, one website | 84,090 | 920 |
| Follow-ups | 958 | 364 |
| Feedback | 8,912 | 261 |

The old and the new code gave the same values on 18 report variants, 23 list variants and 6 chat comparisons.

## Refresh

`admin/useFresh.ts` keeps the last answer of each tab, so a tab opens at once with it and then updates.
`admin/Refresh.tsx` draws the button: the icon turns while it works, a tick follows, and the text says "Updated just now"
with the number of new or changed rows, which glow briefly. The old rows, the scroll position and the filters stay. If it fails,
the old rows stay with the reason and **Try again**. While nothing has been loaded yet the page says "Loading students…"
instead of "No leads found". With *reduce motion* switched on there is no animation.

## What a lead holds

- **Programme:** only one the student chose, typed or asked about. The chat form and the fee calculator no longer send
  their default programme. When the student named a programme in the chat, or worked out a fee for one, without choosing it, the list shows
  "Asked about …" (`program_asked`). That is worked out for display only and is never saved.
- **Marks, exam and discount:** only when the student entered them.
- **Source:** the page the student was on (docs/114). A lead without one says so; nothing is filled in.

Leads saved before this change keep their old programme, which may have been the form's default. They are not changed
without SR University's approval.

## Tests

`backend/tests/test_lead_service.py`, `frontend/e2e/admin-refresh.spec.ts` and the existing CRM tests.
