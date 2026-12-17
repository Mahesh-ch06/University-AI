# SRU Buddy conversation upgrade · 16 December 2026

The previous applicant-context release is the comparison point (`b3f6c54`, also the tree merged in `58238eb`). This change covers natural dialogue, honest answers with incomplete evidence, compound requests, multilingual turns and request cost. It retains the existing provider, admissions rules and UI. The evidence below supports a staging review. A live model assessment remains open.

## What a family should experience

| Situation | Previous failure | New behaviour in the scripted replay |
|---|---|---|
| A parent asks about CSE tuition and a specific room | A single-topic answer could miss the room | One tuition card, a separate annual room price and the one-time costs |
| The parent changes the subject to the Mechanical block | A generic referral could end the exchange | Distinguish an unverified location from a choice of course. Say what to check on the campus map. A later quote still uses CSE |
| A daughter has 82% in CBSE. A Marathi question asks what happens if her brother scores 98% | The hypothetical could overwrite the active marks | Use the son's course for the estimate. Keep the daughter's 82% and the son's actual 94% |
| A parent asks whether the gym is *inside* the girls' hostel | A general amenities list could imply a location or be repeated | Explain the limit of the amenities list. When pressed, ask whether residents can reach the gym without leaving their building |
| A family worries about a visa refusal | A generic contact instruction left the risk unexplained | Identify the unknown continuation rule and suggest getting credit recognition, remaining time and revised tuition in writing |
| A family asks about fee reimbursement | The loan instructions required unrelated bank guidance | Separate state scheme coverage from borrowing. Give state-specific checks and preserve joint questions |
| A student asks about the ATM and hostel Wi-Fi | One answer could absorb the other | Give both verified answers together with no answer-model request |

These examples describe code paths exercised with synthetic data. The fallback language may be English when a safe translation is unavailable.

## Why the behaviour changed

1. Previously, single-intent shortcuts ran before the question was fully separated. The new turn reader detects independent requests and refinements. A deterministic combined answer requires supported parts. Personal fees stay inside the calculator. A regular conversation can use the existing structured planning call, with up to six independent requests and a shared decision. The reply can finish without a follow-up.
2. Generic admissions referrals and loan guidance could override a narrower question. Handbook recovery now checks missing concepts and retains source identifiers. A narrow fallback describes the specific uncertainty. An answer with a substantiated negative or a useful partial fact should survive the referral check. English coverage checks can request one replacement draft without tools. The normal answer verifier still runs.
3. Applicant detection missed inflections, native digits and conditional language. These are resolved before academic writes. The conversation's language follows a family switch, while academic details belong to individuals. Anonymous estimates start without the previous person's marks or fees. A submitted form or a real confirmation retains the existing action gates.
4. The old translation check could accept the right alphabet in the wrong language, a repeated price or swapped amounts. Translations now preserve ordered values, programme abbreviations and units and reject confident language mismatches. Identical items share a translation and only rejected items re-enter the batch within the timeout. Mixed-language replies still use the configured language and script.
5. Some work started before the FAQ cache check. Reuse now requires a fresh, non-personal question with compatible language and profile. Hits retain source metadata and precede provider work. The model receives a bounded selection of exchanges (3,600 history characters), with recent and relevant turns prioritised. Tools and checks keep the full scoped state. Independent reads overlap, vector lookup is capped at four queries and local recovery adds at most two passages. BM25 weights are calculated when the handbook is loaded. Tool schemas are reused while the allowed list is rebuilt for each turn.

## Policy and privacy

The fee examples in the conversation are illustrative. The engine continues to enforce programme-specific minimum marks, merit bands and concession rules. For the tested CSE scenarios, 51% is below the calculator's 55% minimum. A 95% scenario with the two described concessions produces potential first-year savings of ₹1,32,000 subject to proof. At 98%, ₹1,36,000 is the merit amount. An additional ₹15,000 is a conditional concession. The existing engine tests the band when adding a second special concession. It does not establish a universal cap on the first one. The answer identifies this distinction, leaves proof pending and avoids assuming an unrelated course.

