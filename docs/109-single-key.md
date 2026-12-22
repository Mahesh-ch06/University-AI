# Gemini configuration for the admissions assistant

Set `GEMINI_API_KEY` to one server-side secret. Chat, the tool-calling agent, embeddings, live evaluation and catalogue generation use that setting. The application ignores legacy plural and Google aliases. A list in the canonical field fails validation. OpenRouter has its own settings.

The GitHub Actions workflow uses a dedicated testing secret named `GEMINI_EVAL_API_KEY`. Set it to one approved test key. For older comma-separated test secrets, `evals/prepare_live_key.py` selects and masks only the primary value before database setup, then sets `GEMINI_API_KEY` for the remaining steps. An invalid primary fails setup. No fallback keys are used. The application still rejects lists. Never provide the credential as a Vite variable, workflow argument or log entry. Budget for evaluation traffic and use trusted branches only.

Keep the existing model settings. The client enforces a timeout, bounds concurrency, retries transient errors with jitter and backs off after daily quota exhaustion. An unavailable provider can return a deterministic answer. Such answers do not count towards the live generation minimum. A partial stream must never replay from the beginning.

## Direct Google connections

The agent, cached prompts, chat completions, streaming, embeddings, evaluation clients and catalogue generator use `https://generativelanguage.googleapis.com` over HTTPS. The application ignores custom Gemini endpoints, disables redirects and does not inherit environment proxy settings for AI requests. An old `GEMINI_BASE_URL` is read solely to log a warning without its value. Optional Ollama and OpenRouter clients reject `workers.dev` endpoints. No model or billing settings change.

### Migrating an existing Render service

1. Test from the deployment region with an approved key. Verify chat, a follow-up, a retrieval query and batch indexing before switching production. If Google rejects a direct request, investigate the status and region with the project owner. There is no proxy fallback.
2. In the backend service's Environment settings, remove `GEMINI_BASE_URL` and `GOOGLE_GEMINI_BASE_URL` if present, including any linked environment group. Keep `LLM_PROVIDER=gemini`, `EMBEDDING_PROVIDER=gemini`, `AGENT_MODEL_TIERING=true`, `AGENT_MODEL=gemini-3.6-flash` and `AGENT_LITE_MODEL=gemini-3.5-flash-lite`. Keep the existing embedding model and index. Save and deploy the reviewed revision.
3. Verify the runtime model log and successful chat and embedding calls. Check that no Worker requests appear. SDK warnings include numeric error status when supplied. Do not log prompts, raw errors or headers.
4. If a previous intermediary was outside your control, issue a replacement restricted key in the approved Google project after confirming direct routing. Deploy it as the backend secret, verify traffic, then revoke the old key. Do not route a new key through the earlier intermediary. Keep endpoint overrides absent on rollback.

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

## Prompt caching and model selection

The admissions agent sends per-turn instructions, evidence and tool controls in full. These cannot be combined with explicit cached content. The agent bypasses cache creation for those turns even if `AGENT_EXPLICIT_CACHE=true`. Ordinary and streaming generation keep their existing Google API version. No student profile or chat history enters the shared prefix cache.

Only requests with an exactly matching static system instruction and no per-turn tool configuration can opt into the [Google cache API](https://ai.google.dev/api/caching). They use `v1beta` for creation and use of that resource. A static prompt or tool change makes a new entry. Creation failures and rejected names suppress reuse for five minutes. Set `AGENT_EXPLICIT_CACHE=false` to disable all explicit cache operations. This may increase billable input tokens on eligible static requests and avoids new cache storage charges. Restore the previous value to re-enable eligible requests. Existing remote resources expire after one hour. Implicit cache hits depend on the provider.

With the intended defaults, simple turns try `gemini-3.5-flash-lite` first and complex turns try `gemini-3.6-flash` first. Each can fall back to the other and then to `gemini-3.8-flash`. The separate legacy REST provider retains its `gemini-3.1-flash-lite` and `gemini-3.5-flash-lite` fallbacks. Confirm model access, regional availability, quotas and pricing in the approved project before relying on a fallback. No model list or project setting changed.

## Provider failure handling

The SDK gets one transport attempt. The agent applies its own bounded fallback and jitter, counts queue and cache waits against the turn deadline, and stops if a server retry delay would exceed the remaining time. A daily limit stops the current turn even on its last attempt. A successful parallel request cannot clear the provider's stated minimum wait or a daily block. Authentication failures stop immediately. Closing a stream releases its iterator and slot. The REST generation and embedding clients also stop on a declared daily limit or a retry hint longer than 15 seconds. See the provider tests for synthetic cases.
