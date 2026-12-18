# SRU Buddy answer audit

18 December 2026

The review covered 80 questions and their replies. An offline replay used a scripted model to examine routing, selected courses, forms and cards. It could not reproduce Gemini’s wording. Synthetic regression cases cover the decisions below. The transcript and personal details are excluded.

## What changed

| Student request | Problem | Expected behaviour |
| --- | --- | --- |
| Show the standard fee during scholarship intake | A long programme name reopened the same question. | Close the current steps and return the selected programme’s fee card. Keep the mobile check. |
| Check eligibility with low first-year marks | Interim results sounded like a final refusal. | Explain the current threshold and withhold the estimate. Leave the final verdict open until Class 12 results. |
| Change course and ask about eligibility | The previous degree could drive the next answer. | Recognise Design, Fashion Design and Electric Vehicles. Look up a curriculum code without replacing the selected programme. |
| Ask about technical skills or PhD funding | A short follow-up lost its academic context. | Supply the relevant training, curriculum or research passages to Gemini. Distinguish competitive assistantships from named fellowships. |
| Ask about placement batches or a guaranteed job | General recruiter information interrupted a specific question. | Keep the question about grouping in scope. Separate documented drive requirements from unverified training groups and job guarantees. |
| Ask what tuition covers | An answer implied that every item had a separate charge. | Read exam and optional bus charges from the verified policy. State when a separate library fee is absent from the card. |
| Ask for a map, photos, a visit or a PDF | A requested link could be missing or unverifiable. | Link to a Maps search for the configured address. Use the official fee portal for document enquiries. Offer hostel videos and ask students to confirm meal tasting permission beforehand. |

Direct requests about SRiX startup counts use the reported incubation figure. Buddy distinguishes incubation from founding a venture. Romanised Hindi ranking questions use the same NIRF year, Engineering rank and University band as English questions.

The lateral-entry duration and part-time PhD fee safeguards were already present in the reviewed version. The audit retained them.

## Reading and interacting

Gemini receives the updated answer layout. A simple fact stays short. Multi-part answers can use a direct lead, labelled bullets and one useful closing question. The interface also separates long plain paragraphs at sentence boundaries where supported. Steps, comparisons, forms, placement cards and user messages keep their own layouts.

Long lists can expand inside the same message. The button supports keyboard use, sends no additional request and leaves the full text available for copying. Fees, percentages and recognised conditions stay visible. No new API fields, database migrations or environment variables are required.

## How to check

- Run the conversation audit and scholarship tests in the backend test environment. Exercise both the eligibility and scholarship paths with interim marks. Compare with completed marks.
- Run the answer details Playwright tests on the widget and the full chat. Verify the 320-pixel layout, light and dark detail panels, keyboard expansion, long prose, fee visibility and the Maps link.
- Use the separate live-model evaluation for generated language. The offline replay checks conversation behaviour only.
