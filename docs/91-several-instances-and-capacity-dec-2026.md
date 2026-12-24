# 91. Several instances and capacity on Render Pro (Dec 2026)

## Why

The owner's Render workspace is on the Pro plan, which offers horizontal scaling and autoscaling, and asked for
capacity "for 1 lakh students". This page records what one instance holds, what had to change before the backend
can safely run on more than one instance, how to switch, and what actually limits capacity.

## The backend before the switch (read from Render, 12 Dec 2026)

| Setting | Value |
|---|---|
| Service | `University-AI` (university-ai-luwe), web service, Python |
| Instance | 1 CPU / 2 GB (`1c-2g`), **1 instance**, Singapore |
| Disk | none (so more instances are possible: Render cannot scale a service with a disk) |
| Model turns at once | `AGENT_MAX_CONCURRENCY=40` per instance |
| Redis | Upstash (region not shown in the settings; check it in the Upstash console) |
| PostgreSQL | Supabase, session pooler in **eu-west-2 (London)** |

The database is in London and the backend in Singapore, so every database trip crosses that distance. With one
instance most of it is hidden (the server keeps its own copy and writes in the background), but it is the largest
latency cost left. Moving the database next to the backend (Supabase ap-south-1 or ap-southeast-1) is a data
migration and a separate decision.

## Two instances, 12-20 Dec 2026 (owner approved: 2 fixed instances, a staging backend, budget unchanged)

