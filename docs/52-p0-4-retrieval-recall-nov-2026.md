# 52 — P0-4: retrieval recall, typo tolerance, LV05 and the plagiarism-software wording (v4.19.0-beta.1)

Update of 1 Jan 2027: what reaches the model after the search is described in docs/128.

## Measured first
Keyword half of the hybrid search (`knowledge.search`, top 6), on the 77 golden questions that cite a handbook file
(evals/golden/golden_v1.jsonl, excluding unanswerable, security, fee and tool items): **the expected fact was in the
top 6 for 68 of 77 before, 70 of 77 after.**

| Missed before | Missed after | Why |
| --- | --- | --- |
| `ml-typo-package` ("wat is the higest pakage") | found | misspelt words matched nothing |
| `ml-typo-library` ("librery timigs?") | found | same |
| 4 Telugu / Hindi script questions | still keyword misses | no shared words; the vector index and the model handle them (real-model eval) |
| `campus-size` ("How big is the SRU campus?") | still a keyword miss | no shared word with "170+ acres" beyond weak synonyms; answered by the vector index and the quick answer |
| `acad-cgpa-pct`, `plc-cell` | still keyword misses | the fact is a formula / a short label in a long passage |

## Change
* `knowledge._closest_known`: a query word that the handbook does not contain at all (4+ letters) is also searched
  as its closest handbook word (similarity ≥ 0.8, same first letter, weight 0.9). Real words are never changed and
  nothing is guessed when no word is close. This replaces adding typos to the synonym list one by one.
* Synonyms: "big", "size", "large", "area", "spread", "acre" also search "acres" / "area".
* `tests/test_v419_retrieval_recall.py` fails if any golden question outside the documented known misses stops
  finding its fact, or if recall@6 drops below 90%.

## LV05 ("Who leads admissions?")
The fact is in the uploaded FAQ document (`data/SRU Agentic AI.docx`, Q16: Dr. Ram Raghotham Rao Deshmukh, Senior
Director of Admissions and Marketing), which is in the vector index. The hybrid search now ranks that passage
**first** for "Who leads admissions?" (cosine distance 0.285, inside the 0.42 cut-off), checked live on 30 Nov 2026.
The golden item `id-admissions-lead` expects that name; its real-model result is in the P0 baseline report. "Who
heads admissions?" does not reach it yet (the word "head" maps to "chancellor" in the synonym list); left for P1-2,
where people's names are checked against evidence.

## Plagiarism software (decision of 30 Nov 2026)
Both sources are kept and the difference is stated, not resolved:
* `03_phd_and_research_regulations.md`: the regulations name Turnitin / iThenticate; the Library Profile lists Drill
  Bit Extreme as software **available through the library**; which tool is **mandatory for Ph.D. thesis
  verification** is not confirmed; check with the Dean, R&D.
* `16_university_library_profile_2025_26.md`: Drill Bit Extreme is described as what the library provides, no longer
  as "used to check Ph.D. theses".
The vector index and the handbook fingerprint are rebuilt for these two files.

## Performance impact
`difflib` only for words missing from the handbook, cached (`lru_cache`, 4,096 words): well under a millisecond
per query after the first use.

## Rollback
Revert this PR (and its vector index files). No schema or API change.
