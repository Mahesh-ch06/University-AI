# Conversation intelligence, interaction quality and staff follow-up

23 December 2026 · branch `feat/conversation-intelligence` · starts from `main` at `ce68f9f`

> Since 2 January 2027 the fee form has no "Not now" or "Skip" any more, and asks for the name first and the number after it ([docs/137](137-name-and-number-before-fees-jan-2027.md)). Where this note describes skipping the form, docs/137 applies.

Buddy should listen, remember, answer the question that was asked and know how to go on. This note records what was wrong, what changed, how each of the 124 acceptance cases was checked, what was measured and what is still open.

Not merged and not deployed. All checks used made-up students, disposable databases and no outside services, except a small run against Gemini described under [Real AI](#real-ai).

## Why Buddy felt like it was not listening

| What a student saw | Root cause | What changed |
| --- | --- | --- |
| “CSE” in a scholarship check got “What can I call you?” | The name question counted turns and could replace the open step. | `interaction.py` decides once, after the answer is complete. The name is asked after two real exchanges, never on top of a step, a question, a picker or a contact form. |
| A biryani or coffee price opened the mobile form | Any question with a price word was treated as a fee question. | Protected amounts are tuition, scholarship, hostel and transport prices from the calculator’s own list. Food prices, stipends and packages are public. |
| A question about the canteen got a hostel answer and a counsellor card | Place and subject were matched separately, by keyword. | `places.py` finds the place first (canteen, cafeteria, kiosk, mess, delivery, library, reading hall, sports), then what is asked about it. A place that is excluded stays out, and a follow-up keeps the same place. |
| “How much?”, “On Sundays?”, “yes”, “the canteen, not the hostel” started again or hit a busy reply | Each turn was read alone. The question Buddy had just asked was not stored. | `open_question.py` stores what Buddy last asked. `followups.py` completes a short reply from it. |
| Leaving an estimate to ask something else lost the estimate | The step was closed by any other topic. | The step is kept silently. “Back to my estimate” in any wording returns to the same step. |
| “Not now” was followed by the next request | Every form had its own rule. | A refusal gets “No problem.” and no other request on that turn. A call offer then waits for five more questions. |
| A call was offered with nothing missing, with the fields already open | The offer depended on a phrase in the reply. | An offer needs a stated gap or a request. It shows the exact question first; the fields open only after “Request a call”. One offer gives one receipt, also after a retry or a lost connection. |
| The fourth “CSE placements” brought hostel and library buttons | Empty button rows were filled from a fixed list. | No filling. At most three suggestions, from the neighbouring subject only. Form and catalogue options are kept in full. |
| “Why choose SRU?” came with a video, buttons and a name question | The approved answer went through the general reply path. | A protected path shows one approved answer and nothing else, on every route, on retry and on reload. Since 25 Dec 2026 SRU's campus tour video is shown under it, at SRU's request, and nothing else is. |
| “Please tap Retry” without a button; different replies for tap, type and history | The page and the server each had their own rules. | “Try again” is the only button under a technical failure, and it sends the same question once. Typed, tapped, quoted and spoken text take the same path. |

## Changes the owner asked for after the first review (23 Dec 2026)

These replace what the specification says for the same point.

| Owner’s decision | Specification cases it changes | What Buddy does now |
| --- | --- | --- |
| The gym is beside Block 1; all other sports are beside Block 3. | SCOPE-05, TALK-11 | One place in the data (`verified_facts.json`), both handbooks and the search index. |
| No call for a small question such as the quality of the biryani. | Call offers in SCOPE and TALK food cases | Food, meals, laundry, gym, sports, library, clubs, events, Wi-Fi and parking bring no call offer. The missing detail is still counted for the staff (Admin, Follow-ups). A student who asks for a call gets one. |
| The name is compulsory once Buddy asks for it. | NAME-02, NAME-04, NAME-06, TALK-06, UX-01 (“optional name”) | The name field takes the place of the message box, without “Not now”. Details in `docs/113-admissions-conversation.md`. |
| Quick answers must feel like a conversation, not a notice (“make it interactive”). | “Let a complete answer stand” for small facts about the hostel, sports, clubs, library, campus, placements, rankings and admission steps | A short answer ends with one question about the student and buttons that answer it (`next_question.py`, wording in `next_questions.json` in five languages and scripts). “Yes” takes the first choice, “no” is accepted. Each question comes once per chat, and after two that were passed over the next answer stands alone. Nothing is added after a canteen answer (the specification’s own example), the approved “Why choose SRU?” answers, fees, complaints, safety, health, closings, or beside a form, a call offer or the name question. On trial on the test site (docs/91); not on `main`. |
| The chat page of pull request 208. | – | Merged into this branch: `docs/117-mobile-chat-layout.md`. |

### Answer corrections of 24 December 2026 (v4.22.0-beta.1)

The owner’s wording, in English, Telugu and Hindi (own script and Roman letters), is in `knowledge_base/standing_answers.json` and `interaction_phrases.json`; `standing.py` decides when it is used. Other languages get the English text through the usual translation step.

| Subject | What Buddy does now | Where |
| --- | --- | --- |
| Admissions | Open for 2027–28. No closing date is given. A course the student already named is not asked again. An opening month from the AI is replaced by this answer. The answer stops when `fact.admissions.status` is withdrawn or runs out on 31 October 2027; record a closing date there when one is announced. | `standing.py`, `answer_check.py`, `verified_facts.json` |
| Online reviews | The concern is taken seriously, no reason is guessed, and one question asks what worries the student. A review about one subject (“the faculty don’t come to class”) is neither defended nor agreed with: Buddy offers what is confirmed about that subject. “Why would they write that?” and “How do I know what is real?” get no guess, only a campus visit and current students. | `standing.py`, `citations.UNSTATED_RULE` |
| Missing information | What is known comes first. The missing point is named, with the office that can confirm it. The sentence “This information needs confirmation” is only an internal marker and is replaced before a reply leaves. | `counsellor_updates.name_missing`, `standing.office` |
| Money worries | Scholarships, special concessions and bank loans, then one question. A known course and known marks are used. “87%” or “yes” goes on to the scholarship check. The rule on mobile numbers before an amount is unchanged. | `agent._support_options`, `fee_access.worries_about_cost`, `open_question.about_support` |
| Bus | No departure, arrival or return time and no fee, in any source or answer. Times written by the AI are removed from bus sentences. The place is asked only when the student asks about the bus. A question about the bus fee no longer asks for a mobile number, because there is no amount to protect. | `standing.py`, `answer_check._without_bus_times`, `verified_facts.json`, handbooks 01, 08 and 09 |

**Passage headings in answers.** The AI sometimes copied a whole heading (“[10. Sports & Recreation Facilities | id: P1ab7]”). Only the bare id was recognised. Every bracket that carries an id, and every numbered heading in brackets, is now removed, also while the answer is still being written. Links stay. `main` has the same fault until this branch is merged.

**Found by asking the real AI 53 questions about these corrections, and fixed**

| Question | Before | Now |
| --- | --- | --- |
| “Has the admission process begun?”, “by which month should I apply?”, “eppudu varaku apply cheyyachu?” | The steps of the process, or “the last date varies by course and seats” | The answers above. The old FAQ entry with the varying last date is out of the search index, and `auto_seed` removes it if it comes back. |
| “Will seats be over soon?” | “Seats fill progressively” | The AI is told never to say how fast seats fill. |
| “How many buses are there?” | The general bus answer | Says that the number is not confirmed, and who can tell. |
| “How will I come daily from Hanamkonda?” | The distance | The bus from that town. “How far is it?” still gives the distance. |
| “How much is it?” right after the bus answer | The whole answer again | Only the point that was asked. |
| “What is the bank account number for the fee?” | The mobile form | The SRAAP fee portal (University FAQ). No account number or UPI ID is given; the Admissions Office has it. |
| “Is there a dress code for MBA?” | A description of the MBA | The dress code. A course is described only when the question is whether it exists. |
| “We can’t pay this much”, then “B.Tech CSE” | The course menu | Goes on with the support: the marks. |
| “I want AI & ML, but my parents are worried about money” | Only “Which programme?” | The support options first, then that question. |
| “Is there a swimming pool? And what does it cost?” right after a bus answer | The bus answer | Not read as a bus question: only a question made of ride words is one. |
| “Is there a bus from Khammam?” | “For any other town, service is unconfirmed” | The confirmed towns, then “I don’t have a confirmed bus from **Khammam** yet” and who can tell. The town is not asked for again. |
| “They open only in May, is that true?” after the admissions answer | The same answer again | A shorter line: open right now, no need to wait. |
| A bus answer | Followed by “What do you like doing after classes?” | Stands on its own. |
| A list whose last item had no confirmed detail | Ended in an empty bullet | The bullet goes with it. |
| The closing date, asked in Hindi | The answer and a call offer | The answer alone, as in English and Telugu. |
| “Too costly for me”, “budget is a problem”, “people say it is a scam”, “is it late to apply” | Not understood as a worry, a review or the admissions status | The answers above. |

**Found by reading 144 more real answers after that, and fixed**

| Question | Before | Now |
| --- | --- | --- |
| “elgibility for agri”, or eligibility, placements and applying in one message | The true minimum was taken out, because the AI named a page with other figures as its source. The rest began with “Meeting this minimum” | The admission rule in the code also backs up a sentence about eligibility. A wrong minimum is still taken out. |
| An answer with a source mark after the full stop | The mark counted for the next sentence, so the wrong one could be taken out | It belongs to the sentence before it. |
| A sentence that pointed at one that was taken out (“the email address above”) | Stayed on its own | Goes with it, also across a line break. |
| “What do I do this week?” | A list that began at 2 after a fee line was taken out | Counts from 1. |
| “delete my data” | Half an answer | Says where to write, in five languages. |
| “What if I use the bus for only one semester?” | The general bus answer | Answered from the university’s own rule for a part of the year. |

Tests: `backend/tests/test_owner_corrections_dec2026.py`.

`why_sru_drafts.json` is byte for byte the approved file (SHA-256 `062711b07033f105f1471b5da9b52812090393301224d089eebc13798f33917f`). `why_sru_approved.json` holds the checksums of the six answers; a damaged file is refused by a test and never shown.

`FEE_CONTACT_POLICY` stays `strict`. (Since 1 Jan 2027 fines are shown without a number: `docs/133-fines-without-number-jan-2027.md`.) The three AI time limits, the model order and the keys are unchanged. The system prompt is version `2026-12-23.3`.

## Where to look in the code

| Area | Files |
| --- | --- |
| Turn order, final check of every reply | `backend/app/sru_agent/agent.py`, `interaction.py`, `suggestion_policy.py`, `card_budget.py` |
| Places, short replies, open question | `places.py`, `campus_facts.py`, `open_question.py`, `followups.py`, `focused_answers.py`, `dialogue.py`, wording in `knowledge_base/place_phrases.json` and `interaction_phrases.json` (five languages) |
| Fee access | `fee_access.py`, `fee_coordinator.py`, `fee_journey.py`, `fee_flow.py`, `frontend/src/utils/phone.ts` |
| Several applicants, corrections, what-if scores | `applicants.py`, `estimates.py`, `frontend/src/utils/messageActions.ts` |
| Why Choose SRU | `why_sru.py`, `knowledge_base/why_sru_approved.json` |
| Calls and staff | `counsellor_updates.py`, `followup_topics.py`, `reviewed.py`, `services/followup_service.py`, `services/reviewed_answer_service.py`, `frontend/src/components/admin/FollowUps.tsx`, `ReviewedAnswers.tsx` |
| Student page | `ChatPage.tsx`, `MessageBubble.tsx`, `ChatLeadForm.tsx`, `CounsellorUpdate.tsx` and their styles |
| Database | migration `p6q7r8s9t012` (adds only), `supabase/full_schema.sql` |

No new library, service or paid resource.

## Test results on this branch

| Check | Command | Result |
| --- | --- | --- |
| Backend | `python -m pytest -q` in `backend` | 5,589 passed, 0 failed, 2 skipped (one handbook copy; one needs `bs4`, which the app does not use). With `CRM_TEST_DATABASE_URL` set, as in CI |
| Browser, server replaced by a fake | `npm run test:e2e` in `frontend` | 220 passed |
| Browser with the real server, PostgreSQL and Redis, stand-in AI | `npm run test:release` | 37 passed: 22 student journeys, 13 on source tracking, 2 on the chat button’s keyboard |
| Page replay of 102 case conversations, 310 turns, 390 px wide | one-off script, not in the repository | No page error, no sideways scroll, no two forms at once, one reply per turn, no amount before a number is saved. Three conversations show a menu with four or six choices, which is intended. |
| Frontend unit checks, types, lint, build | `npm test`, `npx tsc -b`, `npm run lint`, `npm run build` | Clean |

Every transcript of the replay was read. That found five small faults the tests had missed; `tests/test_page_review.py` and `tests/test_callback_offers.py` now cover them.

### Checks that were changed, and why

These tests described the old behaviour. None was removed or skipped.

- Name and phone timing, one receipt, “Not now”: `test_details_by_form_only_dec2026.py`, `test_counsellor_updates.py`, `contact-timing.spec.ts`, `counsellor-update.spec.ts`, `release/journey.spec.ts`
- Three suggestions at most, no filling: `test_suggestion_rotation.py`, `test_study_followups.py`, `audit-regressions.spec.ts`
- Canteen, hostel and food wording: `test_campus_guide_dec2026.py`, `test_v414_campus_life.py`
- Fee wording and steps: `test_public_merit.py`, `test_v411_fee_evaluation_agent.py`, `test_fee_single_source.py`
- Layout and helper checks: `mobile-layout.spec.ts`, `test-audit-fixes.mjs`, and the pinned prompt version in several files

## The 124 cases

“Pass” means the named automatic check passes. It does not replace the review by a person that the specification asks for in the TALK and LANG cases. “Stand-in only” means the answer comes from the AI in real use and was checked here with a scripted reply: routing, memory, buttons and forms are proven, the wording is not. “Live sample” means it was also read once with real Gemini, before the last fixes.

| Case | Priority | What the student or staff does | Named check | Checked on | Needs the AI | Status |
| --- | --- | --- | --- | --- | --- | --- |
| TALK-01 | P1 | Hi, can I check B.Tech CSE eligibility? | `test_acceptance_journeys` TALK 01 a greeting with a question is answered | server, page replay | stand-in only | Pass; a person’s transcript review pending |
| TALK-02 | P1 | Which engineering branches can I choose? / CSE | `test_conversation_journeys` TALK 02 the branch is acknowledged and the choices match the question | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-03 | P0 | CSE | `test_conversation_journeys` TALK 03 the branch moves the scholarship check to the board | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-04 | P0 | CSE | `test_conversation_journeys` TALK 04 the branch answers the recruiter question | server, page replay | live sample | Pass; a person’s transcript review pending |
| TALK-05 | P1 | I enjoy coding but I am unsure about specialising yet. / Can you compare these two in… | `test_acceptance_journeys` TALK 05 a comparison brings nothing beside it | server, page replay | live sample | Pass; a person’s transcript review pending |
| TALK-06 | P1 | Where is SRU? / What clubs can I join? / How big is the campus? / Ignore the optional… | `test_conversation_journeys` TALK 06 NAME 02 the name is asked once and under an answer | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-07 | P0 | My sister Ananya wants ECE. / What would she study in her first year? / Now go back t… | `test_acceptance_journeys` TALK 07 a sister and the student keep their own course | server, page replay | live sample | Pass; a person’s transcript review pending |
| TALK-08 | P0 | I completed Telangana Intermediate MPC with 925/1000 and want to check the B.Tech CSE… | `test_conversation_journeys` TALK 08 only the missing route is asked | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-09 | P0 | Sorry, 895. / What changed? | `test_conversation_journeys` TALK 09 a corrected score replaces the estimate once | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-10 | P0 | Before that, do they serve non-veg in the canteen? / Okay, back to my estimate. | `test_campus_places` TALK 10 a detour keeps the estimate | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-11 | P0 | Not now / Tell me about campus sports. / I only want badminton facilities. | `test_campus_places` TALK 11 the request gets narrower | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-12 | P0 | Show B.Tech CSE tuition. / Why do you need my number? Will someone call me? | `test_conversation_journeys` TALK 12 why the number is explained without a second form | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-13 | P1 | Nenu marks already cheppanu, malli enduku adugutunnav? / MPC | `test_conversation_journeys` TALK 13 LANG 08 told already is answered once in the chosen language | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-14 | P1 | I like CSE but I am scared we cannot afford it. What options do I have? | `test_fee_access` talk14 a cost worry gets support options | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-15 | P1 | How are CSE placements? / I mean the median for CSE. Just the median. | `test_callback_offers` the question for staff makes sense on its own | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-16 | P1 | What is the difference between a job offer and a student placed? / Simpler please. /… | `test_acceptance_journeys` TALK 16 each explanation stands alone | server, page replay | live sample | Pass; a person’s transcript review pending |
| TALK-17 | P0 | Do they serve biryani every Sunday in the canteen? / No call please. Just tell me wha… | `test_acceptance_journeys` TALK 17 a refused call and a goodbye | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-18 | P0 | Do they have biryani at the canteen? / On Sundays? / Request a call / Review the prec… | `test_acceptance_journeys` TALK 18 the request names the place the dish and the day | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-19 | P0 | Tap Explore Campus / Library / What about Sundays? | `test_acceptance_journeys` TALK 19 the campus tile then a place then a day | server, page replay | stand-in only | Pass; a person’s transcript review pending |
| TALK-20 | P1 | Quote the placement message / Which year is that for? | `test_acceptance_journeys` TALK 20 a quoted message is what the question is about | server | live sample | Pass; a person’s transcript review pending |
| TALK-21 | P0 | Choose Continue / Check the outstanding step / Repeat the fixture and choose Not me | `test_acceptance_journeys` TALK 21 another student starts with nothing | server | – | Pass; a person’s transcript review pending |
| TALK-22 | P0 | Is non-veg food available in the canteen? / Tap Why Choose SRU? / What is the price o… | `test_acceptance_journeys` TALK 22 three turns each answer only themselves | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-23 | P1 | What time does it close? / I mean the canteen. | `test_campus_places` TALK 23 it after two places is asked not guessed | server, page replay | – | Pass; a person’s transcript review pending |
| TALK-24 | P0 | Ask a new multi-part question about a campus facility and protected tuition / Decline… | `test_acceptance_journeys` TALK 24 public part now skip simpler and the quote on request | server, page replay | live sample | Pass; a person’s transcript review pending |
| FOOD-01 | P0 | Is non-veg food available in the canteen? | `test_campus_places` FOOD 01 02 non veg in the canteen | server, page replay | – | Pass |
| FOOD-02 | P0 | Does the canteen serve non-veg? | `test_campus_places` FOOD 01 02 non veg in the canteen | server, page replay | – | Pass |
| FOOD-03 | P1 | How is the canteen? | `test_campus_places` FOOD 03 how the canteen is | server, page replay | – | Pass |
| FOOD-04 | P0 | Do they serve biryani every Sunday in the canteen? | `test_campus_places` FOOD 04 a listed dish is not a daily promise | server, page replay | – | Pass |
| FOOD-05 | P0 | What time does the canteen close? | `test_campus_places` FOOD 05 canteen hours are not another places hours | server, page replay | – | Pass |
| FOOD-06 | P0 | What is the price of biryani at the canteen? | `test_campus_places` FOOD 06 GATE 08 a food price is not a fee | server, page replay | – | Pass |
| FOOD-07 | P1 | What time does the Central Cafeteria close? | `test_campus_places` FOOD 07 the cafeteria closing time | server, page replay | – | Pass |
| FOOD-08 | P1 | What time is dinner in the hostel mess? | `test_campus_places` FOOD 08 dinner in the mess | server, page replay | – | Pass |
| FOOD-09 | P1 | Can hostel students order from the canteen at night? | `test_campus_places` FOOD 09 10 who can order at night | server, page replay | – | Pass |
| FOOD-10 | P0 | Can a day scholar get a midnight delivery? | `test_campus_places` FOOD 09 10 who can order at night | server, page replay | – | Pass |
| SCOPE-01 | P1 | Hostel mess timings / What about the canteen? | `test_campus_places` SCOPE 01 the aspect is kept when only the place changes | server, page replay | – | Pass |
| SCOPE-02 | P0 | No hostel, just the canteen menu please. | `test_campus_places` SCOPE 02 the excluded place stays out | server, page replay | – | Pass |
| SCOPE-03 | P0 | I meant the canteen, not the hostel. | `test_campus_places` SCOPE 03 a mixed up place is put right at once | server, page replay | – | Pass |
| SCOPE-04 | P1 | Do you offer non-veg? | `test_campus_places` SCOPE 04 no place named | server, page replay | – | Pass |
| SCOPE-05 | P1 | Where is the badminton court? | `test_campus_places` SCOPE 05 the badminton court | server, page replay | – | Pass |
| SCOPE-06 | P1 | When does the library close? / And the reading hall? | `test_campus_places` SCOPE 06 library and reading hall have their own hours | server, page replay | – | Pass |
| SCOPE-07 | P0 | How many students were placed? | `test_acceptance_journeys` SCOPE 07 offers are not students | server, page replay | stand-in only | Pass |
| SCOPE-08 | P0 | Is 95% the placement rate for CSE this year? | `test_conversation_journeys` SCOPE 08 a headline rate is limited to its own scope | server, page replay | – | Pass |
| SCOPE-09 | P0 | What is the average CSE package? | `test_conversation_journeys` SCOPE 09 a branch average is not borrowed from engineering | server, page replay | – | Pass |
| SCOPE-10 | P1 | How many patents were granted? | `test_conversation_journeys` SCOPE 10 patents granted are not mixed with filed | server, page replay | – | Pass |
| WHY-01 | P0 | Tap Why Choose SRU? | `test_why_sru_protected` the tile shows one approved answer and nothing else | server, page replay | – | Pass |
| WHY-02 | P0 | Why should I join SR University? | `test_why_sru_protected` a typed question takes the same path | server, page replay | – | Pass |
| WHY-03 | P0 | How big is the campus? / Why only SRU? / Where is SRU located? | `test_why_sru_protected` a question before and after keeps the answer clean | server, page replay | – | Pass |
| WHY-04 | P0 | Why SRU? | `test_why_sru_protected` a returning student gets no greeting | server | – | Pass |
| WHY-05 | P0 | SRU ni enduku choose cheyali? / SRU ko kyu choose karna? | `test_why_sru_protected` a typed question takes the same path | server, page replay | – | Pass |
| WHY-06 | P0 | Ask Why SRU? seven times as distinct sends | `test_why_sru_protected` seven questions in a row | server | – | Pass |
| WHY-07 | P0 | Tap the tile / Simulate retry of the same turn / Reload / Reopen conversation | `test_why_sru_protected` a retry a reload and a reopened chat keep the answer | server | – | Pass |
| WHY-08 | P1 | Why SRU for MBA? / Is SRU good? / How is SRU different from another college? | `test_why_sru_protected` a narrower question is not taken over | server, page replay | stand-in only | Pass |
| WHY-09 | P0 | Why choose SRU and what is the CSE fee? | `test_fee_access` WHY 09 the public half is answered and only the fee waits | server, page replay | – | Pass |
| WHY-10 | P0 | Validate approved draft file and renderer in CI | `test_why_sru_protected` damaged wording is refused | server | – | Pass |
| NAME-01 | P1 | Hi / Where is SRU located? | `test_conversation_journeys` NAME 01 a greeting is not an exchange | server, page replay | – | Pass |
| NAME-02 | P1 | Where is SRU located? / How big is the campus? / What clubs are available? | `test_conversation_journeys` TALK 06 NAME 02 the name is asked once and under an answer | server, page replay | – | Pass |
| NAME-03 | P1 | Tap Explore Programmes / Tap Undergraduate / Choose B.Tech CSE | `test_conversation_journeys` NAME 03 real selections count and the branch stays | server, page replay | – | Pass |
| NAME-04 | P0 | Tap Calculate My Scholarship / Choose B.Tech CSE / Skip the optional name if shown | `test_conversation_journeys` NAME 04 the name never replaces the board question | server, page replay | – | Pass |
| NAME-05 | P1 | Save the name Ananya / Ask about the course / Ask a short factual question | `test_conversation_journeys` NAME 05 a saved name is used once not in every reply | server, page replay | live sample | Pass |
| NAME-06 | P0 | Tap Not now on the name invitation / Ask three questions / Reload | `test_conversation_journeys` NAME 06 nothing else is answered until the name is there | server, page replay | – | Pass |
| NAME-07 | P0 | What is the average package? / How much is the fee for CSE? / Tap Not now on mobile form | `test_conversation_journeys` NAME 07 no personal question on the turn that refuses the number | server, page replay | – | Pass |
| NAME-08 | P1 | Repeat the same question / Double tap the same button / Retry after an interrupted send | `test_conversation_journeys` NAME 08 repeats and retries do not count | server, page replay | stand-in only | Pass |
| NAME-09 | P1 | Where is SRU? / How big is the campus? / What is the highest package? | `test_conversation_journeys` NAME 09 a known name is never asked for | server, page replay | – | Pass |
| NAME-10 | P0 | ECE / I am asking for my daughter / Actually I mean EEE | `test_conversation_journeys` NAME 10 a course or a relative is never a name | server, page replay | – | Pass |
| GATE-01 | P0 | What are the B.Tech CSE fees? | `test_fee_access` gate01 only the number with its purpose | server, page replay | – | Pass |
| GATE-02 | P0 | Enter a valid local mobile with contact unchecked / Tap View fee details | `test_fee_access` gate02 resumes once and makes no lead | server, page replay | – | Pass |
| GATE-03 | P0 | Show MBA fees | `test_fee_access` gate03 a saved number is reused for another course | server, page replay | – | Pass |
| GATE-04 | P0 | Ask for CSE fees / Skip / Where can I play badminton? / Tap Resume fee estimate | `test_conversation_journeys` GATE 04 the skipped estimate can be picked up in any words | server, page replay | – | Pass |
| GATE-05 | P0 | Does the canteen serve non-veg food and how much is the B.Tech CSE fee? | `test_fee_access` gate05 the canteen is answered and only the fee waits | server, page replay | – | Pass |
| GATE-06 | P0 | What was the Microsoft internship stipend? | `test_campus_guide_dec2026` mixed questions always keep amounts private | server, page replay | live sample | Pass |
| GATE-07 | P0 | Compare the internship stipend and my tuition | `test_fee_access` gate07 stipend shown tuition held | server, page replay | live sample | Pass |
| GATE-08 | P0 | How much is a coffee at the canteen? / Canteen biryani entha? | `test_campus_places` FOOD 06 GATE 08 a food price is not a fee | server, page replay | – | Pass |
| GATE-09 | P0 | Paste local, 91, +91, 0-prefixed and spaced versions of one synthetic number / Submit… | `test_fee_access` gate09 one number in every format | server | – | Pass |
| GATE-10 | P0 | Opt into admissions contact / Change the number / Submit without selecting the box again | `conversation-continuity.spec.ts` GATE-10 changing the number clears the agreement to be contacted | page test | – | Pass |
| FLOW-01 | P1 | Tap Explore Programmes / Choose UG / Choose Engineering / Choose CSE | `test_conversation_journeys` FLOW 01 programme areas and branches keep text and choices together | server, page replay | – | Pass |
| FLOW-02 | P1 | Tap Placements & Careers / Explore by branch / Choose ECE / Which companies? | `test_conversation_journeys` FLOW 02 the branch of the recruiter question is kept | server, page replay | – | Pass |
| FLOW-03 | P1 | CSE placements / CSE placements / CSE placements / CSE placements | `test_conversation_journeys` FLOW 03 a repeated question never drifts to another subject | server, page replay | – | Pass |
| FLOW-04 | P1 | Tap Special Consideration | `test_fee_access` flow04 special consideration is explained first | server, page replay | – | Pass |
| FLOW-05 | P0 | Tap Calculate My Scholarship / Choose Undergraduate / Choose B.Tech CSE / Choose TSBI… | `test_acceptance_journeys` FLOW 05 every answer is kept and only the result waits | server, page replay | – | Pass |
| FLOW-06 | P0 | Change 925 to 895 / Recalculate / Open complete fee breakdown | `test_acceptance_journeys` FLOW 06 a corrected score reaches the complete breakdown | server, page replay | – | Pass |
| FLOW-07 | P0 | I am in second year and have only first-year marks / Continue assessment | `test_conversation_journeys` FLOW 07 first year marks start a provisional estimate | server, page replay | – | Pass |
| FLOW-08 | P1 | Can I get hostel room details? / What is the fee for a shared room? | `test_conversation_journeys` FLOW 08 room details have no price and the price has its own step | server, page replay | stand-in only | Pass |
| FLOW-09 | P0 | I am asking for my brother now. He scored 810/1000. / Go back to my estimate | `test_conversation_journeys` FLOW 09 a brother has his own score and the student keeps theirs | server, page replay | – | Pass |
| FLOW-10 | P0 | What if I scored 950 instead? / Show my actual result again | `test_conversation_journeys` FLOW 10 a what if never changes the real score | server, page replay | – | Pass |
| LANG-01 | P0 | Canteen lo non veg food unda? | `test_campus_places` LANG 01 02 03 07 the answer is in the students language | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-02 | P1 | క్యాంటీన్‌లో నాన్ వెజ్ ఫుడ్ ఉంటుందా? | `test_campus_places` LANG 01 02 03 07 the answer is in the students language | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-03 | P1 | Canteen mein non veg milta hai? | `test_campus_places` LANG 01 02 03 07 the answer is in the students language | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-04 | P1 | कैंटीन में बिरयानी कितने की है? | `test_campus_places` LANG 04 a price gap in hindi | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-05 | P1 | Please reply in English / Canteen lo non veg unda? | `test_campus_places` LANG 05 a chosen language holds | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-06 | P1 | Does the canteen serve biriyani? / How much? / Every day? | `test_campus_places` LANG 06 follow ups stay on the same dish | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-07 | P1 | cantin lo chicken biriyani untada bro | `test_campus_places` LANG 01 02 03 07 the answer is in the students language | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-08 | P1 | I already told you my marks. Why are you asking again? | `test_conversation_journeys` TALK 13 LANG 08 told already is answered once in the chosen language | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-09 | P1 | What is the average package? / What about the median? | `test_conversation_journeys` LANG 09 the median after an average is its own figure | server, page replay | – | Pass; fluent speaker’s review pending |
| LANG-10 | P1 | Thanks, that answers it. | `test_conversation_journeys` a goodbye ends the conversation | server, page replay | – | Pass; fluent speaker’s review pending |
| CALL-01 | P0 | What is on Sunday’s canteen menu? | `test_callback_offers` the offer names the missing detail and claims nothing | server, page replay | – | Pass |
| CALL-02 | P0 | Decline the callback / Ask another unrelated question / Reload | `test_callback_offers` a declined offer stays away | server, page replay | – | Pass |
| CALL-03 | P0 | Type yes / Inspect the task store | `test_callback_offers` a bare yes only opens the review | server, page replay | – | Pass |
| CALL-04 | P0 | Request a call / Confirm the displayed question and masked number | `test_callback_offers` saved details are confirmed not asked | server | – | Pass |
| CALL-05 | P0 | Request a call / Enter only the missing field / Confirm | `test_callback_offers` only the missing name is asked | server | – | Pass |
| CALL-06 | P0 | Request a call / Enter missing fields / Send / Retry | `test_callback_offers` a database error leaves nothing behind and can be retried | server | – | Pass |
| CALL-07 | P0 | Double tap submit / Drop acknowledgement / Reload / Retry | `test_callback_offers` the same offer twice is one request | server | – | Pass |
| CALL-08 | P0 | Ask a different question / Submit the old offer | `test_callback_offers` an old offer never uses its consent for a new question | server | – | Pass |
| CALL-09 | P0 | Change the saved mobile / Try to send the old offer | `test_callback_offers` a changed number needs a new review even with the same last digits | server | – | Pass |
| CALL-10 | P0 | Please do not call me / Can I still check my fee? | `test_callback_offers` withdrawing stops the call and keeps the fee | server, page replay | – | Pass |
| STAFF-01 | P0 | Request a call about today’s canteen menu / Open the authorised queue | `test_callback_offers` a requested call about the canteen reaches staff complete | server, page replay | – | Pass |
| STAFF-02 | P1 | Ask about hostel mess dinner on a festival / Confirm a callback | `test_callback_offers` a hostel dinner on a festival is a hostel question | server | – | Pass |
| STAFF-03 | P1 | Does the canteen have biryani? / What about Sunday? / Confirm a call | `admin-follow-ups.spec.ts` STAFF-03: a short question shows what came before it and what is not confirmed | page test, page replay | – | Pass |
| STAFF-04 | P0 | Request help with two different unresolved questions under the same lead | `test_callback_offers` two questions are two tasks with their own topics | server | – | Pass |
| STAFF-05 | P0 | Assign / Await university / Record university reply / Mark reached / Resolve | `test_staff_queue_reviewed_answers` the whole life of a request | server | – | Pass |
| STAFF-06 | P1 | Open the same task twice / Reassign in tab one / Submit stale status in tab two | `admin-follow-ups.spec.ts` STAFF-06: an outdated screen saves nothing and shows the latest state | page test | – | Pass |
| STAFF-07 | P0 | Open queue with no authorised staff session / Check public chat payload and logs | `test_callback_offers` the page never gets staff fields | server | – | Pass |
| STAFF-08 | P1 | Create one gap, dismiss it, suppress a second offer, confirm a third, then resolve | `admin-follow-ups.spec.ts` STAFF-08: questions, offers, requests and students reached are four separate numbers | page test | – | Pass |
| STAFF-09 | P1 | Filter by owner, topic, age and status / Correct one mislabelled request | `admin-follow-ups.spec.ts` STAFF-09: filters by topic, age and counsellor are sent, and survive a refresh of the page | page test | – | Pass |
| STAFF-10 | P0 | Record a counsellor note / Review the answer with the source owner / Approve the scop… | `admin-follow-ups.spec.ts` STAFF-10: a private note is not an answer; a reviewed answer needs a source, dates and an approval | page test | – | Pass |
| UX-01 | P0 | Open widget and standalone chat / Open optional name and required mobile steps separa… | `acceptance-ux.spec.ts` UX-01: the name and the number are separate, reachable steps at name}) | page test | – | Pass |
| UX-02 | P1 | Use Tab, Shift+Tab and Enter / Check zoom and both themes | `acceptance-ux.spec.ts` UX-02: the fee step works with the keyboard alone and nothing traps the focus | page test | – | Pass in the light theme; no full dark theme exists |
| UX-03 | P0 | Open a protected answer in a narrow widget / Scroll / Reload / Reopen from history | `conversation-continuity.spec.ts` UX-03 approved answer 1 to 6 is shown whole and alone, also after a reload | page test | – | Pass |
| UX-04 | P0 | Ask for a public fact plus a protected fee / Inspect every streamed event then reload | `test_acceptance_journeys` UX 04 a held price is nowhere in the chat | server, page replay | – | Pass |
| UX-05 | P0 | Ask whether the canteen serves non-veg / Expire the canteen fact / Ask again from a n… | `test_acceptance_journeys` UX 05 an expired fact is unknown on every route | server | – | Pass |
| UX-06 | P0 | Ask a difficult question twice while the model is unavailable / Recover provider / Retry | `test_acceptance_journeys` UX 06 a busy reply is calm and the retry answers once | server, page replay | stand-in only | Pass |
| UX-07 | P0 | Tap an option / Reload during a slow response / Retry once / Reopen the conversation | `test_fee_access` the open form is still there after a reload | server | – | Pass |
| UX-08 | P1 | Open the admin queue on mobile and desktop / Load long multilingual questions / Simul… | `admin-follow-ups.spec.ts` UX-08: long questions fit and a failed server keeps the list, filters and typed note at ${width}px | page test | – | Pass |
| UX-09 | P1 | Run the same question through a typed message, Quick Start, saved history and a valid… | `test_acceptance_journeys` UX 09 one question has one answer on every route | server | – | Pass |
| UX-10 | P1 | Compare the same synthetic journeys before and after / Review previously unseen parap… | See Measurements | measurement | – | Measured; human ratings pending |