| Setting | Value |
|---|---|
| Instances | **2**, fixed (no autoscaling), 1 CPU / 2 GB each, Singapore |
| `AGENT_LOCAL_CACHE` | `false` (set before the second instance started) |
| Health check | `/live` (process only: no database, Redis or model call). Render sends traffic only to instances that answer it and restarts one that stops answering |
| `AI_DAILY_TURN_BUDGET` | 60,000 (kept; see "What limits capacity") |
| Previews | off (no PR previews for the site or the backend) |
| Max shutdown delay | 120 s (set 12 Dec 2026; Render's default is 30 s): during a deploy or restart an old instance gets up to two minutes to finish answers it is still streaming |
| Environment | `Production` (project "My project"), **network isolation on** since 12 Dec 2026; holds `University-AI`, `University-AI-1` and the `srubuddy` site. Not "protected" (that limits changes to workspace admins) |

Checked before the second instance started: the release browser journey (12th marks → scholarship → hostel → share
→ reopen) passed against two backend processes with `AGENT_LOCAL_CACHE=false` behind a round-robin proxy (39
requests, 20 and 19 per process), and four messages of one chat sent at the same instant through that proxy were all
saved, each followed by its own reply. In production both instances then served chat turns with no lock or Redis
errors in the logs.

To go back to one instance: scale to 1, then set `AGENT_LOCAL_CACHE=true` and deploy (faster on one instance).

## Back to one instance (since 20 Dec 2026)

| Setting | Value |
|---|---|
| Instances | **1** since 20 Dec 2026, 03:28 UTC. Autoscaling off (its saved minimum 2 / maximum 4 is not used) |
| `AGENT_LOCAL_CACHE` | `false` until 22 Dec 2026, 18:13 UTC; **`true`** since then (approved on 22 Dec, one restart, no code change) |

The second step of "go back to one instance" was missed on 20 Dec, so for two days one instance ran in the
several-instance mode: every turn read and wrote the student's profile, history and conversation state in Redis and
the database before it answered, instead of keeping its own copy and saving in the background. Found on 22 Dec while
measuring reply time:

- Trip times from the Singapore backend (read-only one-off job): Supabase `SELECT 1` median 174 ms, a new
  connection 2.8 s; Upstash `PING` median 61 ms. The Redis timings suggest a region near Mumbai (not confirmed in the
  Upstash console).
- Trips before the reply with `AGENT_LOCAL_CACHE=false` (counted locally, real model): 8-14 to the database and
  14-16 to Redis per turn.
- Live, before the switch (Render request log, `responseTimeMS` of `POST /api/v1/agent/stream`, 21 Dec 00:00 to
  22 Dec 18:12 UTC, 455 requests): median 2.28 s, 25th percentile 0.73 s, 90th percentile 7.29 s. Compare the same
  log after the switch before drawing conclusions.
- Local replay of four replies that need no model, with those delays added: 11.4 s in total with the setting off,
  1.2 s with it on. This is a local estimate, not a live figure.

What the switch keeps: the same code, prompts and model, so answers do not change. Profiles, history and conversation
state still reach Redis and the database, a moment after the reply instead of before it. On a deploy or restart the
old instance finishes its pending saves before it stops (`memory.shutdown_flush`, up to 10 s, inside the 120 s
shutdown delay). A sudden crash can lose the last save of a turn that was still being written.

A copy of the backend in Frankfurt (`University-AI-Frankfurt`, outside the `Production` environment, automatic
deploys off) was created on 22 Dec 2026 to time the same trips from Europe: `SELECT 1` median 13 ms, a new connection
0.24 s, Redis `PING` median 127 ms. It is suspended and serves no traffic. Moving there is a separate decision: the
frontend's backend address would change, and Redis would be further away.

## Rollback of the live site (plan of 23 Dec 2026)

Owner's rule: when the owner says “rollback”, the live site goes back at once and no work is lost.

**Versions to go back to.** Both parts go back together, because the page and the server belong to one version.

| Point | Backend `University-AI` | Site `srubuddy` |
|---|---|---|
| **A: live before pull request 209** (24 Dec; with staff accounts and emails, pull request 212) | `dep-dcmbhq142hec73e21t2g` (`9830d1d`) | `dep-dcmbaqk9v7es7383h9dg` (`9830d1d`) |
| A1: live before pull request 212 (24 Dec, morning; same chat as A0, plus the address for trying a version) | `dep-dcm8elbl550s73c00r9g` (`5c591a2`) | `dep-dcm8elbl550s73c00rqg` (`5c591a2`) |
| A0: live before pull request 211 (23 Dec, evening) | `dep-dclvnv142hec739hoq90` (`58d7c8a`) | `dep-dclvnv142hec739hoq60` (`58d7c8a`) |
| B: live before pull requests 208 and 210 (23 Dec, morning) | `dep-dclbr2t9el5s73etsro0` (`d962f3e`) | `dep-dcln79ff3r2c73cbsdrg` (`ce68f9f`) |

**Staff sign-in after a rollback.** A keeps the email sign-in and the staff accounts. A1, A0 and B were built before it:
they show the old sign-in page and accept the shared `ADMIN_API_KEY` again, so that key must stay long and random. None
of the four versions opens the dashboard at crm.srubuddy.in; use the old link on srubuddy.in until the site goes forward.
If `CRM_LOGIN_URL` already names crm.srubuddy.in, its part after `#` still opens the dashboard there.

**Steps**

1. Switch off automatic deploys on both services. Otherwise the next push to `main` publishes the new version again.
2. Roll both services back to the same point: Render, the service, Deploys, the version above, **Rollback**; or
   `POST /v1/services/{service}/rollback` with `{"deployId": "…"}`. If Render no longer keeps that build, deploy its
   commit instead: `POST /v1/services/{service}/deploys` with `{"commitId": "…"}`.
3. Check `/live`, the page, and one harmless question such as the mess timings.

**What a rollback does not touch**

- Student chats, leads and call requests. The database stays as it is, and **no migration is undone**.
- The code. Nothing is reverted, deleted or force-pushed: `main` and `feat/conversation-intelligence` keep every commit,
  and `srubuddy.in/testing=1` (docs/119) can still show the new version, so work goes on there.
- Keys and settings.

**Forward again:** switch automatic deploys back on and deploy the latest `main`.

**Checked on 23 Dec 2026.** Versions A0 and B were each started on a database that the new version had already migrated
and used. Both started, answered and kept the saved chats; the new version then ran on the same database again. A has
the same migrations as pull request 209. The older versions do not know the newest ones: they log one warning (“alembic
upgrade at startup did not run”) and carry on.

The steps were rehearsed on the test backend the same day: back in 66 seconds, forward in 49, and `/live` answered every
check in between. Automatic deploys were switched off first (step 1) and on again afterwards.

## Test site (created 23 Dec, deleted 24 Dec 2026)

The separate test site, backend and database (`srubuddy-test`, `srubuddy-test-api`, `srubuddy-test-db`) were deleted at the
owner's request. A version is now tried on the live address itself, at `srubuddy.in/testing=1`, with nothing extra to run or
pay for: see `docs/119-testing-version.md`.

## Staging (created and deleted 12 Dec 2026)

A staging backend (`University-AI-staging`) and site (`srubuddy-staging`) were created, then **deleted** the same day
at the owner's request. Staging needs its own database, Redis and Gemini key; the keys added to it were copies of
production's, so it was never started. `srubuddy.in/testing=1` (docs/119) replaces it.

## What was unsafe with several instances, and the fix

Render spreads requests over instances with no stickiness, so two messages from one student can reach different
instances. `AGENT_LOCAL_CACHE=true` (one process) keeps each student's profile, history and conversation state in
the process; with two instances one of them would answer from an old copy. `AGENT_LOCAL_CACHE=false` already made
Redis the shared copy; this change fixes what that switch did not cover:

| Per-process state | Problem with several instances | Fix |
|---|---|---|
| Per-conversation turn lock (`router._conv_lock`) | two quick messages of one conversation could run at once on two instances and overwrite each other's state | `memory.shared_lock`: a Redis lock (`SET NX PX`, released only by its holder) taken inside the in-process lock. Fails open: Redis down or 45 s wait → the turn runs anyway; the lock ends by itself after 90 s |
| "No write when nothing changed" for conversation state (`_state_saved`) and profiles (`agent_profile_store._last_saved`) | an instance could skip a database write because it alone remembered writing that value, while another instance wrote a newer one since | the skip applies only with `AGENT_LOCAL_CACHE=true` |
| Startup seeding lock `sru:startup_seed_lock` | each instance has its own search index, but the lock was shared: the second instance skipped building its own | one lock per machine (`sru:startup_seed_lock:<hostname>`); workers on one machine still share one |
| Redis trips per turn | with the local copy off, one turn read the same keys 15-21 times and wrote 3-12 times, each a round trip before the answer | `memory.turn_reads()`: inside a turn (which the lock keeps alone in its conversation) each key is read once, and the changed keys go to Redis together in one pipelined round trip when the turn ends, before the lock is released |

Measured locally (three-turn hostel conversation, scripted model, local Redis), Redis commands per turn:

| Mode | Turn 1 | Turn 2 | Turn 3 |
|---|---:|---:|---:|
| One instance (`AGENT_LOCAL_CACHE=true`), during the turn | 10 | 0 | 1 |
| Several instances, before this change | 36 | 21 | 25 |
| Several instances, after (3 reads + lock + 1 batched write) | 17 | 9 | 11 |

The counts after the change include the batched write and the lock. The reads on the answer path dropped from
15–21 to 2 `GET` and 1 `MGET`. What this costs in time depends on the distance to Upstash (one trip each).

Already shared and unaffected: per-IP and daily AI limits (Redis when the local copy is off), the FAQ answer cache,
edit/reply snapshots, chat settings (re-read from the database every few seconds), uploaded images (keyed by
content). Per-instance and fine: the Gemini key ring's rate-limit memory and the 40-turn gate (so the total is
40 × instances, against one shared Gemini quota).

