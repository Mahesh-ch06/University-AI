# Gemini configuration for the admissions assistant

Set `GEMINI_API_KEY` to one server-side secret. Chat, the tool-calling agent, embeddings, live evaluation and catalogue generation use that setting. The application ignores legacy plural and Google aliases. A list in the canonical field fails validation. OpenRouter has its own settings.

The GitHub Actions workflow uses a dedicated testing secret named `GEMINI_EVAL_API_KEY`. Set it to one approved test key. For older comma-separated test secrets, `evals/prepare_live_key.py` selects and masks only the primary value before database setup, then sets `GEMINI_API_KEY` for the remaining steps. An invalid primary fails setup. No fallback keys are used. The application still rejects lists. Never provide the credential as a Vite variable, workflow argument or log entry. Budget for evaluation traffic and use trusted branches only.

Keep the existing model settings. The client enforces a timeout, bounds concurrency, retries transient errors with jitter and backs off after daily quota exhaustion. An unavailable provider can return a deterministic answer. Such answers do not count towards the live generation minimum. A partial stream must never replay from the beginning.

## Rollout

1. Provision the canonical secret before deploying. Validate the staging service and check model usage without printing credentials.
2. Run the provider, quota, agent action and live evaluation checks. Confirm that staff contact requires deliberate consent.
3. Remove unused aliases from the service after verification. Keep the previous deployment and its settings available for rollback.
4. Deploy the image with writable uploads and Chroma storage for the runtime user. Check an existing mounted volume separately because a mount can override the image's permissions.

See `app/config.py`, `app/providers/factory.py`, `app/sru_agent/llm_loop.py`, `tests/test_gemini_provider.py` and `evals/extended_chat.py`.

The extended live evaluation waits for a temporary provider cooldown before sending the next synthetic turn. Daily quota exhaustion ends the run as incomplete. Busy notices, deterministic replies and planning calls cannot satisfy the 150 generated-answer minimum. The runner records the original turn, including its flags, without replaying that student's action.

The golden CI run waits at least four seconds between questions and eight seconds per reported generation call, whichever is longer. This includes tool rounds and excludes waits from measured response latency. A quota stop reports a provider-declared daily limit, a local rate-limit cooldown or an unconfirmed busy reply. All three leave the run incomplete. No failed item is turned into a pass.

## Choosing a live evaluation

Eligible pull requests run the 50 golden questions. Every item must receive a score. The baseline, incorrect-fee and consent checks apply. Put `[strict QA]` in the title before a run starts to require 50 correct answers. No pull request title can request the extended review.

In **Actions → Live model eval → Run workflow**, select the intended branch and one suite.

| Selection | What runs |
| --- | --- |
| `pr` (default) | 50 golden questions with the normal baseline |
| `all` | The complete golden dataset |
| `extended` | A standalone review requiring at least 150 visible, genuinely generated student answers |

The manual extended review has its own result and never reruns the golden questions. It uses the same testing credential, so schedule it when the project has capacity. Its result does not block pull requests.

## Recovering an interrupted live evaluation

1. Check the failed job summary. A daily quota stop returns exit code 2. Check remaining project capacity for generation and embeddings in Google AI Studio. Wait for the quota reset or arrange capacity with the project owner. Changing a production key on Render cannot restore the CI budget.
2. Choose **Re-run failed jobs** on the same workflow run. The PR suite restores scored questions in order, including incorrect responses, only for the same run, revision, model settings and questions. The interrupted question is attempted again. A single downloaded artifact can place its files directly in the restore directory. Multiple downloads use one directory per attempt. Both layouts retain the same validation. A new commit starts a new evaluation. The suites share a concurrency group so only one job uses the testing credential at a time.
3. The extended job can restore completed synthetic conversations after a daily quota or time stop. It reads only that run's latest extended artifact and verifies the run ID, commit, target and exact question order. A partial conversation restarts in a new session. Its previous turns receive no credit. Missing evidence starts a new evaluation. Mismatched evidence fails closed. An unauthorized action, empty answer or failed content check cannot create a clean checkpoint.
4. Inspect the current attempt's results and final check. Planning calls contribute to pacing but cannot qualify as answers. A busy reply, a scripted response or a planner result never earns credit. A new commit must run its own checks. The artifacts expire after 14 days.

Earlier workflow runs retain their original definition, including the old title trigger. Use a run from the updated revision to get the manual-only extended review.