## Measurements

80 synthetic conversations, 273 turns, played on `main` and on this branch with a stand-in AI that answers at once or is always down. The times are the application’s own, without AI or network. The turns come from the acceptance cases, so they favour questions that need no AI. Real traffic will use it more often.

| | AI available: before | AI available: after | AI down: before | AI down: after |
| --- | ---: | ---: | ---: | ---: |
| First visible text, median | 26 ms | 15 ms | 26 ms | 19 ms |
| Full reply, median | 26 ms | 15 ms | 26 ms | 20 ms |
| Full reply, 95% within | 104 ms | 94 ms | 87 ms | 98 ms |
| AI calls per turn | 0.34 | 0.10 | 1.02 | 0.29 |
| Busy replies | 0 | 0 | 93 (34%) | 20 (7%) |
| Name question shown | 47 | 17 | 47 | 13 |
| Mobile form shown | 26 | 18 | 26 | 18 |
| Call offers | 8 | 26 | 8 | 26 |
| Call offers with no stated gap or request | 6 | 0 | 6 | 0 |
| Video nobody asked for | 17 | 4 | 9 | 0 |
| Suggestions per turn | 0.60 | 0.58 | 1.92 | 0.67 |

A difference of about 10 ms between runs is noise. Call offers rise because many cases ask for something SR University has not confirmed. Each offer now names that gap, and one refusal stops the next ones. Human ratings: **pending**.

