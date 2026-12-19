# Gemini configuration for the admissions assistant

Set `GEMINI_API_KEY` to one server-side secret. Chat, the tool-calling agent, embeddings, live evaluation and catalogue generation use that setting. The application ignores legacy plural and Google aliases. A list in the canonical field fails validation. OpenRouter has its own settings.

The current GitHub Actions workflow maps one repository secret named `GEMINI_EVAL_API_KEY` to `GEMINI_API_KEY`. The repository secret name is a binding only. Configure the same approved value in both places. Never provide the credential as a Vite variable, workflow argument or log entry. Budget for evaluation traffic and use trusted branches only.

Keep the existing model settings. The client enforces a timeout, bounds concurrency, retries transient errors with jitter and backs off after daily quota exhaustion. An unavailable provider can return a deterministic answer. Such answers do not count towards the live generation minimum. A partial stream must never replay from the beginning.

## Rollout

1. Provision the canonical secret before deploying. Validate the staging service and check model usage without printing credentials.
2. Run the provider, quota, agent action and live evaluation checks. Confirm that staff contact requires deliberate consent.
3. Remove unused aliases from the service after verification. Keep the previous deployment and its settings available for rollback.
4. Deploy the image with writable uploads and Chroma storage for the runtime user. Check an existing mounted volume separately because a mount can override the image's permissions.

See `app/config.py`, `app/providers/factory.py`, `app/sru_agent/llm_loop.py`, `tests/test_gemini_provider.py` and `evals/extended_chat.py`.
