# 43. Model-first understanding: no keyword routing for typed questions (v4.17.0, 25 Nov 2026)

## Why

Typed questions were routed by keyword and phrase rules before the language model ever saw them. Similar words
picked the wrong canned reply. Examples from a student chat:

* "standard fee of cse" → the saved-details prompt;
* "how is ru" and "im from delhi" → the scholarship text and fee summary sent again;
* "Placement record" → a false "couldn't verify amounts" note;
* "about sru" → the 19 special concessions.

When every Gemini key was resting after a rate limit, the fallback also chose a canned text by keyword:

* the programme / hostel / eligibility overviews;
* a fee parsed from the words;
* a handbook passage found by keyword search.

These were the "stale" answers. Most were about something else.

## How a message is handled now

`agent.run_agent` decides once per turn whether the turn is **structured** (`_structured_turn`). The decision uses
facts about the turn, never the topic words.

| Turn | Handled by |
|---|---|
| Typed question (the default) | **The model.** It gets the whole conversation, the student's saved details, the verified facts (`fact_service.retrieve`), the handbook passages, and the tools: fee engine, eligibility, programme info, faculty, callbacks, videos. |
| A chip, card option or tile the bot offered (`source: "button"`) | That button's fixed flow (fee steps, scholarship form, concession table, callback…). |
| A submitted form, or "use my saved details" | The fixed flow. |
| A typed answer that the open fee step's own parser accepts | The fee step continues. |
| A short reply (≤ 8 words, not a question) while the bot waits on its own question (a callback being arranged, "shall I prepare your fee chart?", a fee step, a "which aspect?" question) | That step. |
| A message with a phone number | The callback / number flow, so the number is saved exactly. |

A *question* typed during an open step goes to the model. The model sees the step in the conversation. The step
stays open, and its "continue" chip brings the student back. A stale "which aspect?" question or fee-chart offer
is closed when the student asks something else.

Unchanged:

* **Security:** the prompt-injection / adversarial guardrail runs before anything else, for every turn.
* **Fees:** amounts come only from the fee engine. The model calls `calculate_fee`. The answer self-check
  (`answer_check`) rejects any amount that is not an engine amount. For typed questions, no fee is pre-calculated
  from the words; the model asks the engine with the details it understood.
* **Honesty checks:** a reply about a callback / visit / cancellation must match what the tools actually did.

## When the model is unavailable (rate limit)

1. The key pool rotates to the next healthy key and retries (unchanged).
2. If every key is resting, or the model cannot be reached, the student gets an honest message. For example:
   *"I'm getting a lot of questions right now, so I couldn't read yours properly. Please send it again in a
   minute…"* It comes with buttons that work without the model:
   * **Open fee calculator** opens in the browser;
   * **Calculate my scholarship**, **Talk to a counsellor** and **Plan a campus visit** run fixed flows.

   The Admissions Office number is included.
3. No answer is guessed from the words of the question. These were removed:
   * the keyword-intent canned fallbacks (placements, hostel, programme overviews, eligibility…);
   * `_offline_fee_reply` (fee parsed from the words);
   * `_offline_knowledge_reply` (keyword handbook passage).
4. The one remaining fallback is a button or step whose fee the engine already calculated for that turn. It shows
   that calculation as it is: engine figures, nothing inferred from typed words.

## API

`POST /api/v1/agent/stream` accepts `source: "typed" | "button"` (default `typed`). The widget sends `button` for
suggestion chips, card selections, the welcome tiles and the calculator's "Ask SRU Buddy". It sends `typed` for
the text box. Internal callers of `run_agent` (tests, replays) that pass no `source` are treated as buttons, so the
fixed flows keep their own tests.

## Admin setting note

The admin "fee questions" setting (`evaluate_first` / `fee_card`) applies to the fee buttons and steps. A typed
fee question is understood by the model, which gives the engine's fee and offers the scholarship steps.

## Tests

* `backend/tests/test_v417_model_first.py` covers:
  * the routing rule;
  * the request schema;
  * ten typed questions from the student chat reaching the model with their own words;
  * history and verified facts in the prompt;
  * no keyword fee prefetch;
  * a button keeping its flow without a model call;
  * rate limit → honest reply, busy buttons, no ₹ amount, no cards.
