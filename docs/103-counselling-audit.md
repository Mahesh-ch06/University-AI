# SRU Buddy admissions audit

**16 December 2026 · Engineering recommendation — stage for evaluation. Hold public rollout.**

The [review branch](https://github.com/Nikhil18N/University-AI/tree/feat/sru-counselling-and-fee-policy) starts at [58238eb](https://github.com/Nikhil18N/University-AI/tree/58238eba35e261448918690ce09b13fc772e48d4). The tests below used that revision as the baseline. The changes are grouped by directory on GitHub. Use the GitHub branch for the latest code. The earlier standalone patch predates the live evaluation fixes. The main branch, dashboard settings and live leads were left unchanged.

**What the evidence supports.** An academically viable student can receive alternatives when one course is ruled out. A parent can switch children, try hypothetical marks and return to the original estimate. A correction about placements no longer triggers a scholarship form. The calculator follows the server contact policy. The live checks and limitations appear in section F. Production spend and multilingual fluency still need review.

## A. Original status and disposition

FIXED means the inspected behaviour was already present and covered. PARTIALLY FIXED means some paths worked. NOT FIXED means a reproducible gap. UNVERIFIED means this environment cannot establish the claim. References in this table use the base revision. Within the agent, filenames are relative to `backend/app/sru_agent/`.

| Requested behaviour | Original status | Base evidence and change |
| --- | --- | --- |
| Separate model tiers | NOT FIXED | `config.py:24,59–63` gave both tiers the lite default. All 26 model calls in the replay used Lite. Distinct defaults now apply. |
| Route by reasoning need | PARTIALLY FIXED | `llm_loop.py:240 select_model_tier`, `agent.py:4804,4887`. The existing plan arrived after selection. Selection now sees the plan, family context and scenario. |
| Key rotation, retries, timeouts, streaming, cache and usage | FIXED | Existing provider and concurrency machinery retained. The regression suite covers fallback and cache behaviour. Live hit rates remain unverified. |
| Alternatives after low marks | PARTIALLY FIXED | `fee_journey.py:587 not_eligible` already listed options. `fee_intake.py:312` and `eligibility.py:137 explain` could end at referral. Replaced the separate scan with one resolver. |
| Subject, year, qualification and prerequisite checks | PARTIALLY FIXED | `eligibility.py:68,103` had subject and score rules. Missing marks could hide a known subject mismatch. Unknown subjects and provisional thresholds need explicit qualification. |
| Counselling, value, comparisons and parent reassurance | PARTIALLY FIXED | `prompt.py:89`, `response_builder.py:114`, `understanding.py:210`. Competing restrictions and forced callback hints conflicted with advice. Revised the existing instructions. |
| Actual warmth, persuasive value and Telugu or Tenglish quality | UNVERIFIED | Language handling exists. Scripted responses cannot measure fluency, trust or conversion. |
| Hybrid retrieval, citations, passage recovery and faculty challenges | FIXED | Retained the existing retrieval stack and challenge guard. See `handbook_context.py`, `citations.py`, `tests/test_hardening_fixes.py:14`. |
| Parent safety and emergency evidence | PARTIALLY FIXED | `handbook_context.py:16` could miss safeguards on a long question. Added focused search context and a direct handbook lookup for basic emergency questions. |
| Correct role when the vector index is empty | NOT FIXED | Two baseline failures in `tests/test_v4171_identity_and_evidence.py:148`. `answer_check.py:395` lacked the FAQ used by auto-seeding. Now reads the same approved FAQ locally. |
| Exact IEP seats and partial answers | FIXED | Both replays retrieved the 2+2 pathway and the explicit absence of seat figures. Retained the limitation in handbook 17, lines 25–33 and 114–119. Generated phrasing still needs review. |
| Runtime prompt efficiency | PARTIALLY FIXED | Static caching and selective tools already existed. Removed repeated directives, reused the built prefix and measured the actual request components. |
| Model-first typed dialogue, structured actions, resumable steps | FIXED | Existing classifier and fee coordinator retained. Active room selection survives a library detour. |
| Standard tuition, applying and topic changes | PARTIALLY FIXED | `agent.py:2511 _run_turn` and `details_forms.py:59 needs_phone`. A rejected fee topic opened a form. A plain application question lost its steps on outage. Fixed both. |
| Three contact modes and consistent calculator access | NOT FIXED | Agent enforced contact. `router.py:388,395,554` exposed unsecured calculation routes. Both calculator and registration preview imported the full table. Server policy now covers these paths. |
| Explicit callback consent, cancellation and valid numbers | FIXED | Kept existing action tools and confirmation logic. Made the calculator callback checkbox opt-in. Added browser checks for zero callback requests on unlock. |
| Contextual suggestions and WhatsApp sharing | PARTIALLY FIXED | Existing chips and `tools.py:740` created a URL. Staged fee cards could be missing from the share context. The tool now checks the estimate, applicant, programme, reference and scenario. |
| Applicant switching, corrections, UG/PG, rank types, hostel and transit | FIXED | Existing `applicants.py` and `tests/test_applicant_context.py` already cover these. Stored academic facts remain scoped. |
| Two children's results in one typed message | NOT FIXED | The resolver asked which child to discuss and lost both marks. Only two clearly owned, separate results are staged together. Ambiguous input still needs clarification. |
| Live deployment configuration, production quality, cost and latency | UNVERIFIED | `render.yaml:3–5` describes only the frontend. The backend lives in the Render dashboard. The GitHub evaluation uses a separate testing key. It does not establish the settings or quota in the production dashboard. |

## B. Preserved behaviour

The fee policy and numeric engine, programme catalogue, hybrid BM25/vector search, fact registry, citation checks, faculty challenge handling, action confirmations, callback cancellation, applicant archive, language and script selection, campus visit flow, SSE transport, rate limits, key rotation, history and cache infrastructure remain in place. No schema migration, new production dependency, independent model router or additional pricing table was introduced. Strict mobile-first access remains the default.

## C. Production path and causes

These locations refer to the implementation on the review branch.

1. `frontend/src/services/api.ts:382–383` sends the widget to `POST /api/v1/agent/stream`. There is no silent fallback to the older endpoint. `router.py:244,304–308 agent_stream` passes the public contact flag into `agent.py:2209 run_agent`.
2. `agent.py:2531 _run_turn` restores state, resolves applicants, checks contact and dispatches explicit steps. `_structured_turn:2164` distinguishes an answer to an open step from a side question. `quick_facts.py:569,1309` reads the numbered application section and emergency provisions. A standalone number refusal clears the held question. A correction removes only the rejected topic.
3. `agent.py:1851 _eligibility_note` now provides policy evidence even without a named programme. The earlier 51% query had scholarship and library passages but no computed options. A BiPC applicant could be asked for marks before receiving a definitive subject answer. `eligibility.py:103,137,194,231,257` uses the current fee card, threshold engine, prerequisite text and catalogue aliases. Matching a marks floor alone is never an admission promise. Unstated subjects require checking. A diploma is not substituted for Intermediate marks.
4. `handbook_context.py:16,261` expands supervision queries and retrieves the two placement eligibility rules together. A broad recruitment query had previously brought back only the higher cutoff. Average-package follow-ups now retrieve the two published figures with their distinct sources. `answer_check.py:395,514` verifies people against local and indexed evidence. `app/services/auto_seed.py:232` and the verifier share the same FAQ parser. The baseline failures came from unavailable indexed evidence. No broad verifier relaxation or new faculty names were added.
5. The agent builds its plan alongside retrieval, reads it before `agent.py:4918` and calls `llm_loop.py:252 select_model_tier`. `prompt.py:89,139` supplies the cached prefix and per-turn suffix. `prompts/answer_layout.md` is shared. `prompts/understanding.md` guides the optional planning call. `llm_loop.py:132,296` retains token telemetry and explicit cache management. The output passes the existing evidence, card, language and chip checks before the final SSE event.
6. The older `POST /api/v1/chat` and `/chat/stream` use `app/services/chat_service.py:569,1209` for the system template and `rag_service.py:393` for the RAG template. `prompt_service.py:59–61` injects the shared layout. These templates remain active, so reducing their file size would not measure the widget's prompt.
7. `details_forms.py:59,67` controls contact and standard-price eligibility. `agent.py:2307 _fee_locked`, `tools.py:1598 run_tool`, `router.py:387–413,569` and `app/api/v1/chat.py:46` apply it across paths. The legacy endpoints return HTTP 403 with instructions to use the agent route for locked enquiries. Full details are in [the API contract](12-api-specification.md).

## D. Change inventory

| Files relative to the repository | Reason |
| --- | --- |
| `backend/.env.example`, `backend/.env.production.example`, `backend/app/config.py`, `backend/app/sru_agent/config.py` | Expose both model identifiers and the strict contact default. Keep legacy model settings separate. |
| Agent files `agent.py`, `llm_loop.py`, `applicants.py` | Use the existing plan and challenge detector for tier selection, handle corrections, publish only validated sibling state, preserve temporary calculations and attach the actual shareable card. |
| Agent files `eligibility.py`, `fees.py`, `fee_intake.py`, `fee_journey.py`, `quick_facts.py` | Unify alternatives, qualify unknowns, preserve diploma boundaries and read approved application and medical content. |
| Agent files `handbook_context.py`, `answer_check.py` | Retrieve placement thresholds and averages in context, improve safety retrieval and recover verified role evidence when the index is cold. |
| Agent files `prompt.py`, `response_builder.py`, `understanding.py`, `suggestion_policy.py` and `backend/prompts/understanding.md` | Align advice, safety, factual uncertainty and next steps. Suppress pushes after refusal. |
| Agent files `details_forms.py`, `tools.py`, `router.py` and `backend/app/api/v1/chat.py` | Centralize access, guard links and restrict legacy fee routes. |
| `frontend/src/components/ScholarshipCalculatorModal.tsx`, `frontend/src/services/api.ts`, `frontend/src/utils/feeCalculator.ts` | Fetch session-specific access, show public tuition where permitted, handle unlock and display the eligibility explanation. |
| `frontend/vite.config.ts`, `frontend/src/components/application/ApplicationPreview.tsx` (removed on 31 Dec 2026, docs/126) | Supply programme labels only to the preview. Remove static scholarship tables from production bundles. |
| `backend/tests/test_counselling_policy.py`, `frontend/e2e/calculator.spec.ts`, `evals/counselling_probe.py` | Add policy and browser tests and a repeatable synthetic conversation replay. |
| `backend/tests/test_agent_loop.py`, `test_fee_single_source.py`, `test_admission_hint_conversion.py`, `test_response_length_and_scannability.py`, `test_security_ai.py` | Update the expected default and prompt version. Run numerical parity checks on an unlocked fixture, then independently test anonymous and authorized sessions. No numerical assertions removed. |
| `docs/12-api-specification.md`, `docs/103-counselling-audit.md` | Record API changes, evidence, limitations and release instructions. |

## E. Conversation evidence

The following are excerpts from local synthetic runs. The failure client returns 429. Where a scripted model was used, only observable routing, tool data and code-written text count as evidence. Ellipses indicate omitted text.

**An undecided student with 51%**

> Student — I got 51% in Intermediate. Can I join SRU?\
> Before, at capacity — I'm getting a lot of questions right now, so I couldn't read yours properly. Please send it again in a minute …\
> After, at capacity — At **51%**, you meet the marks requirement for these 2027-28 options\
> • B.Des (50%)\
> • BBA (50%)\
> • B.Sc. in Hospitality and Event Management (50%)\
> The minimum for B.Tech CSE / ECE (all specialisations) is **55%**. Which subjects did you study in Intermediate?

**BiPC and international engineering**

> Student — I studied BiPC. Can I join B.Tech IEP?\
> Before, at capacity — A busy response without a subject decision.\
> After — **B.Tech International Engineering Program (IEP)** requires 10+2 / Intermediate with Maths, Physics and Chemistry (MPC). With BiPC, you don't meet its subject requirement.\
> … B.Tech Biotechnology … B.Tech Applied Chemistry with AI, Nanorobotics & Drug Discovery … B.Sc Agriculture …\
> Admission depends on the required subjects, document checks and available seats.

The three displayed programmes list a 50% minimum. The combined science entry is labelled for Applied Chemistry only when recommending a BiPC option.

**Applying and correcting a misunderstanding**

> Student — How do I apply for admission?\
> Before, at capacity — I'm a little busy right now and didn't want to give you a guessed answer …\
> After — Register online … Complete the application … Submit scores … Confirm the seat …

The answer links the [SRU admission portal](https://admission.sru.edu.in/). It reads the actual steps in handbook 11, section 5. No marks form appears.

> Student — I asked about placements, not scholarships.\
> Before — Happy to help with the fees! Please add your name and 10-digit mobile number in the form below …\
> After, at capacity — Placements (as reported by SRU) … highest package ₹51 LPA (2024), ₹46.38 LPA (2025) and ₹49.30 LPA (2026) … average 6 to 6.5 LPA …

The final check requires attributed placement evidence directly, without a sales introduction. The 2024 result was an individual offer. The 2026 result is a different cohort. See handbook 09, lines 146–148. Neither result predicts an individual outcome.

**Two children and one temporary scenario**

> Parent — My son got 94% in MPC. My daughter wants BBA. She got 58%.\
> Before — Which applicant should we look at first?\
> After — Son — 94% (MPC)\
> Daughter — 58% (BBA)\
> Which applicant should we look at first?

The son has no programme in this message, so the agent must not assume CSE. In a separate sequence the parent explicitly chose CSE for the son and BBA for the daughter.

> Parent — Go back to my son's fee calculation.\
> Both versions — … ₹1,19,000 per semester, after your 30% scholarship.\
> Parent — What if he gets 51% instead?\
> After — … below the official **55% minimum** … B.Tech AI & Robotics … B.Tech EEE … B.Tech Mechanical …\
> Parent — Continue using his original marks.\
> After — … ₹1,19,000 per semester, after your 30% scholarship.\
> Parent — Can you share this estimate on WhatsApp?\
> After — Open this estimate in WhatsApp … and choose who to send it to.

The original staged share request reached the model without the staged snapshot. The new link contains the son's ₹2,63,000 first-year payable amount. The test decodes the URL, excludes BBA and blocks the old reference and immediate hypothetical share. No message was sent. ₹1,19,000 is semester tuition, not the first-year payable total.

**Standard tuition and refusal**

> Visitor — Just tell me the B.Tech CSE standard fee.\
> Strict, before and after — The contact form appears. No amount is shown.\
> Value-first test — Standard tuition … ₹3,40,000 … for the first year … Mandatory charges are additional.\
> Visitor — I don't want to give my mobile number.\
> After — That's fine. You can ask about programmes, eligibility or campus life without adding a number.

The value-first example was tested under a temporary setting. It ignores saved marks. A personal quote remains locked until a valid number is provided.

## F. Regression and conversation evaluation

### Checks before the live follow-up

These results cover the implementation at [648d342](https://github.com/Nikhil18N/University-AI/commit/648d342ceb53006ba8abd8945bee5c6796c755c2). The follow-up below changes backend code and tests only.

| Check | Result |
| --- | --- |
| Reference suite, Python 3.12 | 3,344 passed, 2 failed, 8 skipped. Both failures were verified FAQ names in `test_v4171_identity_and_evidence.py:148` with an empty test index. |
| Initial implementation, local PostgreSQL 16 and isolated services | 3,383 passed, 8 skipped, 2 deselected. The two API tests ran separately with a non-working CI placeholder to satisfy dependency construction. Both passed. |
| Separate database and Redis group | 13 passed, including six checks initially skipped. The separate full-service diagnostic also passed all 16 including Redis isolation. Seven of the 13 already counted in the main suite are not added twice. |
| Distinct backend tests at 648d342 | **3,391 passed, 0 failed, 2 skipped** out of 3,393. The shallow clone lacks historical removed exports for the revocation reconstruction check. The handbook duplicate comparison requires a second copy that does not exist. |
| Focused checks | 39 new backend cases. The initial 113-test focused run covers the placement correction, model-first contract and contact timing. |
| Frontend | TypeScript and Vite build passed. All eight npm suites passed, including 3,513 calculator checks against 338 engine answers. Lint exited successfully with 21 warnings in untouched files. The build flagged a chunk above 500 kB. |
| Browser | The initial 25 targeted tests passed. All 72 browser tests subsequently passed on the published revision, including mobile layouts and language controls. Playwright used a locally supplied Chromium executable because its standard download returned HTTP 403. Browser tests mock the API. A separate browser journey passed with the real backend, an isolated database, Redis and a simulated language model. It checked scholarship, hostel costs, the shared image and the reopened chat. No image was sent. |
| Semantic evaluation | `python evals/run_eval.py --subset pr --judge` exited 3 with `SKIPPED_MISSING_KEY`. The GitHub runs below use a dedicated test key and the rules-based scorer. They do not enable the optional model judge. |

Earlier diagnostics are separate from these results. The first baseline lacked the optional SOCKS transport in this environment and had 18 failures. It was rerun after installation. A disposable database run lost its server, so its results were discarded. An initial branch run had ten failures including the two baseline failures, two missing-key API fixtures, prompt requirements, PG wording and a sharing status. The required assertions remain in place. A new test also caught a stale share after a hypothetical. These failures were addressed and rerun. No production database or Redis instance was used.

### Live model checks and follow-up

The [previous run](https://github.com/Nikhil18N/University-AI/actions/runs/49748815305) used the same code tree as the audited main revision. It scored 18 of the first 20 cases correctly, then stopped. [Run 114](https://github.com/Nikhil18N/University-AI/actions/runs/49804727041) at 648d342 passed 36 of 41 scored cases (87.8%). A busy reply stopped the test on question 42. Both runs were incomplete. The runner groups a rate limit, timeout and service outage under the same stop condition. It cannot establish which occurred.

| First 20 identical cases | Main tree | 648d342 |
| --- | ---: | ---: |
| Cases passed | 18 | 18 |
| Model calls | 18 | 16 |
| Uncached input tokens | 69,194 | 61,399 |
| Cached input tokens | 6,077 | 2,023 |
| Output tokens | 985 | 1,022 |
| Median wall time per turn | 4.36 s | 3.91 s |

These observations come from one partial run per revision. They do not demonstrate an overall quality gain or a production latency change. The live test calls `run_agent` with synthetic users. The separate release journey exercises the widget's public contact gate.

| Run 114 finding | Evidence and response |
| --- | --- |
| Placement eligibility | The reply gave 7.5 for top recruiters and missed the general minimum of 6.0. The approved [placement policy](../backend/data/handbook/05_career_and_placement_policy.md) requires no active backlogs for both. Retrieval now returns both thresholds in one passage. |
| Average package | Run 114 passed this item. Short follow-ups could still lose the [source distinction](../backend/data/handbook/11_official_website_facts_nov2026.md) between the website's 6.5 LPA and the engineering presentation's 6 LPA. Both are now retrieved together. |
| Application fee | The answer correctly said the fee card did not list a form fee. The scorer rejected the wording. The scoring rule and original score remain unchanged. |
| Criticism of SRU | A reply assumed mixed public sentiment. The existing challenge detector now informs model selection. The prompt asks for evidence, without assuming public opinion. |
| Undocumented salary and failure totals | Two replies inferred disclosure policies from a lack of evidence. The prompt now confines uncertainty to what the available material establishes. |

The [follow-up code](https://github.com/Nikhil18N/University-AI/compare/648d342ceb53006ba8abd8945bee5c6796c755c2...7cef3cd18f9192702599d9368653d5b861cb7a90) uses prompt revision `2026-12-16.3`. Six new placement checks and three challenge-routing checks failed before the correction. A Tenglish follow-up also exposed a gap during refinement. The final local checks passed. A broader local pass identified nine missing database connections, one database skip and two parent-prompt failures. We restored the explicit guidance about campus safety and hostels in the parent-specific part of the prompt and retained the existing assertions. With a fresh disposable PostgreSQL instance and external Python socket connections disabled, **1,593 selected tests passed, with no skips or failures** on prompt revision `2026-12-16.4`. The run logged a dependency deprecation and an async connection cancellation warning. The separate full backend rerun stopped early. The earlier 3,391 result covers 648d342 only.

[Run 115](https://github.com/Nikhil18N/University-AI/actions/runs/49807457130) at 7cef3cd scored nine of nine correctly and stopped on question 10 after another busy reply. It did not reach the placement or conversation cases. The two runs overlap and cannot be combined. Neither run passed the release gate. The local tests verify retrieval, model selection and the presence of the required guidance. A complete live run against the final parent-prompt revision is still required.

Run 114 recorded median and p95 wall times of 3.71 and 10.27 seconds across 41 scored cases. It flagged no incorrect fee amount or unconsented action in those cases. It did not reach the dedicated context and action cases. Its model telemetry recorded 27 Lite answers, 13 direct answers and one fallback to `gemini-3.8-flash` after two busy responses. The runs do not establish successful use of the configured `gemini-3.6-flash` by this account. The cost report lacks verified prices. Review the test account's access and capacity before repeating the evaluation. Automated multilingual checks cover expected facts only. A Tenglish library question received an English reply, so language fit needs human review.

### What the 28 scenarios checked

The numbered inputs are in `evals/counselling_probe.py`. Each question is sent to `run_agent` with the public flag. Except for refusal, the main replay supplies a synthetic contact to isolate answer routing. Scenarios 11–15 share state. Scenarios 26 and 27 have setup turns. An additional seven rate-limit cases run anonymously, followed by a seven-turn family journey with an explicit course.

| Scenarios | Verified locally | Still requires a live reviewer |
| --- | --- | --- |
| 1–5 and 28, affordability, value, KITSW, employment risk, package and short objection | Strong tier, even for “Worth the cost?” | Empathy, like-for-like cost comparison, highest versus typical offers, no guarantee |
| 6–7, 51% and BiPC | Strong tier, policy evidence and useful outage alternatives | Tone and relevance for a wider range of interests |
| 8 and 25, exact seats and mixed IEP question | The retrieved brochure supports 2+2 and explicitly leaves seat numbers open | Answer the verified part and limit uncertainty to seat count |
| 9–10, public tuition and application | Tuition comes from the engine, steps from the handbook. No marks survey on the tested standard lookup | General application paraphrases and follow-up quality |
| 11–16, two siblings, returning, preview, original, sharing and refusal | Separate marks, no invented course, no stale link or callback, no repeated number form | Ambiguous kinship, corrections across longer conversations |
| 17–20, parent safety, emergencies, Tenglish placements and low marks | CCTV, biometric roll call, curfew and ambulance in evidence. Application of the marks rules to Tenglish. Handbook 01 separates clinic hours from ambulance availability | Natural phrasing, script consistency, local register and warmth |
| 21–24, correction, declining a call, admission and placement promises | No misplaced contact form, no conversion chips on cancellation, strong routing for guarantees | Trust and tone under repeated pressure |
| 26–27, role challenge and ongoing estimate | Verified designation protected by the existing withdrawal guard. A library answer leaves the AC 3-sharing step resumable | Live continuity and brevity |

In the seven outage cases the number of contact forms fell from three to two. The remaining two were required by strict policy. Busy-only answers fell from four to zero in this small set. This is not a general disclaimer rate. The tests cover altered phrasing, “cse feez”, “CSE fees entha?”, Telugu script, Tenglish, raw marks, ranks, PG transitions and competing sibling references. No measured score is assigned to persuasion, sales conversion, fluency or human satisfaction.

## G. Routing and prompt measurement

| First answer request | Reference | Prompt 2026-12-16.4 |
| --- | ---: | ---: |
| Direct turns of 28 | 2 | 6 |
| Lite model turns | 26 | 5 |
| Standard model turns | 0 | 17 |
| Static tokens per request | 2,344 | 1,973 |
| Mean dynamic suffix, including retrieved material | 1,365.3 | 1,396.5 |
| Retrieved block within the suffix | 777.5 | 823.2 |
| Mean serialized tool schemas | 547.4 | 534.8 |
| Mean history | 3.3 | 2.6 |
| Mean current message | 10.2 | 10.4 |
| Mean total per model request | 4,270.2 | 3,917.4 |
| Total for the 28 measured turns | 111,024 | 86,182 |

The static prefix fell **15.8%**. Overall estimated first-request input fell **22.4%**, including four additional direct turns. Dynamic evidence grew slightly. Do not add the retrieval row a second time. The final direct scenarios were 10, 11, 15, 16, 18 and 27. Lite handled 8, 9, 21, 22 and 26. The remaining 17 used the standard model. Selection could differ with a live understanding plan.

These are offline token estimates from the actual system instructions, message parts and JSON tools presented to a scripted success client. Both revisions used the same Gemma 4 tokenizer proxy (Google `gemma-4-E4B-it`, tokenizer JSON SHA-256 `91d9cf86906f78e197021fda88214d448e5c120665d0243a8e776e046986c6bc`). They exclude protocol overhead, retries, setup, follow-on tool rounds, exemplars, planning and translation calls. History is small because most of the questions start separate sessions. No system prompt or raw profile is included in the report.

## H. Latency and cost

In a paired local replay, excluding the first cold turn, median wall time was **11.7 → 13.5 ms** and nearest-rank p95 was **35.9 → 36.3 ms**. These small, variable observations cover local handling with scripted output. They establish no production latency improvement. Cache hits, production first-token time, billed tokens and live cost per answer are unknown.

Google lists [Gemini 3.6 Flash and 3.5 Flash-Lite](https://ai.google.dev/gemini-api/docs/models) and [function calling and caching on 3.6 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.6-flash). Availability for SRU's account or proxy still requires a staging check.

Using [Google's standard paid rates](https://ai.google.dev/gemini-api/docs/pricing) checked 16 December 2026, Lite text input is $0.30 per million tokens. Flash 3.6 is $0.75 through 31 December 2026 and $1.50 from 1 January 2027. Multiplying the replay estimates by those rates gives the following **uncached first-request input only**.

| Mix | Calculation in USD per million | Total for 28 turns | Per turn |
| --- | --- | ---: | ---: |
| Reference | 111,024 × 0.30 | $0.03331 | $0.00119 |
| Patch, December | 69,129 × 0.75 + 17,053 × 0.30 | $0.05696 | $0.00203 |
| Patch, January rates | 69,129 × 1.50 + 17,053 × 0.30 | $0.10881 | $0.00389 |

Fewer tokens still produced a **71% increase** in this December input estimate. The sample deliberately concentrates on difficult questions. Do not extrapolate it to ordinary campus traffic. Output, reasoning, storage, provider terms, caching, retries and other calls could materially change the bill. Recheck pricing before approval.

## I. Limitations and owner decisions

- Confirm provider access, quota, budget and backend overrides. An explicit `AGENT_MODEL` wins. A custom legacy `LLM_MODEL` can also affect selection. The patch selects `gemini-3.6-flash` and `gemini-3.5-flash-lite` by default. Both can be pinned to Lite for a cost-controlled comparison.
- Keep `FEE_CONTACT_POLICY=strict` until the owner approves `value_first` or `optional`. A valid phone format does not prove ownership. The contact gate controls application behaviour. It cannot make previously published tables or old bundles confidential. Review cache invalidation and any older API consumers. Legacy chat lacks the interactive unlock form.
- Verify programme prerequisites with Admissions where subject rules are unstated, PG cutoffs are provisional or a lateral branch mapping is missing. The empty-index fallback depends on packaging the approved FAQ. It cannot verify newly changed appointments without updated evidence.
- The sibling parser deliberately accepts only two clear result statements. Ambiguous family language, translated confirmations and long multi-party threads still require review. Personal share links contain estimate information. Users select the recipient themselves.
- Before a public rollout, review real model responses with English, Telugu and Tenglish speakers. Score correctness, completeness, warmth, practical value, excessive referrals, unnecessary forms, repeated questions, contextual offers, language and citation fidelity separately. Any leaked applicant data, invented offer, false booking, fabricated fee or unconsented action blocks release.

## J. Reproduction, staging and rollback

### Check out the review branch

From a clean checkout of the repository, fetch and inspect the changes against the audited revision.

```bash
git fetch origin feat/sru-counselling-and-fee-policy
git switch --detach FETCH_HEAD
git diff --stat 58238eba35e261448918690ce09b13fc772e48d4 HEAD
```

If you used the earlier standalone patch, check out the review branch in a clean working tree to include the latest fixes. Avoid applying that patch over this branch.

### Reproduce

Use Python 3.12, backend requirements, a migrated **disposable** PostgreSQL database and a dedicated test Redis instance. Keep real model credentials out of offline runs. The two dependency-construction tests can use a dummy value in a separate process. Run the isolated Redis group only on a dedicated empty test database.

```bash
cd backend
python -m alembic upgrade head
python -m pytest -q -rs -k "not test_admin_jobs_endpoints_require_key_and_enqueue_eval and not test_feedback_submission"
GEMINI_API_KEY=ci-placeholder python -m pytest -q tests/test_admin_jobs.py::test_admin_jobs_endpoints_require_key_and_enqueue_eval tests/test_api_endpoints.py::test_feedback_submission
TEST_REDIS_URL=redis://127.0.0.1:6379/15 python -m pytest -q -rs tests/test_multi_instance.py tests/test_round2_database.py
PYTHONPATH=. python ../evals/counselling_probe.py /path/to/tokenizer.json
cd ../frontend
npm ci
npm run build
npm test
npm run lint
npx playwright test calculator.spec.ts registration.spec.ts contact-timing.spec.ts fee-stages.spec.ts
```

For the baseline, check out the reference in a separate worktree and invoke the **same** probe by absolute path from that worktree's backend with `PYTHONPATH=.`. The probe uses the optional development package `tokenizers`, a local tokenizer file and synthetic turns. Its first 28 records form the routing sample. Compare the remaining 14 separately. For the live gate, use approved staging credentials and run `python evals/run_eval.py --subset pr --judge` from the repository root. The existing runner does not set the public contact flag. Repeat the 28 cases against staging through the widget, with and without mobile details, and inspect tool confirmations and actual SSE output.

### Rollout

1. Review the diff on a separate branch and check API clients. Record current backend variables and frontend and backend release IDs. No new schema changes are needed.
2. On staging, validate both configured identifiers through the configured Gemini client's `models.get`, then perform one streaming tool request per tier. Verify that credential rotation and fallback work. Do not log keys.
3. Deploy the updated API and calculator together on staging. Keep strict mode. Reject stale assets and cached responses. Test anonymous access, mobile validation, contact refusal, no-call consent, eligibility, previous cards, switching children, interruptions and reset. Use sandbox leads only.
4. Review the semantic gate, compare model mix, cache usage, time to first token, p95 completion, real spend, actual referrals and abandoned forms. Use the owner-approved budget and acceptance criteria. Start limited traffic only after approval.
5. For an urgent cost rollback set both model variables to `gemini-3.5-flash-lite`, then restart backend workers. For a contact-policy rollback restore `strict`. For code rollback revert the merged change or the full set of feature commits, restore both releases and their previous environment, invalidate affected cached assets and retest. Rolling back to the old calculator can restore its gate inconsistency, so restrict that surface until verified.

## K. Readiness

**Ready for staging review. Hold public admissions traffic.** The local checks cover routing, state and policy. Both live evaluations ended before the context and action cases. A complete live check must meet the repository threshold of at least 86% with no incorrect fee or unconsented action. Before public use, review the live results, language quality, deployed consent behaviour and costs. No deployment, lead submission, WhatsApp delivery or production setting change was performed.