Only existing facts, approved tools and source passages supply university figures. A plan can suggest a search or indicate an assumption. It cannot certify eligibility, approve a benefit or authorize an action. A retry has no tools. The new per-turn usage record includes elapsed time and numeric counts for completed provider calls, including planning and translation. Missing usage metadata is counted separately. No question, applicant profile, email, phone, credentials or response text is added to this record. No new database fields, API contracts, live transactions, production settings, quotas or runtime dependencies are required.

## Changed files

Paths in the first group are relative to `backend/app/sru_agent/`.

| File | Purpose |
|---|---|
| `agent.py` | Orchestrate scoped reads, verified shortcuts, planning, bounded repair, language checks and cache hits |
| `conversation.py` | Read compound requests and follow-ups, choose relevant history and combine independent public facts |
| `guidance.py` | Identify the decision, distinguish a bare referral from an answer and check missed topics |
| `applicants.py` | Resolve family roles, hypothetical language, anonymous cases and shared language settings |
| `admission_answers.py` | Join supported fee, room, eligibility and visit requests and handle conditional estimates |
| `fee_plan.py` | Recognize selectable, positively described concessions for previews |
| `education_loans.py` | Distinguish state reimbursement and bank borrowing |
| `semantic_router.py` | Split independent clauses without losing surrounding context |
| `understanding.py` | Validate and render focus, strategy, extra questions and temporary scenarios |
| `handbook_context.py` | Bound multi-part search and recover scoped evidence with attribution |
| `knowledge.py` | Index the local BM25 contributions and retain stable ranking for ties |
| `memory.py` | Restrict shared cache reuse by history, state and language |
| `llm_loop.py` | Count completed provider calls and reported usage across concurrent tasks |
| `prompt.py` | Version the change and bound the opening phrases sent to the model |
| `response_builder.py` | Avoid duplicate planning and unsolicited admission hints on focused turns |
| `postprocess.py` | Remove generic praise and filler follow-up questions |
| `lingo/instruct.py` | Guide natural speech in the selected language |
| `lingo/localize.py` | Deduplicate translations, validate hits and bound retries |
| `lingo/normalize.py` | Expand multilingual concept matching |
| `lingo/quality.py` | Check language identity and preserve ordered academic and numeric values |

| Other path | Purpose |
|---|---|
| `backend/prompts/answer_layout.md` | Use an answer-first layout and close naturally |
| `backend/prompts/understanding.md` | Specify a compact, decision-oriented plan without facts or tool authority |
| `backend/tests/test_conversation_quality.py` | Regressions for families, language, answers, retrieval, caching and provider counts |
| `backend/tests/test_admission_hint_conversion.py`, `test_response_length_and_scannability.py`, `test_security_ai.py` | Pin the new prompt revision while retaining the existing behavioural assertions |
| `backend/scripts/eval_conversation_quality.py` | Reproduce the offline failure replay and optionally count text tokens |
| `docs/100-conversation-quality-dec-2026.md` | Record the behaviour, evidence, limitations and rollback |

## Offline results

Each checkout ran the same 63 scripted messages across three suites, five times each. This is 315 message executions per revision. The 24-turn failure replay makes the answer provider return the same bare referral whenever called. Each turn checks for required words or numbers in the final answer. It deliberately tests whether the application can recover from a poor draft. The other two suites check applicant state independently.

| Failure replay, 120 executions per revision | Prior branch | Updated branch |
|---|---:|---:|
| Required content present | 25/120 | 120/120 |
| Exact bare referral still visible | 75 | 0 |
| Scripted answer calls | 110 | 60 |
| Calls per message | 0.92 | 0.50 |
| System and message text, characters | 1,803,465 | 898,760 |
| Input text, estimated Gemma 3 tokens | 467,305 | 233,580 |
| Scripted output, estimated Gemma 3 tokens | 1,540 | 840 |
| Median local turn time | 11.25 ms | 9.05 ms |
| Local 95th percentile | 26.39 ms | 19.76 ms |
| Process CPU time during replay | 3.162 s | 2.832 s |
| Action tools executed | 0 | 0 |

The output estimate counts the same scripted provider reply once per call. Both token estimates omit tool schema, provider formatting, internal thinking and any live planner or translation overhead. The local tokenizer has a different vocabulary from some deployed models. No billable Gemini usage, real production latency or capacity is inferred.

