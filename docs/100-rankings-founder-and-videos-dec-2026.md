# 100. Rankings 2025-26, the founder, and ranking videos (15 Dec 2026)

The owner sent "Significant Achievements of SR University in 2025-26" and the founder's details on 15 December 2026,
and reported that ranking questions showed no video.

## Where the facts live

| Place | What it holds |
| --- | --- |
| `backend/app/sru_agent/knowledge_base/20_rankings_achievements_and_founder_2025_26.md` | the owner's list: NIRF 2025, QS Asia 2027, THE World 2027, THE Asia 2026, THE Subject Rankings 2026 (Computer Science, Engineering), THE Sustainability Impact Ratings 2026 with the 12 SDG ranks, UI GreenMetric 2026, and the founder. Read by local handbook search alongside verified facts. No vector database replacement is needed. |
| `backend/app/sru_agent/knowledge_base/verified_facts.json` (version 2027-28.7) | QS Asia 2027 now reads "19th position among State Private Universities in India"; new facts `fact.rankings.the_asia_and_subjects_2026`, `fact.rankings.the_impact_sdg_2026` (both `university_reported`, so answers say "as reported by SRU") and `fact.about.founder` (verified: also on sru.edu.in/about). |
| `backend/app/sru_agent/quick_facts.py` `_leadership` | "Who is the founder / chairman of SRU?" answers in the owner's wording: Sri A. Varada Reddy, Founder and Chairman of the Sri Rajeshwara Educational Society (SR Educational Academy), which established SRU and oversees its operations; he started the group in 1976 and serves as Chancellor. |

Corrections made to the source list (shown to the owner): the list printed "SDG 6" next to Quality Education, Gender
Equality and Good Health and Well-Being; those are SDG 4, SDG 5 and SDG 3 in the UN numbering. "63th" is written 63rd.

## Videos

Ranking questions never got a video: the video filter treats the word "rank" and any number as a fee or scholarship
question ("EAPCET rank 5000"), and no video topic held ranking videos.

- Two new topics, `Rankings & Achievements` and `Founder & Leadership` (also in Admin → Campus media → Videos).
- Six videos from the official channel (@SRUniversity, checked with YouTube oEmbed on 15 Dec 2026), all full videos:
  "SR University Ranked 91st in NIRF 2025 | Message from Chancellor Sri A. Varada Reddy", "SR University in Top 100! |
  What is NIRF? Explained Simply", two THE World University Rankings 2026 news clips (V6 News, T News, in Telugu),
  "A. Varadha Reddy Garu | Journey, Vision & Legacy in Education" and "Chancellor A. Varada Reddy inspires at School
  of Agriculture Orientation 2025". There is no QS video on the channel yet; a QS question shows the NIRF/THE videos.
- `video_service.no_video_question`: in a rankings question, "rank" and numbers ("NIRF 2025", "801-1000") no longer
  block videos. "What EAPCET rank do I need for a scholarship?", "NIRF rank and fees" and the Chancellor's Merit
  Scholarship still get none.
- `flow_helpers._with_topic_videos`: a rankings or founder question gets its videos even when asked as yes / no ("Is SRU
  NIRF ranked?") or after fee questions. Still one video card per topic per chat.

## Tests

`backend/tests/test_rankings_founder_videos_dec2026.py`: the handbook text and registration, SDG numbering, the new
facts and their status, retrieval of each new fact, the founder answer, the six videos (official channel, admin topics),
ranking and founder questions getting their own topic's videos, scholarship-rank questions getting none, and the yes /
no ranking question after fee talk. `tests/test_handbook_index_current.py` checks that the committed index holds the
new file.
