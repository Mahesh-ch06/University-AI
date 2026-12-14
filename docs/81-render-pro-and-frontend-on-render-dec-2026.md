# Render Pro, and the web app on Render too (Dec 2026)

The backend moved to a paid Render instance, which never sleeps. This change stops treating it as a free server that
has to be kept awake, and makes it possible to serve the web app and the chat widget from Render as well.

## 1. Should the frontend move from Vercel to Render?

Yes, but not for speed.

Reasons to move:
- **Terms of use.** Vercel's free Hobby plan is meant for personal, non-commercial projects. A university's
  admissions assistant built for a client is commercial use. A Render static site has no such limit. The
  alternative is to stay on Vercel and pay for its Pro plan.
- **One platform.** Deploys from `main`, logs, settings and billing are all in one place, and the site's settings
  are in the repository (`render.yaml`) rather than only in a dashboard.

What does not change:
- **How fast answers arrive.** Answer time is the backend and Gemini. The web app is static files served from a
  CDN on either host.

What moving costs:
- **The embed tag on sru.edu.in has to change once.** This needs the SRU web team (section 3, step 5).
- **The backend must allow the new address** (`CORS_ORIGINS`).
- **Returning students start a fresh chat once.** A browser keeps the student's session ID per site address, so a
  student who chatted on the Vercel address is a new visitor on the Render address.

Better still, use a **custom domain**, such as a subdomain the university gives you (`buddy.sru.edu.in`, a DNS
CNAME to the Render site):
- After this one change, the embed tag never has to change again, whatever the host.
- The chat window is same-site with sru.edu.in. Browsers that limit storage in frames from other sites (Safari) then
  keep the student's chat across visits.
- The backend already allows every `*.sru.edu.in` address, so no CORS change is needed.
- The tag then needs `data-host`, because `widget.js` treats an sru.edu.in address as a copy of the file hosted by
  the university itself:

```html
<script src="https://buddy.sru.edu.in/widget.js" data-host="https://buddy.sru.edu.in" defer></script>
```

## 2. What changed in the code

| Area | Change |
| --- | --- |
| `render.yaml` (new) | The static site: build, publish folder, single-page rewrite, and the same security and cache headers as `frontend/vercel.json`. Only the frontend is in it. The backend service stays managed in the dashboard |
| `backend/tests/test_render_static_site_config.py` (new) | Fails if the header lists of `render.yaml` and `vercel.json` differ while both sites are live, if the backend address is missing from the Content-Security-Policy, or if private values are written into the file |
| `widget.js` | Already opens the chat from whichever site serves the file. Its demo page on a Render site now uses its own address too. A test covers a widget served from a Render address |
| Embed button in the app | Copies a tag with the address of the site you are on, not a fixed Vercel address |
| `keep-backend-awake.yml` | The schedule is removed; it pinged the server every 10 minutes from 06:00 to 01:00, which an always-on instance does not need. The workflow is now a manual ping check |
| Thinking indicator | After 10 seconds it says "Still working… This answer is taking longer than usual". It no longer says "Waking up the server" |
| Timeout message | "The server did not answer in time. Please tap Retry." It no longer says "waking up from sleep" |
| `RESPONSE_WAIT_MS` | 100 s → 60 s. The server starts its answer stream at once, so this only runs out when the server is not answering at all |

## 3. Moving the frontend, step by step (no downtime)

Vercel keeps working until the last step, so nothing breaks while the tag on sru.edu.in still points to it.

1. **Merge this change.**
2. **Create the site.** In the Render dashboard: **New → Blueprint**, choose this repository, then **Apply**. Render
   asks for the values marked `sync: false`; copy them from the Vercel project (**Settings → Environment
   Variables**). If Vercel has other `VITE_` variables, add them to the new site too. Wait for the first deploy and
   note the site's address. (Done on 11 Dec 2026 through the Render API: `https://srubuddy.onrender.com`; see section 6.)
3. **Allow the address on the backend.** Open the backend service (`university-ai-luwe`) → **Environment** →
   `CORS_ORIGINS`. Add the new address exactly, with a comma between addresses and no `/` at the end. Save.
   - Do not use a pattern such as `.*\.onrender\.com` in `CORS_ORIGIN_REGEX`. Anyone can create a Render site, so
     the server refuses a pattern that would allow other people's sites (`app/security.py`).
4. **Check the new site.**
   - Open the site and ask a question.
   - Open `/widget-demo.html` on it and open the bubble.
   - Run these checks:
     ```bash
     curl -sI https://NEW-ADDRESS/ | grep -i -E "content-security-policy|strict-transport"
     ```
     ```bash
     curl -sI https://NEW-ADDRESS/widget.js | grep -i -E "cache-control|access-control-allow-origin"
     ```
     ```bash
     curl -s -o /dev/null -w "%{http_code}\n" https://NEW-ADDRESS/admin
     ```
     The first two should print the headers; the last should print `200`, because the single-page rewrite works.
