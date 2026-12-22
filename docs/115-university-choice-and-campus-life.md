# University choice and campus life

SRU Buddy uses the six admissions drafts in *Why choose (1).docx* to decide which examples to show. The agent selects current records for each answer. The document itself is private and is not served to students.

## How Buddy chooses a reply

For “How do I choose a university?”, Buddy first helps the student compare the same course across universities. It covers the syllabus, projects, total cost after scholarships, outcomes for the branch and daily life. It then gives relevant SRU examples. A specific question about SRU goes straight to the relevant reasons.

| Draft | Example question | Evidence to lead with |
| --- | --- | --- |
| 1 | Why should I choose SR University? | Live projects, rankings, engineering outcomes and SRiX |
| 2 | Is SRU too new to trust? | College history, university status, QS Asia debut and international collaborations |
| 3 | Why SRU for research? | Research papers, patent applications, startup support and hands-on work |
| 4 | What are SRU’s achievements? | Ranking bodies, editions, categories and programme accreditations |
| 5 | Why SRU for placements? | Engineering packages, SRU’s reported campus figure, interview preparation and internships |
| 6 | What is the complete SRU experience? | Clubs, events, project work, international exposure and merit scholarships |

A student who asks only about campus life gets campus information. A facilities question puts labs first. A typical-day question starts with regular class hours. The campus button retains event highlights. Short questions about dining, sports, safety or room facilities use the relevant handbook or directory. A question about mess food gets the meal details without repeating the hostel menu or offering cafeteria hours. A follow-up such as “Where is it?” can use a single facility named in the preceding question. Requests for fees, a visit, an application or multiple subjects keep their dedicated flows.

## Evidence and maintenance

- The versioned prompt in `backend/prompts/university_overview_v2.md` receives a suggested answer and the corresponding evidence. The same selected records provide a cited reply if generation is unavailable or the English answer fails validation. This works with the existing model provider and requires no weight training, migration or new service.
- Maintain each `metadata.overview` alongside its statement and source in `backend/app/sru_agent/knowledge_base/verified_facts.json`. Handbooks 01 and 15 cover campus facilities, dining and student life. The official club total comes from `CLUBS_TOTAL`. The named directory is incomplete. Event examples follow the enabled highlights.
- Use the current research count in the registry and handbook 09. Count patent applications as filings. Keep the QS State Private Universities category, NIRF Engineering category and programme scope of NBA and ICAR accreditation.
- Cite the [official placements page](https://sru.edu.in/placements/) for the 95% campus placement figure, checked on 21 December 2026. Send students who want to apply to the [admission portal](https://admission.sru.edu.in/). Handbook 12 records conflicting earlier figures. Attribute the headline to SRU and keep the limitation about the unspecified batch and students counted. Do not apply it to a branch, graduating year or individual. Keep this record out of general retrieval. Review it by 30 June 2027.
- The engineering average and historical high come from the existing package record. The highest listed offer includes an internship and must keep its year. Never infer placement outcomes from job offers or assistance.

## Verification

The English overview checks preserve the exact club count even if a draft adds “over” or a plus sign. They also reject a shared location for the gym and badminton court. Handbook 01 places the gym behind Block-1 and the badminton court beside the SRiX Block. If a draft mixes them up, the chat sends the sourced answer before displaying any text.

In the application log, `reason=overview_evidence` and `reason=overview_verification` mean a draft was replaced with a sourced answer. The completed generation still contributes its rounds and token counts. `reason=local_overview` identifies local operation. `reason=model_unavailable` identifies provider recovery, while `reason=busy_reply` identifies an actual busy notice. A plain form or price can have zero model rounds without a failure. Check the HTTP status on the provider warning to distinguish 429 from 503. These counts describe generation. The separate turn usage log includes planning and translation calls.

From `backend`, run the following with the project test dependencies installed.

```sh
python -m pytest -q tests/test_university_choice_and_campus.py tests/test_university_overview.py tests/test_student_campus_questions.py tests/test_curious_campus_dec2026.py tests/test_placement_answers.py tests/test_contact_timing_dec2026.py
```

The chat tests use scripted provider responses and a disabled-model path. They check answer text, sources, follow-up buttons, conversation state and unwanted contact prompts. A live provider evaluation remains separate.

### Student examples and follow-ups

The title of the first draft and the welcome tile both use the existing Gemini overview route. A broad question about campus life starts with clubs and events. An after-class question can lead with the AI & ML Club and the [PRAGATHI project expo](https://blog.sru.edu.in/pragathi-project-expo-at-sr-university-turning-student-ideas-into-innovation). Handbook 19 describes the club activities. Keep these examples optional. Never suggest that membership guarantees an exhibition place. A repeated campus question prioritises records that the student has yet to see.

The [QS Asia announcement](https://sru.edu.in/news/sr-university-debuts-in-qs-asia-university-rankings-2027-secures-701-710-rank-band/) scopes 19th place to State Private Universities in India. The [THE profile](https://www.timeshighereducation.com/world-university-rankings/sr-university) gives the 2027 world band. Keep the [NIRF Engineering result](https://www.nirfindia.org/Rankings/2025/EngineeringRanking.html) tied to 2025. Rankings and accreditations do not establish a separate award.
