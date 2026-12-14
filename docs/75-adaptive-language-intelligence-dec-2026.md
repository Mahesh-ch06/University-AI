# 75. Adaptive Language Intelligence (Dec 2026)

SRU Buddy answers in the student's language and script: English, all 22 languages of the Eighth Schedule, and a
growing list of regional languages. The student can choose a language once (or never), switch at any time in the
chat or in the settings, and the whole chat follows: replies, fixed messages, chips, cards, the Home Away From Home
card, forms and errors. Facts never change with the language. Builds on docs/65, docs/67 and
docs/74-hostel-interest-regional-personalization (not the fee-answer docs/74).

## 1. Audit (before this change)

| Area | What was there | Problem |
|---|---|---|
| `sru_agent/language.py` | 5 values (english, telugu_roman, hinglish, hindi, tamil), keyword lists | Every message re-decided the language; Marathi, Kannada, Malayalam, Bengali... were answered in English; no saved preference |
| `response_builder.detect_language_hint` | A second, separate language hint in the reply brief | Conflicted with the first (Telugu script -> "Telugu script" here, "Telugu in English letters" there); two language lines in one prompt |
| Fixed replies, chips, cards, forms | English only | A Telugu conversation got English greetings, chips, card labels and errors |
| Fee guard (`_EXPLICIT_FEE_ASK`) | English regex | "హాస్టల్ ఫీజు ఎంత?" was treated as "fee not asked" and the fee was withheld |
| Retrieval | The raw message | A native-script question found no English handbook passage |
| Persistence / admin | Nothing | No preference, no lead field, no insight |

Kept: the fact lock, the static prompt prefix (cache), the fast paths, streaming, the Home Away card, the hostel
lead sync. Replaced: the two competing language lines (one line now, decided once per turn).

## 2. Architecture

```
message ──> lingo.detect (script + Roman lexicons, code-mixing, confidence)
        ──> lingo.requests ("Explain in English", "Telugu lo cheppu", **Selected language holds (13 Dec 2026).** The owner's rule: the language a student picks is the language of every
reply in that chat. Telugu with native script gives replies fully in Telugu script; Telugu with English letters gives
Roman Telugu; a Hindi or English message does not move it. Only a request typed in the chat ("Explain in English",
"Hindi lo cheppu") changes it, for that conversation, and the saved choice stays. Before this, the first-visit form
saved `auto_language_switch: true` ("Adapt automatically") without asking, so detection overrode the pick. Now the
frontend saves `auto_language_switch` as true only for Auto-detect / Other, the settings panel no longer shows the
"Adapt automatically" / "Keep my language" toggle, and `Preferences.locked` is true whenever a language is selected,
so profiles saved before the change hold too. Tests: `tests/test_language_detect_dec2026.py` (a mixed chat of
English, Roman Telugu, Roman Hindi, Telugu script and "ok" for each selection) and `tests/test_adaptive_language.py`.

**Detector fixes (13 Dec 2026, from the owner's chats).** Roman Hindi with "kay/kayse/ka/ki/ke/ko/se/me" was read as
Marathi; English questions with "hai"-like or Indic-looking words were read as Hindi; "mess menu" was read as Punjabi;
Telugu spellings "untadha/untayi/chep" were missed. The lexicons were corrected, a few English words never count as
Indic unless a lexicon lists them, and "Telugu lo chep" is a Telugu request.

"From now on, speak in Hindi", ...)
        ──> lingo.resolve (priority below) ──> Resolution(language, script, source, status, updates)
                 │
language_turn.begin(): saves profile / conversation changes, records the event, syncs leads,
                       keeps the Resolution in a context variable for the whole turn
                 │
  ├─ prompt: ONE "REPLY LANGUAGE FOR THIS MESSAGE" line (lingo.instruct), in the dynamic suffix (cache kept)
  ├─ retrieval / tool choice / fee rule: lingo.normalize.understood() adds an English gloss, no model call
  ├─ fixed replies (_say), chips, Home Away greeting: lingo.localize (one lite call, validated, cached 30 days)
  ├─ done event: language {language, script, source, detected, confidence, mixed, status} + suggestion_labels
  └─ telemetry: detected_language, response_language, response_script, language_confidence, quality report
```

Files: `backend/app/sru_agent/lingo/` (`registry.json`, `registry.py`, `detect.py`, `requests.py`, `resolve.py`,
`instruct.py`, `normalize.py`, `quality.py`, `localize.py`, `quality.json`), `language_turn.py`, `language.py`
(legacy facade), `services/language_service.py`, `models/language.py`, migration `n4o5p6q7r890`,
`supabase/adaptive_language.sql`. Frontend: `src/i18n/` (registry copy, catalogues, `index.ts`),
`components/LanguageForm.tsx`, `hooks/useLanguage.ts`, `components/admin/LanguageInsightsPanel.tsx`.