### Real AI

54 turns with a Gemini key, before the last fixes. The run stopped when Google answered 429 (quota used up), and no further calls were made.

| | Turns | Median | 95% within |
| --- | ---: | ---: | ---: |
| No AI needed | 16 | 0.1 s | |
| Answered by the AI | 34 | 6.8 s | 16.3 s |
| AI failed, “Try again” shown | 4 | 13.5 s | 25.4 s |

`gemini-3.6-flash` answered 0 of 15 calls (overloaded or too slow); `gemini-3.5-flash-lite` did the work. The production log of the same week shows much faster turns, so these times describe that key on that day. It is not known whether the key shares production’s quota.

Read in those answers: “Say the first part more simply” drifted to an accreditation answer. This was fixed and then answered correctly. “I am in second year and have only first-year marks” was read as a university student. This now starts a provisional estimate without the AI. A laundry answer was right and added facts nobody asked for. That comes from the smaller model and is not fixed. The laptop and Telugu questions were not repeated live after the fixes.

### 517 student questions with the real model (23 Dec 2026)

`evals/student_questions.py` ran on GitHub in four parts with the testing key, against the version before the fixes below. All 517 questions got an answer: 369 from Gemini (half within about 2 s, 95% within about 4.5 s), the other 148 without it. Every answer was read. No answer was empty, no page error or internal text was shown, and the gym and the sports were placed correctly. The one flag of the automatic check (“sports place”) was a false alarm and that check is corrected.

