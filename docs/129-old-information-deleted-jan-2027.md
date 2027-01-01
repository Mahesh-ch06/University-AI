# Old information deleted (1 January 2027)

The university asked for old information to be deleted and only the latest to be used. Until now some of it was stored beside the
newer facts and only left out of answers (docs/128).

Rule used: a line is deleted when a newer approved source gives the same thing. A fact that is dated but is still the newest one
there is (NIRF 2025, the faculty pages of November 2026, the Library Profile 2025-26, founding years) stays.

## Handbook

| Deleted | Newest information, kept |
|---|---|
| NIRF rank 98 in 2023 and 2024, "improved from 98th", "every year since 2021" | NIRF 2025: 91st in Engineering, fourth year in a row in the Top 100 |
| THE World University Rankings 2026 (overall band, 7th, 28th) | The 2027 edition |
| UI GreenMetric 2025 (23rd in India) | UI GreenMetric 2026: 540th worldwide, 16th in India |
| ARIIA 2020 (1st among private institutions) | No newer edition is stored |
| Average package 6 LPA and 6.5 LPA | 8 to 8.5 LPA (19 December 2026); 8 to 10 LPA since 1 January 2027 (docs/135) |
| ECE highest package 13.5 and 14.5 LPA in the school snapshots | 14.53 LPA (Flipkart, Batch 2027) |
| SRiX funding of 76 crore and 13.57 crore (October 2026) | 105 crore raised and 16 crore disbursed by startups (placement brochure 2026-27) |
| Club list of 2023-24 (37 clubs), "37+ clubs" and "20+ clubs" | 39 clubs on the official clubs page (November 2026) |
| Programme list from before the 2027-28 fee card | The programmes on the fee card |

The SRiX figure and the number of clubs were also changed in `verified_facts.json` (version 2027-28.13), the campus card and the
fixed texts in `agent.py`, `policy_engine.py`, `responses.py` and `approved_policies.json`.

`prompts/system.md` (v2.6) and `prompts/rag.md` had the same old figures (20+ clubs, ARIIA 2020, 76 crore, "since 2021"), 2,900+ patents
instead of the approved 2,700+, and November 2026 as today's date. They are corrected. The chat agent's own prompt (`app/sru_agent/prompt.py`) had none of them.

## Stored FAQ

These 13 questions are deleted from `backend/data/SRU Agentic AI.docx` and from the committed search index. The document is read by
the running app too (figure checks and fixed answers), so hiding the entries was not enough.

| Question | Replaced by |
|---|---|
| Mess timings (7:15 AM breakfast and so on) | Handbook 04, 09 and 15: 7:30 to 8:30 AM, 12:00 to 2:00 PM, 5:00 to 6:00 PM, 7:30 to 8:30 PM |
| Is the entrance exam mandatory? | `fact.admissions.routes_and_entrance` |
| What is the application fee? | The fee card, which lists none for UG and PG |
| Dean of the Astra School of Business | Handbook 12 and the faculty pages |
| Dean of PG Studies | The faculty page of Dr. J. Ajayan gives another post |
| Cafeteria hours, vegan food, payment methods (3) | Handbook 04 and 09; docs/123: the other two are not confirmed |
| Highest package, average package (2) | `fact.placements.packages_and_averages` |
| Latest rankings (THE 2026), ranking agencies without QS (2) | The ranking facts |
| What clubs are available? | Handbook 15 |

## How it stays deleted

* `knowledge.REPLACED_TEXT` lists the replaced answers. At start-up `auto_seed.retire_obsolete_fee_knowledge` deletes any copy a live
  index still holds, and both searches skip one.
* A saved staff-approved answer that quotes the older SRiX figure or ARIIA 2020 is not reused (`OBSOLETE_ANSWER_MARKERS`).
* `tests/test_old_information_removed.py` fails when one of the old lines comes back.

## Not changed

* The six approved "Why choose SRU" answers say "THE World University Rankings 2026" and "8,900+ publications". Newer: the 2027
  edition (same band) and 9,300+. They are the university's own approved text, and the university chose to keep them as they are.
* Transport in-charge: the FAQ names Mr. Ram Prasad, the handbook Mr. A. Keerthi Reddy. Neither is dated. The university said to leave it.
* Average packages of the single schools (4 to 6 LPA, October 2026) are the newest there are, although the overall average is now higher. The university has no newer ones.

## Put back on 1 January 2027: five department clubs

The university confirmed that these clubs of the deleted 2023-24 list still run, although they are not on the official clubs page:
SAE Collegiate Club and Robotics Club (Mechanical Engineering), ElectrAIfy Club (EEE), Byte Optimizers Club (IoT, ECE) and AGRIGYAN
(School of Agriculture). They are in handbook 15 and in `campus_life.DEPARTMENT_CLUBS`. The total stays 39, the number on the official
page. Before this, Buddy answered "Is there a robotics club?" with "We can't confirm". Only the department of each club is known, so
the answers say no more than that. The other clubs of the old list were not named, so they stay deleted.
* The rows in the live database were not touched. Nothing changes for students until this is merged and deployed.