### Registry (`lingo/registry.json`, copied byte-identical to `frontend/src/i18n/registry.json`; a test checks)

BCP 47 codes and ISO 15924 scripts. English; the 22 scheduled languages (Assamese, Bengali, Bodo, Dogri, Gujarati,
Hindi, Kannada, Kashmiri, Konkani, Maithili, Malayalam, Manipuri, Marathi, Nepali, Odia, Punjabi, Sanskrit, Santali,
Sindhi, Tamil, Telugu, Urdu) with every script they are written in (Punjabi Gurmukhi + Shahmukhi, Sindhi Arabic +
Devanagari, Manipuri Bengali + Meetei Mayek, Kashmiri Arabic + Devanagari, Santali Ol Chiki + Devanagari); regional
languages (Bhojpuri, Tulu, Haryanvi, Rajasthani/Marwari, Gondi, Lambadi, Chhattisgarhi, Magahi, Awadhi, Garhwali,
Kumaoni, Kodava). Adding a language = one entry (code, names, scripts, aliases, popularity) and, optionally, a
catalogue; nothing else changes. "Other language" stores the typed name for staff and replies follow the fallback.

Support status is measured, never assumed (`lingo/quality.json`, written by the evaluation): `supported` needs 3+
live cases with 100% script compliance, 100% facts and 90%+ language correctness; `limited` when the model cannot
write the language or script (below 67%) or changes facts once there are 3+ cases; otherwise `beta`. Unmeasured:
scheduled = beta, regional = limited. Limited languages are answered in simple English with one sentence saying why
(the student may keep writing in their language). Beta languages get "prefer short, simple sentences".

### Priority (`lingo/resolve.py`)

