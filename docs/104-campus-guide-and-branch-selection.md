# SRU Buddy · Placement, hostel and course follow-ups

18 December 2026

## Conversation and evidence

The agent sends the student's wording, the applicable applicant state and the source for the current question to the configured model. The UI gets the same underlying facts. A short directory or facilities question skips the unrelated exemplar and vector lookups. A question about multiple subjects can still retrieve more sources. Price requests continue through the fee engine and contact checks.

- The two ordered lists in `backend/app/data/recruiters.json` were supplied for Buddy on 18 December. They describe university-wide recruiter categories. They cannot establish a salary, year, hiring volume or a branch outcome. Historical job offers, unique selections, academic partnerships and placement eligibility are separate subjects.
- The accommodation guide reads furniture, Wi-Fi, study rooms, utilities, dining, security and medical support from the hostel handbook. The price of a room comes exclusively from the current fee policy. Precise questions such as the location of a gym or the visiting hours still need their own evidence.
- The approved rankings supplement lives next to the verified facts. Local handbook search indexes it on load. The shipped vector database and its version marker remain a matched pair. The SQL file is a reference for the existing schema. This release requires no SQL execution, migration or new environment variable.

## Optional chat card

The stream and final response can include a `campus_guide` card. It has a `topic` of `placements` or `hostel`, a `title`, an `initial` zero-based group index and `groups`. Each group has a `label` and an ordered list of `items`. Recruiter items are names. Hostel items contain a `title` and `detail`. An optional `poster` carries the existing image URL, alt text and details for its accessible description. Changing a group, expanding a list or reading a detail sends no chat message. On a mixed request, a public guide and the fee contact form can appear together.

### Placement replies

A general placement question gets one guide with `view: "overview"`. Its `highlights` object contains the formatted strings `highest`, `average`, `offers`, `internships` and `recruiters`, plus `years` and `includes_internships`. Each year has `year`, `company` and `package`. A comparison across years uses `view: "years"` with those rows, the internship flag and an empty `groups` list. The ordering is newest first. An individual statistic gets a focused text response. Placement videos remain available on request.

Package amounts and the internship qualification come from the active `fact.placements.packages_and_averages` record. The counts and original poster come from `PLACEMENT_EXCELLENCE_CARD`. The range summarises the engineering presentation and website figures. Direct questions about the average retain both source descriptions. The university totals do not establish the number of students placed or any one branch’s performance.

The follow-up question appears below the guide in its own paragraph. The current applicant’s programme takes precedence over a saved preference. A selection from a programme menu stays scoped to that programme. The recruiter list starts collapsed in an overview and open for a direct ranking request. The poster starts collapsed in both chat surfaces, including saved replies with the older `placement_highlights` type. Its viewer supports native resolution, Escape and focus return. Company icons are local files under `frontend/public/recruiters`. Unrecognised firms are shown by name.

## Recruiter questions and campus visits

The placement tabs are **Top Packages** and **As per Selections**. Pay questions open the first tab. Hiring volume questions open the second. A question about companies visiting campus stays with recruitment. Requests for a branch, year, guarantee or company count need additional evidence. For general average package questions, the model receives the website figure and the engineering figure from the October admissions presentation separately, with their source and scope.

The hostel room options come from the active fee inventory, including AC two-sharing when listed. Browsing facilities shows room labels only. The handbook supplies the other amenities.

Questions about visiting in person can return a `campus_visit_contact` card. A mixed guide can carry the same fields in `campus_visit` alongside its groups. The admissions contact tool supplies the phone, WhatsApp link, address and visit page. Visitors can open directions or contact admissions to confirm a time. Reading the guide makes no booking and submits no callback. Only an explicit callback request starts the contact flow. Switching from the visit invitation to hostel or recruiter information clears the invitation. Virtual tours and hostel visitor rules remain separate.

## Fee and applicant checks

AIML can describe CSE or ECE. An unqualified choice uses the current applicant's compatible programme or asks for a branch. AML is accepted as a spelling of AIML. Confirm the fee card, later messages and calculator agree on the parent programme. A programme change resets the calculator specialisation. Only programme keys in the current policy can incur a specialisation charge from year two. First-year tuition stays independent of this charge. The calculator waits for the matching engine response before showing a quote that requires server calculation.

## Release checks

Run the backend suite, frontend unit checks, production build and browser tests. In particular, check the ordered lists, telephone-free hostel exploration, changing applicants, the multi-year fee schedule, and replies in English, Telugu and Hindi. Check both Render services against the merged SHA. Verify the effective runtime values for tiering, both model IDs and strict contact access. Roll back to the previous matching release of both services if a price is exposed or an applicant's details cross over.
