# University choice and campus life

SRU Buddy uses the six admissions drafts in *Why choose (1).docx* to decide which examples to show. The agent selects current records for each answer. The document itself is private and is not served to students.

## Why choose SRU: the owner's six drafts (22 Dec 2026)

On 22 December 2026 SRU sent a second Word file, *Why choose 1.docx*, with six finished answers to "Why should I choose SR University?". They are stored word for word in `backend/app/sru_agent/knowledge_base/why_sru_drafts.json` and served by `backend/app/sru_agent/why_sru.py`. This is the only fixed conversational answer SRU asked for; every other question keeps the routes below.

- **Which questions:** the Quick Start tile ("Why should I choose SR University?") and typed questions that ask why to choose, pick, join, prefer or study at SRU, such as "why SRU", "why only SRU", "why to choose SR University", "why should I join SRU" and "why should I choose SRU over other colleges" (also Roman Telugu and Hindi forms). "Is SRU good?", "What makes SRU different?", "Should I choose SRU?", "Tell me about SRU", "Why SRU for MBA?" and other scoped questions keep the evidence-based overview.
- **Rotation:** one draft per answer, never all six. The order is a shuffled bag kept for the student: all six appear before any repeats, and a new round never starts with the answer shown last. A retry, a reload or a reopened chat shows the same answer again.
- **Shown as written (23 Dec 2026), with one video under it (25 Dec 2026):** the reply is the draft's title, introduction and ten points. SRU's campus tour video, [SRU Campus Life | 1st Year Student Experience](https://www.youtube.com/watch?v=tEeZIPsLp4E), follows every one of the six; if staff hide it in Admin → Campus media, the answer is shown without it. No greeting, other card, button, name question, call offer or follow-up question is added on any route. `why_sru_approved.json` holds a checksum for each draft, and a draft that does not match is never shown. If one does not match, the reply says that the answer is not available. A question with a second part (“Why choose SRU and what is the CSE fee?”) is not this case: its public half gets a normal answer and only the fee waits for the number.
- **Known differences from the handbook,** listed for SRU in the audit doc: the drafts say 8,900+ publications (handbook 9,300+), a 95% placement rate without the batch caveat, "ahead of nearly 60% of ranked Asian institutions" (not used elsewhere) and, in draft 1, "All B.Tech programmes NBA Tier-I accredited" (handbook: CSE, ECE, EEE, ME and CE). Change a draft only in the JSON file, with SRU's corrected text. SRU sent the same file again on 24 December 2026 (*Why choose 2.docx*, identical to the first) and asked for this text only, so the drafts are its exact wording (docs/121).

## Sports, canteen and late-night food (SRU update, 22 Dec 2026)

`fact.campus.sports` and `fact.campus.food` in `verified_facts.json` hold SRU's update; `backend/app/sru_agent/campus_facts.py` reads them for the fixed replies in `campus_life.py`, `study_guidance.py`, `focused_answers.py` and `responses.py`, so a correction is made once, in the data. Handbooks 01 and 15 carry the same text for retrieval.

- Sports: "The facilities include a wide range of indoor and outdoor sports such as Cricket, Football, Basketball, Volleyball, Tennis, Badminton, Kho-Kho, Kabaddi, Throwball, Table Tennis, Chess and Carrom." The gym is beside Block 1. All other sports, including running, kho-kho and badminton, are beside Block 3 (SRU, 23 Dec 2026). This replaces the earlier badminton court beside the SRiX Block and the assumed gym beside Block 3.
- Canteen: veg and non-veg food, with many items including Hyderabadi chicken dum biryani. A question about its quality is answered plainly and brings no call offer. A fuller canteen draft from SRU will follow.
- Hostel students can order from the SRU canteen until midnight, delivered to their doorstep. Only a question about night food or delivery mentions it. A day scholar is told that it is for hostel students.
- Since 23 December 2026 `places.py` finds the place first and then what is asked about it, so a canteen question never gets the hostel menu or the cafeteria hours. A dish on the list is not a promise for every day. Canteen hours, prices, open days and the full menu are not confirmed, and the reply says so. The wording is in `knowledge_base/place_phrases.json` in five languages.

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

The English overview checks preserve the exact club count even if a draft adds “over” or a plus sign. They also reject any reply that puts the gym at Block 3, or the sports area or the badminton court at Block 1 or the SRiX Block. If a draft mixes them up, the chat sends the sourced answer before displaying any text.

In the application log, `reason=overview_evidence` and `reason=overview_verification` mean a draft was replaced with a sourced answer. The completed generation still contributes its rounds and token counts. `reason=local_overview` identifies local operation. `reason=model_unavailable` identifies provider recovery, while `reason=busy_reply` identifies an actual busy notice. A plain form or price can have zero model rounds without a failure. Check the HTTP status on the provider warning to distinguish 429 from 503. These counts describe generation. The separate turn usage log includes planning and translation calls.

From `backend`, run the following with the project test dependencies installed.

```sh
python -m pytest -q tests/test_why_sru_drafts.py tests/test_university_choice_and_campus.py tests/test_university_overview.py tests/test_student_campus_questions.py tests/test_curious_campus_dec2026.py tests/test_placement_answers.py tests/test_contact_timing_dec2026.py
```

The chat tests use scripted provider responses and a disabled-model path. They check answer text, sources, follow-up buttons, conversation state and unwanted contact prompts. A live provider evaluation remains separate.

### Student examples and follow-ups

The welcome tile and the title of the first draft now get one of SRU's six drafts (above); other broad questions about SRU use the Gemini overview route. A broad question about campus life starts with clubs and events. An after-class question can lead with the AI & ML Club and the [PRAGATHI project expo](https://blog.sru.edu.in/pragathi-project-expo-at-sr-university-turning-student-ideas-into-innovation). Handbook 19 describes the club activities. Keep these examples optional. Never suggest that membership guarantees an exhibition place. A repeated campus question prioritises records that the student has yet to see.

The [QS Asia announcement](https://sru.edu.in/news/sr-university-debuts-in-qs-asia-university-rankings-2027-secures-701-710-rank-band/) scopes 19th place to State Private Universities in India. The [THE profile](https://www.timeshighereducation.com/world-university-rankings/sr-university) gives the 2027 world band. Keep the [NIRF Engineering result](https://www.nirfindia.org/Rankings/2025/EngineeringRanking.html) tied to 2025. Rankings and accreditations do not establish a separate award.