## Database connections during rollouts (17 Dec 2026)

During a rollout a student could see an answer but lose it on refresh. The Supabase session pooler
reported `EMAXCONNSESSION` when the app tried to save turns. Each worker could keep 10 connections open
and open 20 more. Idle sessions also count toward the 15-client limit.

For Supabase session endpoints (`*.pooler.supabase.com`, PostgreSQL default port 5432), each worker now
reuses up to three connections with no overflow. Additional work queues for up to 30 seconds. Two
single-worker instances use at most six slots. With two old instances draining, all four workers use
at most 12, leaving three slots for migrations and other clients. Direct connections and transaction
pooling on port 6543 keep their previous limits.

Before increasing the worker or instance count, recalculate the peak including draining workers and
other clients. After deployment, send two messages, reload the chat, check both answers and inspect
the backend logs for `EMAXCONNSESSION` and pool timeouts.

## How to run two or more instances

1. Set `AGENT_LOCAL_CACHE=false` on the backend and deploy. Check a few chats (memory, edit, reply, fee card).
2. Then raise the instance count (Render → service → Scaling), or turn on autoscaling with a minimum of 2.
3. To go back: one instance, then `AGENT_LOCAL_CACHE=true` (faster on one instance).

Never run more than one instance with `AGENT_LOCAL_CACHE=true`.

Known limits (not changed here):

- Documents uploaded in the admin panel go into the search index of the instance that received the upload, and
  the file is kept on that instance's disk. They are lost on every deploy even with one instance. Handbook files in
  the repository are the reliable way to add knowledge.
- If the database is down, the "continue your previous chat" offer can only find a conversation that one process
  remembers, so with several instances it is not offered (`test_memory_fallback_keeps_the_real_conversation_id`
  checks the one-process behaviour).
- Two tests check one-process speed behaviour (background saves) and fail by design with `AGENT_LOCAL_CACHE=false`.

## Several visitors at the same moment (24 Dec 2026)

**What was wrong.** One visitor got an answer in 1.7 s on the live site. Four visitors who opened it at the same moment
waited 8.0 to 12.7 s. The server is in Singapore, the database in London, and there are three connections for everyone
(see above). Every question to the database takes about 0.2 s, and one visit with one question took a connection twelve
times:

- each use first tested the connection, which is three more trips;
- the page asks for the same student's details three times at once, and each request read them again;
- the same details were saved three or four times during one answer;
- every page count (`/engagement`) used a connection of its own.

**What changed.** No answer, table or setting changed.