5. **Change the tag on sru.edu.in.** Only the address changes; any `data-` settings on the tag stay as they are:
   ```html
   <script src="https://NEW-ADDRESS/widget.js" defer></script>
   ```
6. **Point the health alerts at the new site.** Set the GitHub repository variable `FRONTEND_URL` to the new
   address (`.github/workflows/production-health.yml`).
7. **Retire Vercel** once its logs show no more widget traffic, after about a week. Before turning it off, change
   these to the new address:
   - `PROD_BASE` in `frontend/public/widget.js` (used only if the university serves a copy of `widget.js` itself);
   - the `og:` and `twitter:` image and URL tags in `frontend/index.html` (link previews);
   - the sample tag in `frontend/public/widget-demo.html`;
   - `frontend/vercel.json` and the header test, which can then be removed.

**Rollback:** put the old tag back on sru.edu.in. Vercel is still serving the same app until step 7.

## 4. Backend settings that use the paid instance properly

These are settings in the Render dashboard, on the backend service.

- **Instance type.** **Settings → Instance Type** must show a paid type. Upgrading the workspace plan does not change
  a service that is still on the Free instance type, and that service still sleeps.
- **Health Check Path:** `/live`.
  - It answers once startup has finished, including the database migrations. The search index then loads in the
    background.
  - Render waits for it before sending traffic to a new deploy, so deploys have no gap.
  - Do not use `/health` or `/ready` here. They fail when Redis or the database has a short outage, and Render would
    then pull or restart an instance that is fine.
- **Pre-Deploy Command:** `alembic upgrade head` (paid instances only).
  - A failing migration stops the deploy, and the running version keeps serving.
  - The migration at startup (`app/main.py`) stays as a fallback; it does nothing when the database is already
    up to date.
- **Keep one instance and one uvicorn worker.** Some state is held per process, and two processes would get it wrong:
  - one turn at a time per conversation (`sru_agent/router.py: _conv_locks`);
  - the conversation-state write-behind cache (`sru_agent/memory.py: _hot`, `_pending_writes`);
  - the admin switches (`services/app_settings.py: _cache`).

  With two processes, two turns of one chat could run at once, and one process could read state the other has not
  saved yet. Use the larger instance for headroom (memory for the search index, threads for search and embeddings),
  not for more processes. For the same reason, do not turn on autoscaling or more than one instance.
- **Keep-awake pingers.** The GitHub schedule is removed in this change. Turn off the cron-job.org job, or change it
  into an uptime monitor of `/live` that emails you when it fails (`docs/uptime-monitoring-setup.md`). The
  production health alerts (`production-health.yml`) stay as they are.

## 5. Tests

- `backend/tests/test_render_static_site_config.py`: 3 checks.
- `frontend/scripts/test-widget.mjs`: 16 checks, 3 of them new.
- The frontend type check (`tsc -b`), build and `npm test` pass; the linter reports no new warnings.

The Render site itself was not deployed from here: its address is not reachable from this environment. Use the
checks in section 3, step 4.

## 6. Status (11 Dec 2026)

- **Frontend on Render:** the static site `srubuddy` (https://srubuddy.onrender.com) was created through the Render
  API from `main`, with the settings in `render.yaml`, and deploys again on every push to `main`. It is free (static
  sites have no instance cost).
  - `VITE_ADMIN_PATH`, `VITE_ADMISSIONS_PHONE` and `VITE_ADMISSIONS_WHATSAPP` are not set on it. The app's built-in
    defaults are used, so if Vercel sets other values, add them in the site's **Environment** and redeploy.
- **Backend:** the existing web service `University-AI` (https://university-ai-luwe.onrender.com, 1 CPU / 2 GB,
  Singapore) stays the production backend. No new backend was created.
  - `https://srubuddy.onrender.com` was added to its `CORS_ORIGINS`.
  - It was redeployed at the commit it already ran, so only that setting changed.
  - Its database (Supabase) and Redis (Upstash) are outside Render and are unchanged.
  - Auto-deploy is off: a merge to `main` does not change the backend until someone deploys it.
- **Production traffic:** unchanged. sru.edu.in still loads the widget from Vercel, and Vercel stays live until the
  tag is changed (section 3, step 5).
- **Not changed yet:**
  - The health check path and the pre-deploy command (section 4).
  - The production `CORS_ORIGIN_REGEX` setting, which allows every `*.vercel.app` site. The server already refuses
    it and uses its built-in pattern instead; removing the variable makes that explicit.
- **The older free backend** `University-AI-1` (https://university-ai-1-fby4.onrender.com, Oregon) was not used by
  either site. Update, 14 Dec 2026: deleted at the owner's request, and removed from the Content-Security-Policy in
  `render.yaml` and `frontend/vercel.json`.
