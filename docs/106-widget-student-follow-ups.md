# SRU Buddy widget follow-ups

18 December 2026 · [Official embedded widget](https://sru.edu.in/sru-buddy-widget/)

## What a student should see

| Situation | Cause found | Change |
| --- | --- | --- |
| A student explores a course before sharing a number | Adding an unsolicited tuition figure caused the fee check to replace a public reply with a form. Food Technology also matched dining, and Hospitality matched a different quick answer. | Resolve the exact catalogue label in the open menu. Build an overview using the programme’s available public fields. Leave pricing to the existing contact policy. |
| A student accepts a placement follow-up | The closing question and the next turn were handled independently. A short branch name could restart course selection. | Ask for the branch directly. Support the earlier yes/no prompt, typed names, branch buttons and the next internship or training question. |
| A family asks how many students got jobs | An enrolment fallback matched the words “how many students”. Offer totals, individual offers and branch averages describe different populations. | Use the October 2026 presentation for supported school figures. Identify the scope. Check the active placement record before saying a median or a unique-hire count cannot be verified. |
| A student asks about hostel utilities or meals | The first item in a broad tab was expanded regardless of the question. A declined answer could discard the matching evidence. | Put the requested item first on a request-local copy and read the requested timings from the hostel handbook. Leave unpublished laundry terms open. |
| A reply exposed an internal source header | The prompt uses descriptive labels but the parser expected a short status. | Keep references for claim checks and remove internal headers from streamed, final, saved and copied assistant text. Preserve Markdown links. |
| A student skips phone entry | A short concession button could look like a name. | Preserve the button request until the student answers, declines or moves on. A refusal leaves public questions available. |

The fallback for a declined model answer uses the active programme, published eligibility rules, the current course list and campus records. Ambiguous questions get a clarification. An interrupted model connection keeps the existing retry flow. No schema, API, fee schedule or contact policy changes.

## Reproduce

Run from the backend directory with the project dependencies installed.

```sh
PYTHONPATH=. python scripts/eval_widget_journeys.py > /tmp/sru-widget.jsonl
python -m pytest -q tests/test_widget_followups.py tests/test_citations.py
```

Run the same script with the baseline backend on the import path to compare revisions. Match rows by case and step. Shards are optional. For example, append `0 4` to run the first quarter. Keep transcripts out of version control. Run the frontend browser suite and release journey with throwaway PostgreSQL and Redis before publishing.

The replay combines 120 distinct messages into 2,560 synthetic conversations, 8,000 turns per revision. The provider always returns a referral. This exercises recovery when generation gives no useful answer. It cannot measure live model accuracy, language fluency, real users or concurrent capacity.

| Check | Baseline dedfcad | Updated |
| --- | ---: | ---: |
| Raw provider refusal shown | 464 / 8,000 | 0 / 8,000 |
| Yes leads to branch options | 0 / 320 | 320 / 320 |
| Expected branch figure or explicit evidence gap | 0 / 640 | 640 / 640 |
| Correct hostel item expanded first | 80 / 320 | 320 / 320 |
| Hot water reply includes both periods | 0 / 80 | 80 / 80 |
| Breakfast and lunch answered without dinner | 0 / 40 | 40 / 40 |
| Phone refusal acknowledged after a fee prompt | 0 / 120 | 120 / 120 |

These are checks on repeated scenarios and specific output fields. A separate integration test exercises every current catalogue entry both typed and tapped, followed by the fee button. The release browser test uses the real backend with a scripted provider and disposable data.