* Tests that asserted the removed keyword fallbacks now assert the honest behaviour.

## Informational questions during a workflow (30 November)

A typed message can give a form answer, ask for information, or do both.
A pending academic form accepts parsed academic data. An explicit new information
request can interrupt it and leaves the form available to resume. The contact
gate still runs before answering.

Whole-subject overviews use current, reviewed records from the fact registry.
Each subject contributes its own text, university URL and relevant follow-up.
A specific or unfamiliar question goes to the model with the original wording,
conversation, handbook and verified evidence. Retrieval also searches distinct
subquestions, reserving space for each. A fee or faculty lookup cannot replace
the other subjects in a compound question.

Information requests expose factual tools. The executor independently rejects
attempts to start a guided check or submit contact requests on those turns. A
mixed overview and action returns the information first with the requested next
step as a chip. Explicit action buttons continue down their existing paths.

The HTTP regressions in `backend/tests/test_information_first_stream.py` use the
widget's `POST /api/v1/agent/stream` endpoint, in-memory sessions and the real
knowledge files. Model-dependent tests script the provider response. The callback
test substitutes a lead saver so it can check exactly when a request is submitted.

### Audit results

Tested against upstream `ab168101` on 30 November 2026. With an academic form
waiting, the typed campus question produced the exact two-option tour response.
The form accepted arbitrary text, the tour classifier matched “explore the campus”
inside a longer message, and the question splitter treated a comma-separated list
of subjects as one query. The campus follow-ups reinforced the tour interpretation.
A fresh typed session normally goes to the model. Without production telemetry,
the student's original session state is unknown.

| Streaming API input | Original revision | Revised response |
| --- | --- | --- |
| Campus facilities and student life, ending in “, c”, while the scholarship form waits | “We offer two ways to explore our 170-acre campus” followed by virtual and in-person choices | “You can study in the central library, work on projects in the teaching labs, or use the indoor and outdoor sports facilities between classes.” The next paragraph covers student clubs. The answer asks what was cut off, gives both source URLs and offers to resume the estimate. |
| “Tell me about admissions, fees and scholarships.” | Service-unavailable response with the model offline | Three sourced sections covering the admissions portal, programme-specific tuition and the scholarship calculator |
| “Could you describe hostels and placements?” | Service-unavailable response with the model offline | Housing and dining information followed by career guidance and internships, with a separate source and follow-up for each |
| “Can you explain” | Service-unavailable response with the model offline | One clarification with admissions, fees, scholarships and hostel choices |
| Campus tour button and standard B.Tech CSE fee button | Tour choices and the fee-engine breakdown respectively | Each button returned the same answer text and suggestions as the original revision |

The matched-environment backend suite ran in two batches on both revisions.
The API security tests ran separately. Test identities were compared as well as totals.

| Run | Passed | Failed | Errors | Skipped |
| --- | ---: | ---: | ---: | ---: |
| Original revision | 1,730 | 46 | 35 | 14 |
| With the routing changes | 1,749 | 46 | 35 | 14 |

All **19 new regressions** passed, including **17 HTTP/SSE cases** and two lower-level checks.
All **582 tests** in the focused conversation and workflow run passed. Both broader
runs had the same 81 failing or erroring test IDs. Missing local PostgreSQL/asyncpg,
ChromaDB, the binary FAQ document, and unavailable provider configuration limited
the full-suite check. The numbers describe this environment, not production traffic
or live Gemini response quality. The overview examples exercised the actual response
generator without a model. Tests of model calls used a scripted client. No real leads
were submitted.

Official pages checked for the overview records include the
[university self-study report](https://sru.edu.in/IQAC/assets/pdf/SRU_SSR_2024.pdf),
[student clubs](https://sru.edu.in/blogs/student-clubs-at-sr-university-explore-your-interests-build-your-skills),
[campus life](https://sru.edu.in/campus-life/), [placements](https://sru.edu.in/placements/),
[admissions](https://admission.sru.edu.in/), [fees and scholarships](https://sru.edu.in/fee-scholarship/)
and the [faculty directory](https://sru.edu.in/faculty/). The overview records omit
changing numerical claims such as placement rates, scholarship slabs or current vacancies.
