# Conversation follow-up fixes · 16 December 2026

This change follows the conversation update in document 100. It changes backend routing and fee intake. It adds no schema, package, provider, prompt, policy, public endpoint or production configuration.

## What changed

- A concession label can contain another complete label. The fee planner consumes non-overlapping selections in order, then deduplicates their keys. Two separately selected labels still go to the existing eligibility and proof checks.
- A raw score may arrive before the board is known. Once the guided flow knows the denominator and stage, it saves the derived percentage before checking eligibility and calling the fee calculator. Previously the assessment could print a percentage that the calculator rejected as unconfirmed. The student-score validation in the tool is unchanged.
- An entrance exam percentage alone cannot establish an Intermediate result or an EAPCET rank. Ask the student to clarify and preserve existing marks. A separate board percentage and a named rank are still usable together.
- Narrow questions about bus routes, teaching language, payment currency, lateral-entry duration, degree awards, study abroad disruption and loan eligibility are resolved before changes to an applicant. The normal contact gate still runs. Answers use the handbook or verified facts and attach source references when evidence exists. A currency printed on a fee card does not establish which methods the accounts office accepts.
- Programme availability checks handle a list of recognised items together. A missing fee-card entry is reported as a limit of that source. A short branch follow-up after M.Tech can require degree clarification. An immediate Ph.D. price follow-up avoids an undergraduate quote.
- A passive acknowledgement after a completed answer can end the exchange. An isolated letter can be clarified. Active steps, action confirmations and replies to cards retain their usual handling.

## Verification

Run the synthetic checks from the backend with the test database and cache configured.

```sh
python -m pytest -q tests/test_chat_audit.py tests/test_applicant_context.py tests/test_conversation_quality.py
PYTHONPATH=. python scripts/eval_conversation_quality.py --repeat 5
```

The broad isolated backend run passed 3,424 tests, with three skips and 49 warnings. It excluded the production health script. An independent fresh-database run of the 29 new scenarios and three database-module tests passed all 32. The broader run had skipped its database-backed case. The other skips concern unavailable history and an alternative handbook layout. The scripted 24-turn check, repeated five times, matched all expected terms with 55 scripted provider calls and no external actions. Repeated scripted checks cannot measure general model accuracy, translation quality, time to first token or production cost.

## Before release

Use synthetic families on a staging build identified by commit. Exercise the chat interface with typed messages, keyboard variants, real buttons, a contact-form interruption and a resumed chat. Check the applicant, programme, degree level, actual and hypothetical scores, conditional concessions and card totals after each step. Check wording with fluent speakers in English, Roman Telugu, Hindi and Marathi. Verify transfer and degree claims against current signed pathway terms, and payment methods against current accounts guidance. Confirm a narrow question does not erase the other half of a compound request.

Keep private transcripts, names, contact details, IDs, personal test data and unredacted logs out of version control. For troubleshooting use build IDs, turn origin, selected route, source references, counts and timings. Roll back by reverting this commit to the previous conversation update if necessary.
