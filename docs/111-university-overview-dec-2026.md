# SRU Buddy university overviews, 20 December 2026

The welcome tile and the same typed question previously matched a campus shortcut. It returned two general claims and a hostel fee suggestion before the model could use the student's interests. Some paraphrases went to a generic referral, and a question about joining could show an application link.

## How it works

- Typed questions and the welcome tile share a read-only path. Specific policy questions, forms, multi-part requests, explicit applications, phone collection and callback consent stay with their existing handlers.
- The agent selects current verified records for the student's question, programme and prior interests. A follow-up can cover new facts. Only the IDs of the facts shown are added to the existing conversation state.
- The model receives the selected evidence and writing instructions in `university_overview_v1.md`. It can vary the opening, examples and structure and respect requests for a short answer or a list. General overviews bypass the shared FAQ answer cache and exemplar lookup.
- The widget holds the draft until it has been checked. For an empty, repetitive, unsupported or unhelpful response, it can assemble a concise answer from the selected records and preserve the references. Each `metadata.overview` entry belongs to one verified fact. Update it alongside the statement if the source changes.
- The engineering average comes from `fact.placements.packages_and_averages` via `fact_service.engineering_average`. The current value is ₹8–10 LPA (1 January 2027; docs/135). Programme-specific and parent overviews omit that figure. Dedicated placement questions and cards retain their existing scope, years and internship qualifications.
- Related buttons follow the subject. Rankings, accreditation and research buttons use their own evidence when the model declines. The standard controls for suggestions, language and name collection still apply.

## Verification

Run from `backend` in a configured test environment.

```sh
python -m pytest -q tests/test_university_overview.py tests/test_placement_overview.py tests/test_placement_context_december.py tests/test_contact_timing_dec2026.py
PYTHONPATH=. python scripts/eval_companion.py
PYTHONPATH=. python scripts/eval_conversation_quality.py --repeat 2
```

The replay scripts use synthetic conversations and a scripted provider. They exercise recovery, state, suggestions and delivery. They cannot score writing quality from a live model. The existing live evaluation workflow is unchanged. Its pull-request check uses 50 questions and its 150-answer review runs manually.
