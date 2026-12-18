# SRU Buddy evidence for the 2026–27 placement brochure

Buddy uses the supplied text extract of `SRU_PLACEMENTS 2026-2027.pdf`. Page numbers refer to the extract. The original PDF was unavailable for a visual check. The accompanying conversation identified student questions. The knowledge base excludes the conversation, student details and personal contact information.

## How the sources are used

| Source | Evidence available to the assistant | Limits |
| --- | --- | --- |
| Page 1 | SRiX registered startups, facilities, support and reported impact | Keep startup funding raised and disbursed separate. The October 2026 admissions presentation and the brochure describe different funding figures without comparable reporting windows. Never add them or infer growth. |
| Page 2 | Offers, internship stipends and matching package examples | Preserve the verified yearly poster, counts and student records. A monthly stipend already included in a package cannot be added again. |
| Page 3 | Names pictured on the logo panel | A logo alone gives no branch, hiring commitment, selection count or rank. |
| Page 4 | CSSP technical, corporate and soft skills, plus the Microsoft AI and ML collaboration | Keep general preparation separate from a degree curriculum or a guaranteed opportunity. |
| Pages 5–8 | Seven recruiter lists, ten academic tables | Use the shared MBA/BBA list as written. CSE examples cannot establish MCA or M.Tech recruiters. No separate count was given for Agriculture or the combined business list. |

The page 2 extract reverses the Microsoft and Amazon student associations in the current career policy, differs on the ServiceNow example and contains inconsistent or ambiguous secondary offer entries. The verified placement record and `05_career_and_placement_policy.md` retain precedence. The malformed placement email, personal mobile number and unclear scheme names are excluded. Check the original artwork with CSSP before changing any of those details.

The score tables retain the printed labels, including the different MBA and BBA sequences. The source gives no key to the stages of the three-part percentages. Groups overlap. They cannot be summed, treated as hires, or used to infer drive eligibility, admission rules or placement rates. The repeated ECE table appears once. CSE and ECE each have their own AI and ML row. Only CSE has a published total row.

## Academic questions

The 17 November 2026 directory supplies Agriculture faculty counts and roles. Handbook chapters 6 and 13 supply curriculum and lab details. The October admissions presentation supplies the international business pathway. The 2027–28 programme list supplies M.Tech specialisations. Chapter 3 covers PhD admission and competitive assistantships. The available rules do not establish conditions for a separate Chancellor Fellowship. An older conversation cannot confirm a current application window, fee, award or policy on placement groups.

## Maintenance and checks

- General topics use the local handbook index via `21_placement_brochure_2026_27.md` and `22_academic_pathways.md` in `backend/app/sru_agent/knowledge_base/`.
- The recruiter lists, logo panel and student counts live in `backend/app/data/placement_brochure_2026_27.json`. `placement_brochure.py` selects page-specific evidence for the existing chat prompt. Keeping the tables outside general search avoids suggesting the wrong branch or turning student counts into offers.
- Restart the backend after deploying updated sources. This uses retrieval at answer time and needs no model fine-tuning, database migration or rebuild of the persisted vector index.
- From `backend/`, run `python -m pytest -q tests/test_placement_brochure.py tests/test_placement_overview.py tests/test_buddy_answer_audit.py tests/test_campus_guide_dec2026.py`. The scripted provider checks the evidence sent to the model. Verify live wording separately after release.
