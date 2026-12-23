# 54 — P0-6: quota and slow-turn resilience (v4.19.0-beta.1, 30 Nov 2026)

> Since 23 Dec 2026 a busy reply has one button, **Try again**, which sends the same question once (docs/116). The other
> fixed buttons described here are gone.

## What already existed
* Key pool with rotation on 429 (`llm_loop._handle_call_error`, `key_pool`), a daily-limit cooldown, a model chain
  (`AGENT_MODEL` → `AGENT_LITE_MODEL`) on "busy", per-IP and server-wide turn limits, and a **busy reply** with
  buttons that work without the model (`agent.get_limit_reply`, `_BUSY_CHIPS`).

## What the baseline showed (30 Nov 2026, real Gemini, free quota)
* 15 of 140 turns had a failed model call; most recovered on the next model or key.
* 10 golden items got the busy reply because the agent model returned **429 "You exceeded your current quota"**
  (free tier). The eval now records these as errors to re-run (`--retry-errors`), not as wrong answers.
* One item (`plc-cell`) ended in a bare "temporary connection issue" error: the turn's time budget ran out while the
  machine was also running tests. A time-out was not classified, so the student got no buttons.

## Change
* An exhausted time budget (in `llm_loop._remaining_budget`, `agent._remaining_budget` and the two retry loops) is
  classified as **busy**, so the student gets the busy reply with working buttons instead of a bare error. A limit
  already classified as "rate" keeps its kind. The time-out is recorded in telemetry (`model_errors: ["timeout"]`).
* Retry waits get ±25% jitter, so students who hit a limit together do not all retry at the same instant.
* Start-up log line when more than one key is configured: **Gemini limits apply per Google Cloud project**, so keys
  from one project share one quota and only keys from different projects add capacity
  ([rate limits](https://ai.google.dev/gemini-api/docs/rate-limits)).

## Not done in P0 (needs a decision)
**Falling back to a second provider for chat** (OpenRouter is in `app/providers/`, not wired into the agent's tool
loop). It would send student messages to another company and needs tool-calling support in that path. Proposed for
P1 with a privacy decision; fees and eligibility never fall back (they are computed in code).

## What you can do now (no code)
* Check in Google AI Studio which Cloud project each pooled key belongs to; keep only keys from different projects.
* For the CI live eval use the dedicated testing key (separate project), so evals never spend the production quota.

## Tests
`tests/test_v419_quota_resilience.py`: budget exhaustion is "busy" in both budget functions; an existing "rate" kind
is kept; retry waits stay within ±25% and differ between students; the time-out reaches telemetry. Existing retry
and key-rotation tests (`test_agent_actions.py`) still pass.

## Performance impact
None measurable. Average retry wait is unchanged; only its spread changes.

## Rollback
Revert this PR.
