# Conversational guidance in SRU Buddy

## What changed

The starting point for this comparison was commit `11abfbc`, which includes the brochure work and the public browsing, placement and hostel changes described in both documents numbered 106. Production was on the previous release when work began. GitHub checks, a merge and deployment are separate events.

- The long and short model routes now get the same applicant and level filters. Answer layout v5 prioritises the student's question and the consequences of their own details. Short factual answers can stop there. A decision can end with one specific invitation.
- `companion.py` uses the name validator and the previous two assistant turns. An opted-out name stays out of greetings. Repeated praise, generic questions and redundant requests for known details are trimmed before delivery where safe. Already-streamed words, consent, action receipts and exact form options retain their meaning. Other languages keep the existing language and script selection, translation and numerical checks.
- The scholarship path used to repeat a percentage even after a request for the amount due. An eligible completed school result can now lead to an optional first-year schedule. Only a matching invitation, course and applicant can treat a short yes as acceptance. Both the rate and the schedule come from the existing calculator. The result remains an estimate subject to academic and document checks. No payment or registration is initiated.
- Course, bus, accommodation and financing questions use existing verified evidence when the model cannot help. A programme-menu placement button uses the chosen course. Restoring the default handbook after testing a temporary corpus also restores the supplemental evidence.
- When a visitor skips the fee phone request the chat drops the held question and offers two public choices. A tap sends just that choice. The widget and full chat share the control. Small screens get larger touch targets. Follow-up paragraphs also recognise Arabic and full-width question marks.

No new service, application dependency, API or database schema was added. The small history marker for the invitation is scoped to this chat. Clearing the history invalidates the short acceptance route.

## How to check

Run from the backend with test dependencies and disposable infrastructure for the test suite.

```sh
PYTHONPATH=. python scripts/eval_companion.py
PYTHONPATH=. python scripts/eval_conversation_quality.py --repeat 2
PYTHONPATH=. python scripts/eval_widget_journeys.py > /tmp/sru-widget.jsonl
python -m pytest -q tests/test_companion_experience.py tests/test_widget_followups.py
```

From the frontend run the unit, Playwright and release suites. The release configuration needs its own migrated database and throwaway Redis. Keep transcripts out of version control.

## Measured examples

The companion script exercises structured buttons and typed messages in 12 synthetic conversations. The scripted provider always responds with the same unhelpful referral, so this measures recovery and routing. The comparison uses identical questions, order and profiles on both revisions.

| Check across 67 turns | Starting point | Updated |
| --- | ---: | ---: |
| Consecutive identical answers in a conversation | 5 | 0 |
| Provider referral shown verbatim | 3 | 0 |
| Generic “I can't confirm that detail” | 14 | 0 |
| Scripted provider calls | 26 | 23 |
| Input text characters sent to that provider | 383,080 | 336,336 |
| Stream matches final text | 67 | 67 |

For example, after a student gave 92% in CBSE for B.Tech CSE, asking how much to pay previously repeated the 30% band. Now the next turn shows the calculator's ₹2,63,000 first-year estimate and its semester split. A bus question after library hours previously returned a library-access caveat. It now gives the published routes and asks where the student travels from.

The separate multilingual and family scenarios in `eval_conversation_quality.py` met 48/48 expected content checks before and after (24 turns repeated twice). Both runs made 20 scripted calls and recorded zero external actions. These checks do not assess every phrasing, native fluency, live latency or billing. Review the live evaluation and the official embedded widget separately.

## When the provider is unavailable

The model can time out even when Buddy has already retrieved the residence handbook. A precise return-time question can use the labelled first-year, senior weekday and senior weekend rows when generation is unavailable or returns only a referral. A short cohort follow-up uses the immediately preceding question. Exceptions, visitors, fines, bundled questions, partial streams and actions are excluded. Missing or ambiguous time records never supply a guessed deadline. Biometric attendance deadlines are distinct from the hostel return times.