| Existing applicant replays | Calls before → after | Text characters before → after | Median ms before → after | p95 ms before → after |
|---|---:|---:|---:|---:|
| Primary, 25 messages × 5 | 80 → 80 | 1,018,197 → 1,007,568 | 6.96 → 7.45 | 13.74 → 13.45 |
| Additional, 14 messages × 5 | 45 → 45 | 587,759 → 560,129 | 5.74 → 5.69 | 10.37 → 8.84 |

Both versions passed all 175 scored context checks, 60 restoration checks, 25 hypothetical mark and rank checks, 20 narrow widget checks and 5 repetitions of the four-part admission question. The slight increase in primary median time is worth monitoring. Timings varied across local runs. Even after the search changes, an earlier 120-turn run had p95 of 30.42 ms before the last multilingual shortcut was added.

### Reproducing the checks

Use two clean checkouts named `pre-quality` (at `b3f6c54`) and `sru` (the upgraded branch). The commands below assume the project dependencies, a disposable local PostgreSQL and Redis, no external networking and no provider keys. The run used Python 3.12.16 and Node 24.24.0. The optional text estimate used SentencePiece 0.2.3 outside the application. The model file `gemma3_cleaned_262144_v2.spiece.model` is the artifact pinned by the installed google-genai SDK at Google gemma_pytorch commit `014acb7ac4563a5f77c76d7ff98f31b568c16508`. The script checks its SHA-256. Omit the tokenizer argument to skip token estimates.

```bash
unset GEMINI_API_KEY GEMINI_API_KEYS GOOGLE_API_KEY LLM_API_KEY
for project in pre-quality sru; do
  (cd "$project/backend"
   export PYTHONPATH=.
   python ../../sru/backend/scripts/eval_conversation_quality.py --repeat 5 --tokenizer ../../gemma-eval.spm
   python ../../sru/backend/scripts/eval_applicant_context.py --repeat 5
   python ../../sru/backend/scripts/eval_applicant_context.py --extra --repeat 5)
done
cd sru/backend
export LLM_PROVIDER=ollama EMBEDDING_PROVIDER=ollama LLM_BASE_URL=http://127.0.0.1:11434
python -m alembic upgrade head
python -m pytest -q --tb=short --ignore=tests/test_production_health_script.py -rs
python -m pytest -q tests/test_round2_database.py
cd ../frontend
npm test
npm run lint
npm run build
node_modules/.bin/playwright test --project=chromium
```

The execution environment also disabled provider transports with a local pytest plugin and blocked external sockets in the Python test process. Browser tests used the project's fake API, an offline Chromium binary and local-only host resolution. A production health test references the deployed Render host. The final local suite excluded that module after the environment stopped a broader run. No requests to the deployed service are needed to reproduce the application tests.

### Regression results

| Check | Observed result |
|---|---|
| Backend with the production health module excluded | 3,395 passed, 3 skipped, 50 warnings |
| New conversation tests and the skipped database test with a fresh local database | 54 passed, including 53 conversation tests. The other two skips require removed Git history or another handbook copy |
| Frontend scripts | 3,716 checks passed, including 3,513 calculator checks |
| Chromium widget journeys with a fake API | 70 passed |
| TypeScript and Vite build, frontend lint | Both passed. The existing bundle-size warning and 21 lint warnings remain |

## Release and rollback

Review on the feature branch. The results cover scripted behaviour and factual invariants. Coverage and uncertainty checks are heuristics. They can miss an unfamiliar paraphrase or require a clarification. A controlled staging sample should test fresh questions, Roman and native language fluency, conflicting evidence, repeated same-topic requests and first-token latency when a draft has to be held for review. Include independent native speakers and an admissions reviewer. Reconcile the combined-discount wording with the official fee owner before promising the additional concession. A paid provider pilot and a larger load exercise need separate approval. No live Gemini, production throughput, 5,000-person test, subjective quality score, CRM submission or payment is claimed here.

To review the old behaviour, switch a clean worktree to `b3f6c54`. To reverse this upgrade after a future squash merge, revert that one merge on a rollback branch. If integrated as separate commits, revert just these changes in reverse chronological order. Run the applicant and language regressions before releasing. There is no schema migration to undo. The prompt revision separates FAQ cache entries. Leave the shared database, Redis contents and main history intact.
