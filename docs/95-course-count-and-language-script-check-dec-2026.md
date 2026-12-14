# Course count first, language script check, 14 Dec 2026 audit fixes

Branch `feat/course-count-telugu-companion`. Covers the owner's 14 Dec 2026 requests and the 14 Dec chat export
audit (39 chats; 8 from real students, the rest internal checks).

## 1. "How many courses are available?"

**Before:** the student got the UG / PG card with no number ("missing flow"). Roman Telugu ("clg lo enni branches
unay") got no count either.

**Now:** the answer starts with the exact count from the fee card, then offers the list or details about one
programme:

> SR University's 2027-28 fee card lists **26 programmes**: **21 undergraduate (UG)** and **5 postgraduate (PG)**.
> Would you like the **UG** or **PG** list, or details about one programme?

- `card_service.programme_counts()` counts the same list the programme buttons show
  (`build_programme_catalogue_card`), so the number and the buttons cannot disagree. Counts by area are included
  (UG: Engineering (B.Tech) 10, Computing & Sciences 5, Business, Hospitality & Commerce 4, Agriculture 1, Design 1;
  PG: Management 2, Engineering & Technology 1, Computer Applications 1, Sciences & Agriculture 1).
- Tool contract (internal, model-facing):
  - `show_programmes` without a level returns `status: "ask_level"` with `programme_count`, `ug_count`, `pg_count`,
    `ug_areas`, `pg_areas` and a `count_rule` note (exact numbers, never "over 25" or "many").
  - With a level it adds `area_counts`.
  - `list_programs` adds `programme_count`, and `ug_count` / `pg_count` for the full list.
- The level card's subtitle and option descriptions carry the counts. The fixed replies stay at 220 characters or
  less, so a repeat tap is not cut to "As I shared just above".

## 2. Widget header

"Admissions assistant" became **"Your AI University Companion"** (chat header, widget launcher label and iframe
title, and the `chat.status_online` catalog entries that held the English text).

## 3. Replies in the selected language never fall back to English because of a stray letter

**Root cause** (reproduced with the lite model): with Telugu in English letters selected, the localiser returned
"Mee mind lo ഏത് B.Tech branch undi?" (Malayalam letters). Validation rightly rejected it, so the student saw
English. A Tamil reply had a Malayalam vowel sign.

**Changes** (`lingo/quality.py`, `lingo/localize.py` `loc-2026-12-14.2`, `lingo/instruct.py`
`lang-2026-12-14.1`, `agent.py`, `memory.py`):

- `quality.foreign_scripts(text, script)`: scripts that do not belong in a reply (a Roman reply is English letters
  only; a native reply is its own script plus English letters for names and terms).
- Localised texts with letters of another script are rejected. A rejected item is retried **once**, within a
  4-second budget, with the reason and the exact words to rewrite ("write these words in English letters: ఏ, లో").
  English is kept only if the retry also fails.
- The localisation prompt and the reply-language instruction pin the script, and Roman prompts carry the usual
  spellings (Telugu: unnayi / undi, ye (which), mariyu, meeru, enni, entha...; Tamil and Hindi lists too).
- A reply the model wrote with stray letters is repaired before the turn ends (`localize.repair_script`, one lite
  call; kept as it is if the repair changes a number or still has stray letters). The done event's `answer` and the
  saved history (`memory.replace_last_reply`) carry the corrected text, so the student sees it.
- Roman Telugu detection: "avvala", "vadda", "vaddu" added ("sru lo join avvala vadda" was read as English).

No API contract change: the done event keeps its fields; only the text of `answer` may be the repaired one.

## 4. Audit fixes from the 14 Dec chats

| Chat | Fix |
|---|---|
| "how many ranking do sru have" opened with "SR University holds top national and global rankings" | The ranking facts reach the model with a rule: open with the specific ranks and bands; never sum them up as "top" rankings; SRU's own description stays attributed (rule 22). Sent with the facts (`fact_service.RANKINGS_RULE`) because the static prompt is at its 10,000-character limit. |
| "who is the student scored highest package" got figures only | The highest-package fact names the students, as the placement handbook (05, 09) and the placement card already do: B. Shiva Krishna (Microsoft, 2024), Kencha Bhavana (Amazon, 2025), Mohammed Akramuddin (ServiceNow, 2026). |
| "₹50,000 comes off your fee: ₹3,65,000 → ₹2,30,000" | The figure also counted a 25% scholarship that was still an estimate. The line now says so ("this also counts your 25% scholarship, confirmed with your final marksheet"). |
| "High-Volume Volume Partners" | The model's own wording, not in any source. Not filtered: a repeated-word filter would also change normal Telugu and Hindi doubled words ("chala chala"). |
| "sru lo entha mandhi students unaru" | Answered honestly (SRU's own student count is not in the sources; only the parent society's 1,00,000+ across 185 institutions). No change. |
| "will u recommend me to join sru" answered in Hindi (12 Dec) | Already fixed by the 12-13 Dec releases (English detection and the join-decision answer); covered by `test_chat_audit_dec12_2026.py`. |

## 5. On hold: Semester 1 fee as the fee card headline

The owner asked to decide on this later. The work (headline "Payable now · Semester 1", "Then ₹X per semester
(year 1) · first year ₹Y", chat and share text, tests) is kept on branch `feat/fee-card-semester-headline` and is not
in this release. Kept here: the unique row key in the fee summary table (two "Examination fee" rows caused a React
duplicate-key warning; no visible change).

## 6. Measured language check

Six real fixed replies (the explore question, the count reply, the fee and hostel lines) localised with the free-tier
lite model, per language pair. A reply counts only if it passes the same validation the server uses (numbers, ₹
amounts and names kept, the right script, no letters from another script). Measured on 14 Dec 2026 with a
local script; the outputs are not kept in the repo.

Each cell: replies accepted / 6, then model calls (one batch; 2 means the retry was needed).

| Run | te (Roman) | te (Telugu) | ta (Tamil) | hi (Roman) | hi (Devanagari) |
|---|---|---|---|---|---|
| Before (loc .1: retry with a general reason) | 5 / 6, 2 calls | 6 / 6, 2 calls (the retry fixed one) | 6 / 6, 1 call | 6 / 6, 1 call | 6 / 6, 1 call |
| After (loc .2: the retry names the stray words; Roman spellings in the prompt) | 6 / 6, 2 calls (the retry fixed one) | 6 / 6, 1 call | 6 / 6, 1 call | 6 / 6, 1 call | 6 / 6, 1 call |

- The one failure before the change: "Which B.Tech branch do you have in mind?" came back as "Meeku ఏ B.Tech branch mind
  lo undi?" (Telugu letters in Roman Telugu), and the retry produced "…mind లో ఉంది?". The student would have seen
  English. After the change the retry gives "Meeku ye B.Tech branch mind lo undi?".
- No accepted reply had letters from another script in either run.
- Spelling seen in one Telugu reply: "విషయాన్నీ" where "విషయాన్ని" is usual. Minor, readable; not filtered.
- Limits: 30 replies a run is a small sample, and nobody who speaks these languages has reviewed them; this checks the
  script, numbers and names, not how natural the wording is. It is not an accuracy percentage for the whole chat. A
  native-speaker review of a sample of real replies is the next step for that.

## 7. Also in this release

- The unused backend `University-AI-1` was deleted on Render (owner's request), so its address is removed from the
  Content-Security-Policy in `render.yaml` and `frontend/vercel.json` (`test_phase4_architecture.py` now checks it is
  gone).
- `memory.set_redis_client(None)` (application shutdown) also forgets the closed client, so it is never reused. A test
  that set a stand-in client used to leave it behind and break two later tests when the suite runs without
  `TEST_REDIS_URL`.

## 8. Live check after the release, and the follow-up fix

Production checks on 14 Dec 2026 after deploying the release above (synthetic student, real model):

| Check | Result |
|---|---|
| "how many courses are available?" (English) | Pass: "a total of **26** undergraduate and postgraduate programmes" |
| "clg lo enni branches unay" (Roman Telugu, detected) | Count first, in Roman Telugu, but "21 undergraduate programmes (branches)": the UG count, not 26 |
| Telugu chosen, "how many courses are available?" | **Fail: the model answered in English** (the same sentence as the English chat) |
| Roman Telugu chosen, "which btech branches are there?" | Pass: Roman Telugu, no Telugu letters |
| "how many ranking do sru have" | Pass: specific ranks (NIRF 2025 Engineering 91, University 101-150, THE band) |
| "who is the student scored highest package" | Pass: names B. Shiva Krishna (Microsoft, 51 LPA) |

The language resolved correctly (Telugu, Telugu script); the model ignored it. The release above only checked
code-written texts and stray letters, not a whole reply in the wrong language. Follow-up (branch
`fix/model-reply-language-check`):

- `agent._language_checked`: when a reply is clearly not in the turn's language (`lingo.quality.language_matches`),
  it is translated once by `lingo.localize.translate_reply`, with the same checks as every localised text (numbers,
  ₹ amounts, names and Markdown kept, one retry). English is kept when that is not safe. The widget shows the done
  event's answer and the saved history is corrected to match. Runs before the stray-letter repair.
- `lingo.quality.broken_words`: one English letter stuck to letters of the reply's own script inside a word (the lite
  model wrote "అత్య aధిగా" for అత్యధిక). Such a text is rejected with the words named, and the repair step fixes it
  in model-written replies. Longer English parts with a suffix ("CSEలో") stay allowed. Prompt version loc-2026-12-14.3.

Measured with the free-tier lite model, translating two of the English replies above: 6 / 6 translated into Telugu,
Roman Telugu and Tamil (7 calls; one retry). One Telugu output had "అత్య aధిగా", which the new check now rejects;
re-run: 2 / 2 Telugu, no retry, one readable but non-standard hyphen ("అత్య-ధిక"). Small sample, no native-speaker
review.

## Tests

- `tests/test_programme_count_and_concession_note.py`: counts match the fee card and the buttons; tool selection for
  count phrasings (English and Roman Telugu); tool counts; reply texts and their length; concession note.
- `tests/test_language_script_repair.py`: `foreign_scripts`, rejection reasons with the words to fix, the one retry and
  its time budget, `repair_script` (safe and unsafe repairs), `replace_last_reply`, the repaired done event, the
  instruction text and spellings.
- `tests/test_chat_audit_dec14_2026.py`: rankings rule, named top offers, Roman Telugu detection.
- `tests/test_adaptive_language.py`: updated for the retry (the call count includes it).
- `tests/test_round3_speed.py`: clearing the shared Redis client also forgets it.
- `tests/test_reply_language_check.py`: an English reply is translated when another language was chosen (native
  and Roman), replies already in the language and short ones are left alone, an unsafe translation keeps English,
  the history matches, the order in `run_agent`, and the broken-word check and repair.
