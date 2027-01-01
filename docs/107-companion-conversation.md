# Conversational guidance in SRU Buddy

## What changed

The starting point for this comparison was commit `11abfbc`, which includes the brochure work and the public browsing, placement and hostel changes described in both documents numbered 106. Production was on the previous release when work began. GitHub checks, a merge and deployment are separate events.

- The long and short model routes now get the same applicant and level filters. Answer layout v5 prioritises the student's question and the consequences of their own details. Short factual answers can stop there. A decision can end with one specific invitation.
- `companion.py` uses the name validator and the previous two assistant turns. An opted-out name stays out of greetings. Repeated praise, generic questions and redundant requests for known details are trimmed before delivery where safe. Already-streamed words, consent, action receipts and exact form options retain their meaning. Other languages keep the existing language and script selection, translation and numerical checks.
- The scholarship path used to repeat a percentage even after a request for the amount due. An eligible completed school result can now lead to an optional first-year schedule. Only a matching invitation, course and applicant can treat a short yes as acceptance. Both the rate and the schedule come from the existing calculator. The result remains an estimate subject to academic and document checks. No payment or registration is initiated.
- Course, bus, accommodation and financing questions use existing verified evidence when the model cannot help. A programme-menu placement button uses the chosen course. Restoring the default handbook after testing a temporary corpus also restores the supplemental evidence.
- When a visitor skips the fee phone request the chat says “No problem.” and keeps the held question without mentioning it (since 23 December 2026). “Back to my estimate” opens it again. The widget and full chat share the control. Small screens get larger touch targets. Follow-up paragraphs also recognise Arabic and full-width question marks.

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

## Public chat follow-ups, 19 December

Answer layout v6 keeps ranks, years, prices and requirements on separate lines. A student can type a new question at any point. A short club question refers to the latest answer only when the club is identifiable. Unlisted groups and unverified registration dates remain unconfirmed. The directory and the handbook supply the answers.

The public chat uses the same verified placement guide for a typed overview and its quick action. The poster is visible immediately and opens in the existing zoom viewer. Recruiter controls stay collapsed on the overview. An individual statistic stays in text. A student can select a branch, change it or leave the topic.

For a volunteered school result, ask for one missing detail at a time. A score alone cannot establish admission, a scholarship or an amount payable. Use the existing board, marks, programme and subject checks. A separate fee request still goes through the contact policy and calculator.

The default origin pattern covers the exact HTTPS hosts srubuddy.in, www.srubuddy.in and crm.srubuddy.in (the staff console, docs/118). Explicit deployment overrides still apply.

### Reproduction

Run these from the backend directory. The pair uses two processes and different synthetic sessions. The two shards together cover 2,000 paths, including branch changes, marks, club questions, selected suggestions and topic switches. A miss records an expected text fragment or missing poster for review. A matching fragment alone cannot establish that a reply is natural or wholly correct.

```sh
PYTHONPATH=. python scripts/eval_student_followups.py 0 2 &
PYTHONPATH=. python scripts/eval_student_followups.py 1 2 &
wait
```

The live model gate runs separately. The runner can wait 10 seconds and then 20 seconds for an unanswered single-turn question with explicit temporary outage telemetry, no tool calls and no cards. The busy notice is marked before translation so that temporary outages are handled consistently across languages. Partial replies and successful fallback answers remain scored. A retry uses a fresh session and retains attempt telemetry. The overall deadline, scored answers, daily quota stops, fee and consent checks and pass threshold stay unchanged.

## Engineering average and post-merge audit, 19 December 2026

The SRU Buddy owner supplied a corrected **₹8–8.5 LPA** range for graduating engineering students (**₹8–10 LPA** since 1 January 2027, docs/135). The approved supplement `23_engineering_average_dec2026.md` records the correction. Keyword search includes the supplement. Keyword and vector retrieval omit the superseded aggregate claims while preserving the original handbook and matching vector index. The November website snapshot and October admissions slides predate it. No new independent audit or branch breakdown was supplied.

The overview and direct answer read the active placement fact's lower and upper bounds. An overall question can be answered without generation. If a student has just selected a branch, a short average question stays with that branch. A missing branch figure cannot be inferred from the overall range. The golden checks require both bounds for direct and follow-up questions. The first Escape in the embedded poster viewer dismisses the image and the second can close the chat.

### What was measured on merged commit 6ef945d before the correction

| Replay | Conversations | Turns | Button selections | Observed result |
| --- | ---: | ---: | ---: | --- |
| Student follow-ups | 2,000 | 8,000 | 650 | All expected fragments and poster checks matched |
| Widget journeys | 2,560 | 8,000 | 1,224 | Every stream matched its final answer and no raw provider referral appeared |

Both replays used a scripted provider in isolated sessions. They measure routing, fallback behaviour and consistency. The [live model run for PR 179](https://github.com/Mahesh-ch06/University-AI/actions/runs/50461479482/job/155701962778) separately passed 50 of 50 checks, including the scholarship prompt.

In a browser sample, the university widget at 390 px and srubuddy.in at 1280 px both displayed the inline poster without horizontal overflow. The placement tile took 7.4 seconds to show text and a typed overview took 9.6 seconds. In both cases the browser first observed reply text around stream completion. These individual samples cannot establish a percentile or identify a bottleneck. Compare server timings for session loading, preparation, first event and completion with browser event arrival and first text before changing caching or stream delivery.

## Placement replies and suggested directions

An overview opens the existing highlights and names campus recruiters. A student can accept the interview preparation invitation, pick a branch voluntarily or ask a specific question. A repeated overview offers another aspect of campus recruitment. The last assistant answer carries a student-count question across a short branch change. A fresh topic takes precedence.

The 2026–27 placement brochure's academic profile on page 5 lists 914 core CSE students and 1,456 including specialisations. Neither figure is a count of students hired. The assistant reads the class sizes and recruiter examples from the brochure tables, states when the hiring count is unavailable and keeps the optional counsellor route.

For normal public browsing, the default next steps remember up to four recent sets of suggested replies within a conversation. By the third related answer, or sooner if all the choices repeat, the student can switch to another university topic. Branch-specific controls keep their programme scope. Exact menus, yes/no decisions, pending admission steps, callback consent, the calculator and the questions-only setting retain their existing controls. The rotation runs before localization and makes no additional model call.

Regression coverage is in `test_suggestion_rotation.py`, `test_placement_answers.py` and the narrow widget journeys in `frontend/e2e/release/journey.spec.ts`.

The stream menu counts as a visit without losing any programme choices. Selecting a different stream unlocks its own recruiter list and academic profile, while the already used “All placement streams” button rests. The library resources button uses the library profile, and lab picker choices use the corresponding handbook entries. The local release server gives its shared loopback address a separate test budget for the ten journeys. Per-student limits and production settings stay unchanged.
