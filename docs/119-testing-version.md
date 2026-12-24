# Trying a version before it is published: srubuddy.in/testing=1

Date: 24 Dec 2026

The owner wants to try a new version on the real address, without a second site or server. `srubuddy.in/testing=1`
opens the version under test; every other address keeps the live version. `srubuddy.in/?testing=1` and
`srubuddy.onrender.com/testing=1` (also with two slashes) work the same way, and the rest of the address is kept, so
the staff console and `?mode=widget` can be tried too.

## How it works

One setting, `TESTING_COMMIT`, names the exact commit to try. It is set on both live Render services.

| Part | What happens | File |
|---|---|---|
| Website | `npm run build` builds the live site as before, then that commit into `dist/testing` | `frontend/scripts/build-testing.mjs` |
| Address | the live page sends `testing=1` addresses to `/testing/` before it draws anything | `frontend/src/utils/testingAddress.ts` |
| Server | the live server downloads that commit, runs it as a second process that only listens on the machine itself, and hands `/testing/...` requests to it | `backend/app/testing_version.py` |

## What the two versions share

- **Shared**: the Gemini key and its free daily quota, the database and the admin key. Test chats and numbers entered
  while testing are therefore saved like real ones; their page address in the dashboard contains `testing=1`.
- **Separate**: the code, the handbook and its search index, the chat memory (no Redis) and what the browser stores,
  so a test chat never mixes with a live chat in the same browser.

## Why the live version is safe

- Without `TESTING_COMMIT` nothing changes: no second process, and `/testing` does not exist on the server.
- Only a full 40-character commit id is accepted, never a branch name. New commits do not go live here by themselves.
- The second process starts 15 seconds after the live one, has lower priority for the processor and is the first to be
  ended if memory runs out. Measured on 24 Dec 2026: about 0.23 GB each, on a server with 2 GB.
- It never changes the database structure. A version that adds a migration cannot be tried this way before the
  migration is live. A version that needs other Python libraries is not started; the log says so.
- If it stops, it is started again up to three times. Until then `/testing` answers 503 and live chats go on; if the
  website part cannot be built, the live site is published without it.
- It has its own limit of 1,500 AI turns a day, and search engines are told not to list the page.

## Change, replace or remove it

1. Set `TESTING_COMMIT` to the new commit id on `University-AI` (server) and `srubuddy` (site) in Render. Use the same
   value on both. Remove it on both to switch the testing version off.
2. Deploy both services. The server starts anew once; Render keeps the old one answering until the new one is ready.
3. Check `https://srubuddy.in/testing=1` and `/testing/live` on the server.

The repository to download from is the one Render builds from (`RENDER_GIT_REPO_SLUG`, set by Render).

This replaces the separate test site, server and database (`srubuddy-test`, `srubuddy-test-api`, `srubuddy-test-db`),
deleted on 24 Dec 2026 at the owner's request.

## Checked

`backend/tests/test_testing_version.py` (16 tests) and `frontend/scripts/test-testing-address.mjs` (16 addresses, on the
live page and on the page under test). Both
versions were also run together with a real browser and the live page's security headers: the same question got each
version's own answer, a reload stayed on `testing=1`, and after the testing process was killed on purpose live chats
went on and it came back by itself.

A version that contains `testingAddress.ts` itself must know that it is the one under test. The first such version (`6cd7fd8`)
did not: on 24 Dec 2026 the page kept sending itself to its own address and never opened, while the live page was not
affected. `main.tsx` now passes the place the page is served from (`import.meta.env.BASE_URL`), and the page under test stays
where it is. After every change of `TESTING_COMMIT`, open the address in a browser; `/testing/live` alone does not show this.

## With email sign-in

When `CRM_EMAIL_AUTH` is on, the version under test gets a random `ADMIN_API_KEY` and no `CRM_STAFF`. It shares the live database, so a version from before the email sign-in would otherwise still accept the old shared key.