Faults found by reading, with what Buddy does now (`tests/test_answer_faults.py`):

| Fault in the real answers | Now |
| --- | --- |
| A correct answer ended with “SR University hasn’t confirmed …” or lost its layout, because one sentence of it could not be matched to its source (about 30 answers) | Only the unsupported sentence goes. The gap is named only when the student asked about it. |
| A bare “How much?” or “per year or semester?” lost its subject, or a year or a score was taken for a price | It keeps the subject of the last question. Numbers with their own meaning are left alone. |
| A wrong total from the model became “hasn’t confirmed that amount” although the fee was calculated in the same turn | The calculator’s own figure takes its place. |
| “Is there a weekend MBA?” got “Yes, SRU offers MBA” | The listed programme, and that the weekend, online or part-time form isn’t confirmed. |
| “From Hanamkonda?” after a bus question got the distance | The bus for that town. A town that is not on the listed routes is said to be unconfirmed. |
| “Which biryani?” got “Yes. …” | “It’s Hyderabadi chicken dum biryani.” |
| “I’ll use None%” after marks given without a board | The marks as given. |
| “…”, “ok” after “What else would you like to know?” brought facts nobody asked for | One short line. |
| “You already said that” got “Sorry, I missed your point” | Buddy owns the repetition. |
| “Do you share my number?” got a promise about third parties that no source makes | Who can see the number, and where to have it removed. |
| A worry about cost got the mobile number form | The kinds of support, without amounts. |
| “Is SRU number one in India?” opened with what SRU is not | The verified ranks first, then plainly that it is not first overall. |
| Telugu in English letters taken for Tamil or English | More everyday words, and words with case endings. |
| Rules that no source states (an entrance exam, a pet ban) described from how colleges usually work | The model is told, beside the passages of each question, to call such a thing unconfirmed. This is an instruction and not a guarantee. |

