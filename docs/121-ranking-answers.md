# 121. Ranking answers: global and national results apart (24 Dec 2026)

SR University reported that a ranking answer could be read as "7th in the world", because "7th" stood right after
"World University Rankings 2027". Every ranking answer now names the ranking and its year, then gives each result on its
own line with its scope and exact category:

> According to the **Times Higher Education (THE) World University Rankings 2027**:
>
> - **Global ranking:** 801–1000 band worldwide.
> - **National category ranking:** 7th among state private universities in India, as reported by SR University.

## Where the wording comes from

`backend/app/sru_agent/rankings.py` is the only place that formats a ranking. It reads `metadata.ranks` of the ranking
facts in `knowledge_base/verified_facts.json`, so a new edition is one change in the data. Used by:

| Place | What it shows |
| --- | --- |
| `focused_answers._rankings` | plain ranking questions: one ranking, all of them, only the global or only the national results |
| `agent.py` | the texts written ahead for "About SRU" and "Why choose SRU" |
| `policy_engine.py` | the answer used when the model cannot be reached |
| `fact_service.RANKINGS_RULE` | the rule the model gets with the ranking facts (it is not in the general system prompt) |
| `rankings.separate` | the last check on a model answer: a sentence that mixes scopes, or puts a national place right after a ranking's name, is replaced by separate lines |

The last check also names an Asia band "Asia ranking" (never "Global ranking"), keeps the two results of the subject,
sustainability and GreenMetric rankings on their own lines, and adds "as reported by SR University" where a place only
SR University states has lost it. Plain questions in Telugu or Hindi letters ("ప్రపంచంలో SRU ర్యాంక్ ఎంత?") get the same
answer as in English, in the student's language.

"Is SRU 7th in the world?" is corrected first ("7th is SR University's place in a category within India, not a world
rank."), then the ranking follows. Another year, an entrance-exam rank, a comparison or a "why" question goes to the
model with the same facts and rule.

## Another university's rank

`rankings.only_known` checks the model's answer against the facts and passages of the same turn. A rank or band given for
another university that no source holds is removed, and one line says that verified figures are held only for SR University
(`knowledge_base/ranking_phrases.json`, five languages). On 24 Dec 2026 the model had given NIRF ranks for VIT from
memory. SR University's own results in the same sentence stay.

Asked who gave a place such as the 7th, `rankings.who_states` keeps two things apart: the ranking is published by THE or QS,
the place within India is SR University's own statement. `postprocess.accreditation_wording` keeps "the only private
university in Telangana" to what SR University says it of (national and global ranks), not NBA accreditation.

## What each figure rests on (checked 24 Dec 2026)

| Result | Source |
| --- | --- |
| THE World University Rankings 2027, 801–1000 band | THE's own page for SR University |
| THE 2027, 7th in its category in India | SR University only. THE's page does not show it. The admissions page and the fee card print "private universities"; "state private universities" is the wording SR University gave on 24 Dec 2026 |
| QS Asia 2027, 701–710 band; 19th among state private universities in India | SR University's announcement and the press report on it |
| NIRF 2025, 91st (Engineering), 101–150 band (University) | NIRF 2025, India only |

A place that only SR University states carries "as reported by SR University" in every answer.

Removed because no source supports them: "1st in Telangana" and "#1 in Telangana" in the handbook and the retrieval prompt.

## Not changed

The six manager-approved "Why choose SRU" answers (`why_sru_drafts.json`) stay word for word as in SR University's
Word file. They say "private universities" for the 7th (THE) and 19th (QS Asia) places. On 24 December 2026 these lines
said "state private universities" for a short time; SR University then sent the file again and asked for its text only, so
do not align them with the ranking answers.

## Tests

- `backend/tests/test_ranking_clarity_dec2026.py`: the format, every scope, the misunderstanding, questions that must not
  be taken over, the stored facts, the handbook and prompts, other scripts, and the last check.
- `evals/student_questions.txt`, chats marked `ranking`: asked with the real model through the workflow input
  `students-ranking`. The check `ranks_mixed` points to a line that holds both a band and a national place.