| Change | File |
|---|---|
| A connection is tested only when nobody used it for 10 seconds. A broken one is replaced before the student notices | `app/db/session.py` `_check_idle_connections` |
| Reading opens no transaction (one trip instead of three) | `only_reading` |
| Requests for the same student at the same moment share one read | `app/sru_agent/memory.py` `_load_profile` |
| Saves wait for a place and always leave one connection for answers | `saving_place` |
| Student details, chat states and new chats that wait go to the database together, in one transaction. One that cannot be saved does not cost the others | `app/db/grouped.py`, used in `app/services/agent_profile_store.py` and `agent_bridge.py` |
| Page counts that arrive together are saved the same way. The page still hears "saved" only after it is | `app/services/crm_tracking.py` `record` |
| A question and its answer travel together | `agent_bridge.agent_turn_logger` |
| A server that stops finishes the saves that wait, for up to 60 seconds instead of 10. Render allows 120 | `app/main.py` |

**Measured** on one computer with the same distance added to the database (0.18 s for each trip) and three connections.
Every visitor opens the page and asks one question a second later:

| At the same moment | Before: middle / slowest | After: middle / slowest |
|---|---|---|
| 1 | 5.4 s | 1.8 s |
| 4 | 2.5 / 5.7 s | 0.1 / 0.1 s |
| 10 | 12.1 / 21.4 s; in a second run 31.5 / 39.2 s | 0.1 to 0.2 / 0.2 to 1.4 s |
| 30 | not measured | 1.0 / 3.8 s; as the first visitors after a start 7.3 to 7.5 / 10.6 to 11.1 s |

The first line includes the first connection to the database after a start. The question in this measurement is answered
without Gemini, so the time Gemini needs comes on top. Every visitor got the right answer in every run.

**A stop right after a rush** (what a deploy does): the version before saved 5 of 10 chats and lost 5. The new one saved
40 of 40 and stopped after 21 seconds.

These are measurements on a test computer. The live site is measured again once this version is there. Each chat turn is
still saved on its own and needs a connection for about 1.5 s. With two places that is about 80 turns a minute without a
break; above that the saves fall behind, and the answers do not.

**Not changed:** the distance itself. A database next to the server would remove most of it, and it is the owner's
decision. Tests: `tests/test_database_waiting.py`.

## What limits capacity

- **Gemini quota, not Render.** One instance runs 40 model turns at once; at about 2.5 s a turn that is about 16 turns
  a second on paper (not measured under real load). Every instance shares the same Gemini keys, whose limits apply
  per Google Cloud project. The understanding pass (docs/90) adds one lite call per model-written turn.
- **The daily budget.** `AI_DAILY_TURN_BUDGET` is 60,000 turns. "1 lakh students a day" at about 5 messages each is
  about 5 lakh messages; that needs the budget and the Gemini quota raised together.
- **Concurrent vs daily.** 1 lakh students in a day is not 1 lakh at the same moment; size instances for the peak
  minute.
- **Autoscaling reacts to CPU and memory.** A turn mostly waits for Gemini, so CPU can stay low while turns queue at
  the 40-turn gate. For known peaks (results day, a campaign) set the instance count by hand beforehand.

## Render Pro features and what they give here

| Feature | Use here |
|---|---|
| Unlimited users & services | available; the workspace has `University-AI`, `srubuddy` and the suspended `University-AI-Frankfurt` (`University-AI-1` was deleted). Team members are invited in Render → Workspace Settings → Members |
| Horizontal scaling / autoscaling | horizontal scaling used 12-20 Dec 2026 (2 fixed instances); **one instance since 20 Dec 2026**. Autoscaling not used: every instance above 2 is billed like another server (the owner wants no extra cost), and it follows CPU, which stays low while turns wait for Gemini. For a known peak, raise the count by hand |
| Full-stack previews | not used: a backend preview is a billed instance and, with production settings, would write to the real database; site previews would send test chats to the production backend |
| Isolated environments | **in use**: the `Production` environment with network isolation on (12 Dec 2026), so a future test environment cannot reach production services over Render's private network |
| OIDC authentication | not needed: it gives Render services short-lived logins to AWS, Google Cloud, Anthropic and OpenAI ([Render docs](https://render.com/docs/oidc)). SRU Buddy uses Gemini API keys, Supabase and Upstash, none of which it covers. It would matter only if the backend moved to Gemini on Vertex AI (Google Cloud) |
| AWS PrivateLink | not needed: it is for private connections to services in your own AWS account. The database (Supabase) and Redis (Upstash) are not in the university's AWS account, so it would need PrivateLink support on their side (not checked); traffic to them is already encrypted (TLS) |
| Workspace audit logs | on automatically with Pro: who changed which service and when (Render → Workspace Settings → Audit Logs) |
| Health checks / zero-downtime deploys | `/live` on the backend; a new instance gets traffic only after it answers |

## Tests

`tests/test_multi_instance.py`: no Redis touched with one process; one turn at a time across "instances"; a lock that
ran out is not released by its old holder; the reply never waits forever or fails on the lock; conversation turns
take the shared lock; conversation state and profiles always reach the database with several instances; one turn
reads each key once and writes once at the end; after the turn reads and writes go straight to Redis.
