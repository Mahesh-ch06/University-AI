# SRU Buddy evidence for the 2026–27 placement brochure

Buddy uses the supplied text extract of `SRU_PLACEMENTS 2026-2027.pdf`. Page numbers refer to the extract. The original PDF was unavailable for a visual check. The accompanying conversation identified student questions. The knowledge base excludes private conversations and personal contact information. Named examples come from publicly featured placements.

## How the sources are used

| Source | Evidence available to the assistant | Limits |
| --- | --- | --- |
| Page 1 | SRiX registered startups, facilities, support and reported impact | Keep startup funding raised and disbursed separate. The October 2026 admissions presentation and the brochure describe different funding figures without comparable reporting windows. Never add them or infer growth. |
| Page 2 | Offers, internship stipends and matching package examples | Preserve the verified yearly poster, counts and student records. A monthly stipend already included in a package cannot be added again. |
| Page 3 | Names pictured on the logo panel | A logo alone gives no branch, hiring commitment, selection count or rank. |
| Page 4 | CSSP technical, corporate and soft skills, plus the Microsoft AI and ML collaboration | Keep general preparation separate from a degree curriculum or a guaranteed opportunity. |
| Pages 5–8 | Seven recruiter lists, ten academic tables | Use the shared MBA/BBA list as written. CSE examples cannot establish MCA or M.Tech recruiters. No separate count was given for Agriculture or the combined business list. |

The earlier extract mixed student and company labels. The 21 December update agrees with the Amazon example and clarifies several recruiter names. Where the material differs, the dated package series and career policy remain authoritative. SRU’s [CSE page](https://sru.edu.in/programs/cse-btech-computer-science/) also shows ₹49.3 LPA for Md. Akramuddin. The shared success stories alone cannot establish a branch maximum. Use the [placement office email](https://sru.edu.in/placements/) on request. The personal mobile number stays out of chat.

## Branch replies from 21 December 2026

- A typed question such as “CSE placements”, the branch picker and the Placements action on a programme use the same summary. Repeating it adds another example where available and keeps the package figures visible. Accepting the recruiter invitation shows all employers named for that branch.
- Show the 2026 CSE batch's Amazon example independently from the total job offers, university high and latest annual high. Read the last two from the active placement fact. The December range applies across engineering. The 2026 CS & AI internship count covers the school. Keep internship stipends in monthly units.
- Preserve the scope and date of the October school averages. The ECE example and career policy show a higher Flipkart offer than the October presentation. The MBA and BBA recruiter list and package figures cover the school. A programme without its own list cannot inherit CSE recruiters.
- The updated brochure includes Kencha Bhavana, Suraram Hari Charan and Mandala Harshini. Branch attribution for Hari Charan comes from the career policy. The updated ECE example agrees with the [SRU student highlights](https://sru.edu.in/programs/ece-bachelor-of-artificial-intelligence-and-machine-learning/). Leave conflicting names, offers and batch assignments out of the branch examples.
- Ask for “Full placement” or “Student profile by marks” to see the matching academic profile. A request for the average of CSE alone still needs separate confirmation. The public overview requires no phone number.

Run the placement, companion, widget follow-up, student continuation and suggestion rotation tests from the backend directory.

The score tables retain the printed labels, including the different MBA and BBA sequences. The source gives no key to the stages of the three-part percentages. Groups overlap. They cannot be summed, treated as hires, or used to infer drive eligibility, admission rules or placement rates. The repeated ECE table appears once. CSE and ECE each have their own AI and ML row. Only CSE has a published total row.

## Academic questions

The 17 November 2026 directory supplies Agriculture faculty counts and roles. Handbook chapters 6 and 13 supply curriculum and lab details. The October admissions presentation supplies the international business pathway. The 2027–28 programme list supplies M.Tech specialisations. Chapter 3 covers PhD admission and competitive assistantships. The available rules do not establish conditions for a separate Chancellor Fellowship. An older conversation cannot confirm a current application window, fee, award or policy on placement groups.

## Maintenance and checks

- General topics use the local handbook index via `21_placement_brochure_2026_27.md` and `22_academic_pathways.md` in `backend/app/sru_agent/knowledge_base/`.
- The recruiter lists, logo panel and student counts live in `backend/app/data/placement_brochure_2026_27.json`. `placement_brochure.py` selects page-specific evidence for the existing chat prompt. Keeping the tables outside general search avoids suggesting the wrong branch or turning student counts into offers.
- Restart the backend after deploying updated sources. This uses retrieval at answer time and needs no model fine-tuning, database migration or rebuild of the persisted vector index.
- From `backend/`, run `python -m pytest -q tests/test_placement_brochure.py tests/test_placement_overview.py tests/test_buddy_answer_audit.py tests/test_campus_guide_dec2026.py`. The scripted provider checks the evidence sent to the model. Verify live wording separately after release.
