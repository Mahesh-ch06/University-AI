# Conversation and mobile fee flow audit (20 Dec 2026)

## Reproduced defects

- The multi-selection message for the International-level sports achievers and SR University employee-child concessions contained a campus keyword ("sports"). Applicant routing classified it as a read-only side question, and discarded the state update even though the displayed response asked for proof. The next answer therefore returned to concession selection. Treat an explicit concession selection as a decision on the current applicant.
- A public browsing trail previously reset when leaving a topic; users could be offered the same destinations on returning. Keep a bounded list of followed public suggestions across topics, including branch scope when the same destination has different content. A required decision, programme selection or confirmation is not public navigation and must remain available. Typed requests can deliberately revisit any topic.
- A typed explicit request "Calculate my scholarship for B.Tech CSE" could fall through to the model instead of starting the existing calculator; after the mobile contact form the replay did not start the board step. Route this explicit calculation command into the existing structured flow.
- The first fee stage no longer matched the previous short mobile design: remove the extra annual savings/percentage text from the tuition card. Keep those details in the scholarship details and full breakdown.
- The previous bus amount was included by the fee engine and exposed by several fee paths. Replace it in policy, generated data and direct transport answers. It is an optional preference, not a payable charge until confirmed at admission.

## Agreed flow

1. Programme, board, study status, marks and stream (and entrance result where applicable).
2. Existing eligibility and merit scholarship.
3. Select any applicable concessions or skip. Ask for proof readiness once for the selected set; no claim is approved merely because proof is ready.
4. Ask about the hostel, with selectable room fees or the day scholar option.
5. For the day scholar only: ask about university bus preference. “The university bus fee will be confirmed at the time of admission based on your route.” Do not put a bus amount or row in any new fee card or share total.
6. Stage 1: confirmed tuition per semester only (with standard tuition struck through if applicable). Stage 2: Semester 1 and Semester 2 payable totals and first-year total. Stage 3: complete detail and sharing; keep examination fees for both semesters, enrolment and other mandatory charges, and selected hostel charges. Pending concessions are separately identified and never deducted from the confirmed estimate.
7. Resume returns to the next unanswered step. A changed selection intentionally reopens its step. Public placement answers retain their existing content.

## Regression checks

- Replay the reported two-concession journey with button and typed proof responses, day scholar / bus yes and no, and resident hostel; ensure the fee snapshot is consistent across the three stages.
- Verify that CSSP and the common CSPP typo lead to the same training menu. Check that public browsing allows leaving placement training and doesn't repeatedly offer previously followed navigation after returning to a topic. Preserve the ability to intentionally ask again.
- Real local backend + browser, simulated model: follow the mobile workflow at 320 and 390 CSS pixels, check the fee card contents, no horizontal overflow, exam items and no bus charges. On the 390px touchscreen, interrupt after proof with a curfew question, tap Continue my fee estimate, and verify that only the hostel step resumes. The original end-to-end journey also covers hostel changes, card sharing and reopening chat.
- Use screenshot-based fee card tests in light/dark mode and desktop as a regression guard; mobile is the primary design. No production CRM, payment, contact requests, model calls or deployment settings are changed by these tests.

## Release notes

Existing saved historical fee cards are snapshots, not rewritten accounting records. A newly generated estimate uses the new rules; the old bus charge must not be included in new calculations. Only the chat collects the transport preference. There is no transport option in the separate fee calculator. Keep the strict mobile-number fee gate and existing data source for other fee amounts.

The bundled search index was refreshed offline. The startup fee cleanup retired the one passage that quoted the old bus price. All 28 remaining passages from the two edited handbook pages were matched against their current source text before reusing their vectors. The revised charge table is available through the fee policy, direct transport answers and handbook text search. It does not have a new semantic vector. The unrelated Year 2 specialisation fee remains unchanged.
