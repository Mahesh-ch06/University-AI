# Answers that arrive whole, and a chat that stays available

Date: 1 Jan 2027. Stage 4 of the audit of 1 Jan 2027 (findings SB-05, SB-07, SB-09 and SB-10; checks T11, T12, T16, T17,
T20, T21 and T34).

## What changed

| Finding | Before | Now |
|---|---|---|
| SB-05 cut answers | When Gemini reached its length limit, the cut text counted as the final answer. A first question could store it for the next students. | What is whole stays, and one more call writes the rest. If that fails, the answer ends with a whole sentence and a line that there is more. Such an answer is never stored. |
| SB-07 figures that change | A figure could be visible while the answer was written and be taken out at the end, because its own source says something else. | A sentence with a figure waits for the id of its source and is compared with that source before it is shown. |
| SB-09 slow search | The search by meaning could keep a student waiting for up to three tries of 30 seconds. | After 4 seconds the keyword results answer the question. |
| SB-10 busy for everybody | One rate limit rested Gemini for 45 seconds for every student. | Only the model that met its limit rests. The next model answers at once. |

Not changed: the page, the message format, the forms, the name and number rules, the fee calculator, the approved "Why
choose SRU" answers.

## A cut answer

1. `llm_loop.reached_limit()` reads why Gemini stopped, from every piece of the stream.
2. `unfinished.whole()` keeps the text up to the last finished sentence, list item or table row, with its source id.
3. One more call without tools (`prompts/answer_rest.md`) writes only what is missing. `unfinished.joined()` leaves out a
   sentence that was written a second time. The result goes through the same checks of figures and sources as any answer.
4. No rest, or a rest that is cut again: the line `more_to_say` in `interaction_phrases.json` is added (English, Telugu and
   Hindi, both scripts).

The limit itself is now 1,600 tokens (900 before). Reasoning counts as well, and Telugu or Hindi letters need more tokens
than English. The prompt still asks for the same length, so normal answers stay as short as they were.

`turn_telemetry.understanding.length_limit` shows `finished` or `unfinished` for such a turn.

## Rate limits

* Gemini counts its limits for each model, so `_GeminiRuntime` keeps a rest for each model. A waiting time that Gemini gives
  is used as it is. Without one the rest is 45 seconds, as before. A daily limit rests that model for an hour.
* When every model rests, a question waits if the first one is free within 6 seconds. Otherwise the student gets the honest
  "I'm busy" reply at once (T34).
* While a model rests, calls that are not the answer itself (reading the question, rewriting a draft) are left out, so that
  the change doesn't cause more rate limits.

## Settings

| Setting | Default | Undo |
|---|---|---|
| `AGENT_MAX_OUTPUT_TOKENS` | 1600 | 900 |
| `AGENT_SEARCH_TIMEOUT` (seconds) | 4 | 90 |
| `AGENT_PAUSE_PER_MODEL` | true | false: one limit rests every model, as before |
| `AGENT_RATE_WAIT_SECONDS` | 6 | 0 |

Finishing a cut answer and the wait for the source id are undone by reverting the commit of this page. There is no change to
the database, the API or the stored index.

## Measured

With a stand-in for Gemini that writes real handbook passages in small pieces, as a typed message (14 streamed answers for
each case):

| Case | Before | Now |
|---|---|---|
| A figure is visible and then gone (the named source says something else) | 9 of 14 | 0 |
| A piece of a source id is visible, id behind the full stop | 13 of 14 | 0 (fixed with Stage 2) |
| Right answers that lost a figure | 0 | 0 |

These numbers are about the code. They don't say how often Gemini itself writes a wrong figure or reaches the limit.

## Tests

`tests/test_reliability_stage4.py` (new, 15 tests). `tests/test_agent_provider_deadlines.py` now names the model that met
the limit: with two models a rate limit asks the second one before anybody waits.
`evals/extended_chat.py` waits until every model is free, because an answer by the second choice would not measure the chat.
