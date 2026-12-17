# SRU Buddy · Placement, hostel and course follow-ups

18 December 2026

## Conversation and evidence

The agent sends the student's wording, the applicable applicant state and the source for the current question to the configured model. The UI gets the same underlying facts. A short directory or facilities question skips the unrelated exemplar and vector lookups. A question about multiple subjects can still retrieve more sources. Price requests continue through the fee engine and contact checks.

- The two ordered lists in `backend/app/data/recruiters.json` were supplied for Buddy on 18 December. They describe university-wide recruiter categories. They cannot establish a salary, year, hiring volume or a branch outcome. Historical job offers, unique selections, academic partnerships and placement eligibility are separate subjects.
- The accommodation guide reads furniture, Wi-Fi, study rooms, utilities, dining, security and medical support from the hostel handbook. The price of a room comes exclusively from the current fee policy. Precise questions such as the location of a gym or the visiting hours still need their own evidence.
- The approved rankings supplement lives next to the verified facts. Local handbook search indexes it on load. The shipped vector database and its version marker remain a matched pair. The SQL file is a reference for the existing schema. This release requires no SQL execution, migration or new environment variable.

## Optional chat card

The stream and final response can include a `campus_guide` card. It has a `topic` of `placements` or `hostel`, a `title`, an `initial` zero-based group index and `groups`. Each group has a `label` and an ordered list of `items`. Recruiter items are names. Hostel items contain a `title` and `detail`. An optional `poster` carries the existing image and headline statistics. Changing a group, expanding a list or reading a detail sends no chat message. On a mixed request, a public guide and the fee contact form can appear together.

## Fee and applicant checks

AIML can describe CSE or ECE. An unqualified choice uses the current applicant's compatible programme or asks for a branch. AML is accepted as a spelling of AIML. Confirm the fee card, later messages and calculator agree on the parent programme. A programme change resets the calculator specialisation. Only programme keys in the current policy can incur a specialisation charge from year two. First-year tuition stays independent of this charge. The calculator waits for the matching engine response before showing a quote that requires server calculation.

## Release checks

Run the backend suite, frontend unit checks, production build and browser tests. In particular, check the ordered lists, telephone-free hostel exploration, changing applicants, the multi-year fee schedule, and replies in English, Telugu and Hindi. Check both Render services against the merged SHA. Verify the effective runtime values for tiering, both model IDs and strict contact access. Roll back to the previous matching release of both services if a price is exposed or an applicant's details cross over.