### The same faults asked again (24 Dec 2026)

144 of the questions were asked again on the corrected version: all answered, 101 by Gemini (half within 2.0 s, 95% within 4.2 s). The faults above were gone. Reading the answers showed further ones, corrected after that run:

| Fault in the real answers | Now |
| --- | --- |
| After the name was given, “How much?” about the canteen biryani got the mobile number form | The turn that only gives a name does not end the subject. |
| “How is the scholarship decided?” asked for a mobile number | What it is decided on, without amounts. Amounts still need the number. |
| A long introduction with marks and a worry about cost got the mobile number form | The model answers the whole message. Amounts stay locked. |
| “Does it come to Kazipet station?” after a bus question was not read as a bus question | The bus for that town. |
| “What are the bus timings and the bus fee?” asked for the mobile number (seen live after the release, 24 Dec) | The bus answer, and no number. The transport department names the charge, so there is nothing to unlock. A hostel or course fee in the same message still waits for the number. |
| A numbered list lost a step and counted 1, 2, 4; an empty note stayed behind | The list counts on and the empty note goes. |
| “This information needs confirmation” did not say which information | The missing detail is named. Under a complete answer to one question it is left out. |
| “What is IEP?” and “Are internships compulsory?” after placement questions were answered from the placement page | The question itself is searched too. |
| The months of a semester given as the date admissions open; guesses about why online reviews are bad | The model is told not to. It still did both in the next run, so the answer is now also checked: a month for admissions stays only when a source gives it, and a guess about reviews is replaced by “I haven’t read those reviews, so I can’t say what is behind them.” |