1. An explicit instruction in this message ("Explain in English", "Telugu lo cheppu", "హిందీలో చెప్పు").
2. This conversation's temporary switch (an earlier explicit instruction).
3. The language selected in the language menu (first-visit form or settings), in the script selected with it. It
   holds for the whole chat whatever language a message is written in (owner's rule, 13 Dec 2026; see below).
4. A confident detection, only when the menu is on Auto-detect (or "Other"), when the switch is real (see below).
5. The language this conversation is in.
6. The saved preference.
7. A first message with nothing saved: the best detection (>= 0.45).
8. English.

A switch is "real" only when: it is not English words inside a code-mixed chat (English needs 3+ English words to
move a Telugu/Hindi chat), it is not a close neighbour the detector confuses (Roman Urdu reads as Hindi, Bhojpuri as
Hindi, Assamese as Bengali, Tulu as Kannada, Konkani as Marathi), and the current language is one the detector names
reliably (`DETECTABLE`: en, te, hi, mr, ta, kn, ml, bn, gu, pa, ur, or). A Konkani or Santali speaker is never moved
to another Indian language by detection, only by asking. Short replies ("ok", "Yes", "👍", "B.Tech CSE", numbers)
keep the conversation language. Buttons and forms never change the language.

Script is resolved independently: an explicit script request ("Telugu script lo cheppu", "english letters lo
cheppu", "reply in native script"), else the conversation's, else the saved one when it belongs to the reply
language, else Roman (English letters). English is never transliterated. A native-script preference for Telugu never
puts a Hindi reply in Telugu letters.

"From now on, speak in Hindi" / "ఇకపై తెలుగులో" / "ab se hindi mein" update the saved preference (and record an
event with source `chat`); every other request is for this conversation only. A fresh chat starts from the saved
preference; resuming a chat restores its language. Switches are never announced.

### The reply instruction (`lingo/instruct.py`, `INSTRUCTION_VERSION`)

One line, in the dynamic suffix (the cached static prefix is unchanged). Roman: "{Language} written in English
letters (Roman script) (e.g. "Meeru ela unnaru?"), the way students type it on their phones. Never {script}." Native:
"{Language} in {script} (e.g. "మీరు ఎలా ఉన్నారు?"). Write "SR University" and "SRU" in English letters...". Both add:
keep common English academic words (admission, scholarship, hostel, placement, fee, B.Tech, CSE, eligibility...),
natural not word-by-word, no excessive formality; mixed messages are mirrored without slang or abusive words. FACT
LOCK: amounts, dates, phone numbers, URLs, programme and university names stay exactly, Western digits, each amount
with its item. The examples per language are the spec's ("Meeru ela unnaru?", "Aap kaise hain?", "Tumhi kase aahat?").

### Cross-language retrieval (`lingo/normalize.py`)

A glossary of admission concepts (hostel, fee, scholarship, admission, eligibility, placement, course, food/mess,
room, transport, university, campus, last date, documents, how much, how, available, where, when) in every major
script and common Roman spellings. `understood("SR University లో హాస్టల్ ఫీజు ఎంత?")` = the message plus
"(hostel fee how much)". Used for retrieval, tool selection and the explicit-fee rule. No model call; facts come only
from the retrieved English sources.

### Localising code-written text (`lingo/localize.py`)

Fixed replies (`_say`), chip labels and the Home Away greeting (when the model did not already write it in the reply
language) go through one lite-model call per batch: JSON in, JSON out, 6 s timeout, temperature 0. Every item is
checked: the same numbers, amounts, URLs and e-mail addresses, the same `**` count, a sane length, no native letters
in a Roman target, the target script present in a native one. Anything that fails keeps the English original.
Results are cached 30 days (in process + Redis/DB cache, key includes the prompt version). Chips keep their stable
English value; only the label changes (`suggestion_labels`), so a localised label never changes what the backend
receives. Never used when the model is off (admin switch) or in tests with a scripted model.

### Frontend

* First visit (`LanguageOnboardingCard`): "Let's speak your language" / "Your Buddy. Your Language." / "Feel
  comfortable asking me anything in the language you prefer.", a globe icon, a searchable combobox (English and native
  names, aliases; Auto-detect first and default; Popular, All languages, More Indian languages; Beta tags; Other
  language), the script choice once a language is chosen (English letters marked Default, native script(s) with that
  language's example), "Let's get started", a quiet "Skip", "You can change your language anytime." It sits in the
  chat (never blocks it), scrolls into view inside the chat, animates in (off with reduced motion), and is shown once:
  never again after a choice or a skip (server profile + local copy).
* Settings (globe button in both chat headers, with the current language code on wider screens): language and
  script, saved without a reload, a new chat or any lost state. A selected language holds for the whole chat; the
  adapt/keep toggle was removed on 13 Dec 2026 (its catalogue keys stay unused).
* Localised: welcome text, quick-start heading, placeholder, thinking, load older, latest, errors, the home state
  form, the whole Home Away From Home card (messages per category, four actions, labels), chip labels, a11y labels of
  the language controls. The UI follows the reply language of the conversation, else the saved preference.
* Catalogues: `src/i18n/catalog/<lang>-<Script>.json`, loaded lazily (about 2.3 kB gzip each). Generated by
  `scripts/i18n/generate_ui_catalog.py` (checks every key, placeholder, kept name and the script share) and marked
  `"review": "machine"` until a native speaker reviews them. Missing keys fall back to English.

### Home Away From Home

The home state never decides the language. The welcome prompt (`prompts/home_state_welcome_v2.md`) writes in the
REPLY LANGUAGE of the turn; the card's fixed texts come from the catalogue of that language and script.

## 3. Data, API, admin

See docs/11 (schema), docs/12 (API), docs/15 (memory), docs/21 (admin). The Supabase SQL is
`supabase/adaptive_language.sql` (idempotent, additive; verified twice on a fresh database and before the Alembic
migration, which then also runs cleanly; downgrade and upgrade verified). The admin section never shows estimated or
sample numbers, keeps "chosen" and "detected" apart, and language is never used to infer ethnicity, religion, culture
or admission suitability.

Privacy: preferences are in the profile (no new personal-data table); events carry the chat session id only and are
deleted with the profile; telemetry stores languages, never message text; the admin CSV masks session ids.

## 4. Validation

Commands: `pytest tests/test_adaptive_language.py` (53 tests), `python evals/language/run_language_eval.py offline`,
`... live --max-calls N`, `... summary --write-status`, `python evals/language/perf_compare.py --base <old tree>
--count-tokens`, `npx playwright test e2e/adaptive-language.spec.ts` (7 tests; `LANG_SHOTS=<dir>` saves screenshots).

Results (10 Dec 2026):

* Backend suite: 2,434 passed, 3 skipped, 0 failed (model calls blocked, as in CI). Frontend: `tsc -b`, `vite build`,
  unit scripts, 31 Playwright tests pass; oxlint shows no warning in the new files.
* Offline: curated detection 36/36, explicit requests 15/15, conversation flows 20/20 turns. On 1,519 sentences of the
  machine-written catalogues (harder: UI text): native scripts te, ta, kn, ml, bn, gu, pa (Gurmukhi), ur, or, mr,
  Meetei 100%; hi 88%, ne 90%, as 97%, pa (Shahmukhi) 77%, sd/ks (Arabic) 85%. Roman typing: hi 91%, ta 76%, te 69%,
  bn 55%, kn 56%, ml 52%, mr 46%, pa 59%, gu 27%, or 25% (an undetected Roman message keeps the conversation
  language, it is not answered wrongly). Languages that share a script with a bigger one (Sanskrit, Konkani,
  Maithili, Dogri, Bodo, Sindhi/Kashmiri in Devanagari, Manipuri in Bengali script, Roman Urdu) are mostly read as
  Hindi / Marathi / Bengali; this is why they are never auto-switched (section 2).
* Live, production model `gemini-3.5-flash-lite`, the verified hostel fee question asked in each language/script, real
  system prompt, deterministic checks (script share, language, both amounts ₹1,25,000 and ₹10,000, no amount outside
  the facts, the university name kept): 18 answers over 16 language/script pairs; 16 passed. The 2 failures were the
  first Malayalam answers: Roman gave the non-AC deposit (₹5,000) for an AC room, and Malayalam script wrote "SR
  University" as "Sri University". The instruction now says to keep "SR University"/"SRU" in English letters and each
  amount with its item; both Malayalam pairs then passed. Median latency 0.7 to 1.2 s; prompt about 3,180 tokens.
  Statuses: English supported; every measured pair beta (fewer than 3 cases each; a free-tier key allows 20 calls a
  day per model). The runner is resumable: `live --repeat 3` fills the table and promotes pairs that meet the bar.
* Performance (same 10 messages, old vs new code): language decision 2 µs -> 37 µs per message (in-process, no I/O);
  system prompt 2,716 -> 2,796 tokens on average (English turns 2,716 -> 2,686, because the second language hint is
  gone; non-English +54 to +150 tokens for the precise instruction). No extra model call on the model path;
  streaming unchanged. A code-written reply in a non-English language costs one lite call the first time (1.07 s for
  3 texts, Telugu) and nothing after (cached).

## 5. Voice-ready (no new dependency)

The language decision is independent of the input channel: `resolve()` takes text plus a `source`. A future voice
input only has to pass its transcript (and, if the speech service reports one, its language tag) as `source="voice"`;
the registry's BCP 47 codes and ISO 15924 scripts map directly to speech-to-text and text-to-speech locales (e.g.
`te-IN`, `hi-IN`), and the Roman/native choice decides whether a reply is spoken from the native text. Nothing voice-
related is installed or called today.

## 6. Known limitations

* UI catalogues are machine-written (`review: machine`): they passed the automatic checks, not a native speaker. The
  Santali Ol Chiki catalogue may be missing if generation hit the daily quota (English is shown instead).
* Live validation covers 16 pairs with 1 to 2 cases each; nothing beyond English is marked `supported` yet.
* Roman typing of most languages is often not identified (kept as the conversation language) and some languages are
  read as a bigger neighbour; explicit requests and the saved preference always win.
* Not localised: admin pages, the fee / eligibility card internals (tables, amounts, programme names), admin-written
  quick-start tiles and ads, and texts the model writes in English inside tool results it quotes.
* The first non-English fixed reply of a kind waits for one lite call (cached afterwards); if it fails or times out
  the English text is shown.
* Localised chip labels are not saved with the chat history: after a reload, old chips show their English value.
* The widget has no dark theme switch today; the new components use the theme tokens and follow one when enabled.
* Screenshots in this environment used Noto fonts; students' devices use their own Indic fonts.

## 7. Deployment

1. PR 103 (hostel interest) is merged; this builds on it (migration `n4o5p6q7r890` follows `m3n4o5p6q789`). In
   Supabase, run PR 103's SQL before `supabase/adaptive_language.sql`.
2. Database: either let the app run Alembic on deploy, or run `supabase/adaptive_language.sql` in the Supabase SQL
   Editor first (both is fine). Additive only; no data changes.
3. Deploy backend and frontend together (the frontend reads the new `language` and `suggestion_labels` fields but
   works without them).
4. Optional: `python evals/language/run_language_eval.py live --repeat 3` with a paid key, then `summary
   --write-status`, commit `lingo/quality.json`.
5. Optional: have native speakers review `frontend/src/i18n/catalog/*.json` and set `"review": "native"`.

## Update, 14 Dec 2026

Replies and localised texts may not contain letters of another script; a rejected localisation is retried once
with the words to fix, and a model reply with stray letters is repaired before it is saved. See
`docs/95-course-count-and-language-script-check-dec-2026.md`.