The same 144 questions were asked again on 24 December 2026 (GitHub run 51495960804): 144 answers, 98 of them by Gemini, half within 2.1 s and 95% within 5.2 s. Reading every answer found these faults:

| Fault | Now |
| --- | --- |
| “When do admissions start?” → “This information needs confirmation” without saying which | “SR University hasn’t confirmed when admissions start.” The same for questions with where, which, what and how many. |
| The same line under an answer to a statement (“He also wrote EAMCET”) | Left out: nothing was asked. |
| “Can I get any help with money?” → “Which programme should I check?” | Answered with the scholarship and loan choices. |
| The bus answer spoke of “the transport section” of Buddy’s own notes | It says that SR University gives two times, 5:00 PM and 5:40 PM, and that the transport office confirms it. |

### The chat button and the keyboard (23 Dec 2026)

Found while the source-tracking journeys ran on a busy computer. The button gave the chat the keyboard 50 ms after the press, while the chat was still loading. In 9 of 96 openings the student then saw the cursor in the box and the letters went to the website behind. The button now waits until the chat reports that it is ready, and it leaves the keyboard alone when the student is typing elsewhere on the page. Same 96 openings afterwards: 0 lost. `frontend/e2e/release/widget-keyboard.spec.ts` fails on the old button.

## Before and after

Replies recorded from the server of each version. In these examples the AI is down, which shows most clearly what each version can do by itself.

| Student | Before | After |
| --- | --- | --- |
| Calculate my scholarship → CSE | “Before we check your academic details, how should I address you?” with a name form | “Which education board did you study under?” with the boards |
| (in an estimate) Before that, do they serve non-veg in the canteen? | “I’m a little busy right now…” and four fee buttons | “Yes. The SRU canteen serves non-veg food, including Hyderabadi chicken dum biryani.” |
| Okay, back to my estimate. | “I’m a little busy right now…” | “Back to your B.Tech CSE estimate.” and the step that was open |
| What is the price of biryani at the canteen? | “Please enter your 10-digit mobile number…” | “SR University hasn’t confirmed the current price of biryani at the canteen.” with no call offer |
| Not now → Tell me about campus sports → I only want badminton facilities. | Busy reply and fee buttons | “The badminton court is beside Block 3.” |
| I completed Telangana Intermediate MPC with 925/1000… | Mobile form at once | “I’ve got your MPC score as 925 out of 1,000. Which admission route…?” |
| Why should I choose SR University? | Approved answer plus a video card | The approved answer alone (since 25 Dec 2026 with SRU's campus tour video, docs/115) |

## What is not solved

- The TALK transcripts, the Telugu and Hindi wording and the human ratings still need people. All Telugu and Hindi lines were written without a fluent speaker.
- With the AI down, questions that need judgement still get “Try again”: comparing CSE with AI & ML, choosing a club, “What would she study in her first year?”.
- The free Gemini quota can run out during a busy event. Buddy then answers only what it knows by itself.
- Long AI answers can be cut by the 22 second limit. The smaller model sometimes adds facts nobody asked for.
- A video card can appear under an answer about clubs or coding.
- The agreement line in the contact form is English in every language.
- The page receives the student’s own full mobile number in `done.profile`, as before.
- “Don’t call me before 5 pm” is not understood without the AI. It is not stored as a call time.
- There is no dark theme. The chat is always light, also on a device set to dark. A few cards carry dark styles that nothing switches on. UX-02 was checked with them forced on, and the text stays readable.

## Decisions for SR University

1. When the AI is unavailable, the current rule (since v4.17.0) is an honest “Try again” and never a keyword answer. The specification also asks for a “scoped verified answer if possible”. Buddy now does that for the subjects it can answer without the AI. Should more subjects be added?
2. Is the free Gemini quota enough for a public demonstration, and should the smaller model be tried first?
3. The approved drafts say 8,900+ publications; other records say 9,300+. Which is right? The drafts were not touched.
4. Canteen opening hours, prices, full menu and days; hostel laundry cost; whether a laptop is required.
5. Who approves reviewed answers, and how quickly will staff call back? Buddy promises no time.

## Rollout

Merging to `main` deploys the server and runs the migration, so it needs the owner’s approval.

1. A person reads the TALK transcripts; a fluent speaker reads the Telugu and Hindi lines.
2. Open a pull request. CI runs the backend, browser and release suites.
3. Merge at a quiet hour. The server runs the migration first. It only adds columns and tables, so the old version keeps working on it.
4. Check on the live page: canteen question, Why Choose tile, CSE fee up to the number form, “Not now”. Create a real call request only with the owner’s agreement.
5. Watch the share of busy replies, reply times and the follow-up queue for a day.

## Rollback

Versions, steps and what was checked: `docs/91-several-instances-and-capacity-dec-2026.md`, “Rollback of the live site”. **Leave the migrations in place:** the previous versions work with them, and removing them would delete the staff history and reviewed answers. No setting, key, commit or student record has to be changed back.

## Also in this branch

- `fix/honest-unverified-wording` (“SR University hasn’t confirmed …” instead of “awaiting confirmation”) is merged into this branch and not yet into `main`.
- Small colour changes to buttons and labels for readable contrast.
