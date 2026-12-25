# 101. Interactive replies and next steps: the plan, Phases 1-3 (15 Dec 2026)

On 15 December 2026 the owner reported that after an informational answer ("Tell me about agriculture") there was no
way forward: no question and no buttons. They asked for a next-step question with a few buttons after informational
answers ("not for each and everything"), clubs and events answers that build curiosity, warmer replies, a widget-only
UI pass in SRU colours, and admin page work. They approved the plan below with one condition: **do not hard-code
replies to their examples** ("I came from your ad", "I want to join", "you have good knowledge"). The model must
understand what the student says; fixed text is only the fallback when the model is unavailable.

## The plan (one pull request per phase)

| Phase | What | Where |
| --- | --- | --- |
| 1 | A next-step question with 2-4 buttons after every informational answer; none after greetings, thanks, goodbye, abuse, a completed action or a form step. A programme overview also offers joining. | prompt, `response_builder`, `postprocess`, `dialogue`, admin switch |
| 2 | Warm, specific acknowledgement of whatever the student shares (name, plans, how they found SRU, praise, curiosity), as a general model rule. Within AGENTS.md rule 22: no hype, no nicknames, no mirroring abuse. | prompt, small-talk instructions |
| 3 | Clubs, events, fests, sports and campus answers that highlight 3-4 items fitting the student's interest, then invite them to discover the rest on campus, with buttons. Facts only from handbook 19 and the verified facts. | campus life answers |
| 4 | Widget only (`html[data-surface="widget"]`): SRU blue #194F90 primary and SRU red #D82020 for main actions; alignment at 360/390/430 px and laptop; one table style; informational cards replaced by text and tables (forms, fee cards, programme buttons, videos and event photos stay). | `frontend/src/styles/official-widget.css`, `Cards.tsx` |
| 5 | Admin page: overview funnel and top/unanswered questions; leads pipeline, filters, search, CSV export, notes; chat search and filters; settings for next steps and featured clubs; knowledge-base index status; media and feedback tidy-up. | `frontend/src/components/admin/*`, admin API |
| 6 | Understanding check on the real model (English, Telugu, Hindi), full suites, widget screenshots, docs. The backend is deployed only when the owner says. | `evals/`, tests |

## Phase 1: what changed

### Why there were no buttons

1. The prompt said "one short question only if you can't answer without it" and the answer layout said to close with
   a question "only when the student must choose". The model mostly ended without a question.
2. The default button mode, `questions_only`, shows buttons only under a reply that asks something.
3. When the model did close with options ("Would you like to know about timings, membership or e-resources?"),
   `postprocess.strip_trailing_filler_question` removed it as an "A or B?" question.
4. The library and campus answers lost every button in `suggestion_policy` because the topic's chips (tour, visit,
   sports, hostel) share no subject with the answer.

### What it does now

- **Prompt 2026-12-15.2** (`backend/app/sru_agent/prompt.py`, `backend/prompts/answer_layout.md` v2): every
  informational answer ends with ONE short next-step question naming 2-3 options for this topic ("…: eligibility,
  fees or placements?"); none when the student is ending the chat or a form is waiting; never "Would you like to know
  more?". A general warmth rule: when the student shares something, first acknowledge it in one genuine sentence that
  fits what they said. No reply text for any example is written into the prompt (a test checks this).
- **Admin setting `suggestion_chips`** has a new default, `next_steps` (Admin → Agent → "Next steps (recommended)").
  - The closing question's options become the buttons (`suggestion_policy.options_from_question`, now without a
    leading "our"/"your"/"the").
  - The question is no longer stripped in this mode.
  - If the model ends without a question, an informational answer (18+ words) still keeps up to three of the topic's
    next steps, already checked against the chat by `suggestion_policy`.
  - A short reply ("You're welcome!", "Goodbye") gets none.
  - `questions_only` and `always` behave as before.
- **Programme overview** (`dialogue._ask_aspect`): "What would you like to explore about B.Sc Agriculture next:
  eligibility, fees, curriculum, placements, or how to join?" with the buttons Eligibility, Fees, Placements and
  "I'm interested in joining". Saying you want to join right after an overview (tapped or typed, in any wording the
  join reader understands) keeps that programme and goes to the admission questions (eligibility, process, fees)
  instead of asking "which programme?" again.
- **Source tags**: the model sometimes copied a fact's status into the brackets ("[fact.campus.life | verified]").
  `citations.strip_markers` now removes those too.

### Checked on the real model (local, synthetic student)

| Question | Before | After |
| --- | --- | --- |
| Tell me about agriculture at SRU | facts, question, no join option | facts, "…or how to join?", 4 buttons incl. "I'm interested in joining" |
| What is the library like? | no question, no buttons | closing question with 3 options, 3 matching buttons |
| hostel facilities | no buttons | 2-3 hostel next steps |
| Is the campus good? | fact tags shown to the student | no tags; tour, sports, hostel buttons |
| Thanks, that's all | none | none |

### After deploying

Production may have `questions_only` saved explicitly from the earlier admin switch. After the backend deploy, open
Admin → Agent and choose "Next steps (recommended)".

### Tests

`backend/tests/test_interactive_next_steps_dec2026.py` (setting, buttons per mode, short replies, prompt rules, no
scripted replies, joining after an overview, kept options question, option button wording, fact status tags).
PROMPT_VERSION pins updated in four test files.

## Phase 2: warm, professional replies (no scripted text)

The owner's examples ("I came from your ad", "you have good knowledge, I'm impressed", "I'm just curious") are
examples, not cases to hard-code: students say these things in many ways. So there is no reply text for any of them.

- **One general rule in the prompt (2026-12-15.3):** when the student shares something (name, plans, how they found
  SRU, praise, curiosity), first acknowledge it in one genuine sentence that fits what they said, with no unsourced
  claims (AGENTS.md rule 22 still applies: no "premier", no hype, no nicknames).
- **Name:** the model brief now asks it to thank the student for sharing their name and greet them by first name
  once. The fallback (model unavailable) reads "Thank you, {name}, nice to meet you. …".
- **No buttons under the name question.** "May I know your name?" showed "Yes" / "No" buttons, which can't answer
  it. A question that asks for a detail the student types (name, number, marks, board…) is no longer treated as a
  yes/no question, and the name question shows no buttons.
- **Joining (deterministic steps):** "I want to join" now says "That's great! I'd be glad to guide you through
  joining, step by step. Which programme or course…", and the eligibility check opens with "…with a few quick
  questions about your studies."

Checked on the real model (synthetic student, no leads created):

| Student says | Reply (short) |
| --- | --- |
| hi | welcome + name question, no buttons |
| My name is Kiran | "Thank you, Kiran, nice to meet you. …" |
| you explain really well, I'm impressed | "Glad to hear that, Kiran! 🙂" + next-step question and buttons |
| I saw your Instagram post and wanted to know more | acknowledges the post, one verified fact (placements), programme buttons |
| my cousin studies here and told me to check it out | acknowledges the cousin's recommendation, programme options |
| I want to join → B.Tech → CSE | warm joining steps, programme then branch then goal |

Tests: `backend/tests/test_warm_replies_dec2026.py`; the joining text pin in `test_conversation_logic_audit.py`.

## Phase 3: clubs, events and campus answers that build curiosity

The owner asked that a clubs answer not dump all the clubs: highlight 3 or 4, then invite the student to discover the
rest when they join. Again, nothing is scripted to their examples: the highlights depend on what the student says and
studies, and the model writes the reply from the verified club list.

- **Clubs, general question** ("what clubs are there?"): "SR University has **39 student clubs**. A few you might
  enjoy:" + 4 clubs + "…and 35 more across tech, culture, sports and business, for you to discover when you join. See
  you on campus soon!", then one question with buttons (the student's group first, then "All 39 clubs").
- **Which 4 clubs:** the student's programme decides (computing → Google Developers, AI & ML, Hackathon, Sangeetam;
  business → Startup & Innovation, Finance, Marketing, Dance; design/arts → Designing and Branding, Photopedia,
  Drama, Startup & Innovation). With no programme, the admin's **featured clubs** (new setting `featured_clubs`, up
  to 6 names from the official list; unknown names are ignored), else Google Developers, AI & ML, Startup &
  Innovation, Sangeetam. A Phase 5 admin screen will set it; until then it is set through the chat-settings API.
- **Clubs the student names or likes** ("I like coding and startups, what clubs are there?"): each matching club
  (Coding Club, Startup & Innovation Club) with its description, the invitation, and "Would you like to see all 39
  clubs?" A "yes" opens the full list.
- **Understanding fix (general):** what a student says they like or are into ("I like…", "I love…", "I'm into…", "my
  hobby is…") is now context for their question, not a separate question. Before, "I like coding and startups, what
  clubs are there?" was split into three "questions" and answered with general reasons to choose SRU.
- **Full list on request** ("all clubs", "list of all 39 clubs") and a single club, a group or a club that isn't on the
  official list (for example chess) answer as before.
- **Events:** the top 4 highlights, "…plus {3 more} and more, all yours to enjoy when you join. See you on campus
  soon!", then "Which event would you like to know more about?" with the event photo cards.
- **The count is 39** (the official figure). The verified list names 38 clubs, so the answer never counts the list.
- **With the model on** (admin "AI answers"), the model writes from the full verified club list and is told to
  highlight the same clubs as above (so the programme fit and the admin's featured clubs still hold), then invite the
  student; the answer check still rejects unverified numbers, and the fixed text above is the fallback.

Checked on the real model with AI answers on (synthetic student, no leads created):

| Student says | Reply (short) |
| --- | --- |
| what clubs are there? | 39 clubs; Google Developers, AI & ML, Startup & Innovation, Sangeetam; "see you on campus soon"; buttons |
| I love music and photography. Which clubs can I join? | Sangeetam and Photopedia, the invitation, "Would you like to see all 39 clubs?" |
| Tell me about BBA → what clubs can I join? | Startup & Innovation, Finance, Marketing, Dance; Business clubs button first |
| I like coding and startups, what clubs are there? | Coding Club and Startup & Innovation Club (before: general reasons to choose SRU) |
| what events happen at SRU | 50+ events, 4 highlights with dates, the invitation, event photo cards |
| is there a dance club → yes | the Dance Club, then the full list of 39 |

Tests: `backend/tests/test_curious_campus_dec2026.py` (teaser, programme fit, featured clubs, full list, named and
liked clubs, stated interests as context, events, campus overview, the "yes" after a club answer).


## Phase 6: understand what the student asks (16 Dec 2026)

The owner's brief: "Understand whatever the user asks and answer it properly, not blindly; it should feel like
talking with a person, not an AI." A real-model check with a synthetic student found where SRU Buddy missed the
meaning. Each fix is a general rule about how students ask, not a reply written for one example message.

| What went wrong | Why | Fix (general rule) |
| --- | --- | --- |
| "क्या यहाँ म्यूजिक क्लब है?" got a general answer in Roman Hindi with no club named | the campus-life answers read only English words | the campus-life routing now reads the student's words plus their English gloss (`lingo/normalize.understood`); new gloss concepts: clubs, music, dance, sports and events in 10+ Indian scripts and common Roman spellings |
| "what do students even do for fun there" went to search and got "over 30 clubs" and a "couldn't verify" note | only a few phrasings counted as campus-life questions | other ways of asking count too: for fun, free or spare time, weekends, evenings, outside or apart from class. Career questions ("what can I do after B.Tech?") and fee questions do not |
| "I love dancing, is there anything for me?" got a guess | a hobby counted only with the word "club" | a hobby the student shares and asks about ("I love…", "I'm into…", "my hobby is…") is about its club, unless they mean a course, branch or career |
| "I came across SRU on YouTube, what's special about it?" got the virtual-tour text | the word "YouTube" alone meant "show videos" | where the student found SRU (on YouTube, from an ad, through Google…) is context, not a request; the rest of the message is the question. "Show me campus videos" still gets the videos |
| "Is there a dance club?" listed other clubs flatly | fixed text | "You can also enjoy the other culture & creativity clubs, like …, and discover the rest of the 39 clubs when you join. See you on campus soon!" |
| "My elder brother finished here last year…" got only an acknowledgement | the prompt said to acknowledge, nothing more | prompt 2026-12-16.1: acknowledge what the student shares in one genuine sentence; if they asked nothing, ask ONE question about their plans |
| Clubs or campus answers in Telugu or Hindi came back in English | with **AI answers** off, fixed texts are sent as they are | **AI answers is now on by default**: the verified text is worded for the student's message and language; with the model unavailable or rate-limited, the fixed text is the fallback |

**After deploying:** check Admin → 🤖 Agent → **Answers written by the AI**. A value saved earlier in the admin panel
overrides the new default, so if it shows Off, switch it On. It adds one Gemini call to answers that were fixed text
before (clubs, campus life, tours and similar).

Tests: `backend/tests/test_understand_students_dec2026.py` (gloss in Hindi, Telugu, Tamil and Kannada; other
phrasings; hobbies vs courses; the source of discovery vs a video request; the single-club invitation; the default; the
prompt rule).


## Placement poster, video suggestions and the welcome back (16 Dec 2026)

The owner's brief: "For placements keep the poster (three consecutive years); visual is more important than the
text. Give the poster and the placement videos. Improve where videos should and should not be suggested. Whenever
the student comes again, greet them."

### The placement poster and its videos

* Every placement answer shows the **placement poster** (`placement_highlights`: the three-year highest-package
  poster; in the widget with three headline figures and the "Most offers by company" table under it, docs/102)
  **and one card of official placement videos** beside it, poster first. This is the
  only reply that keeps two information cards (`sru_agent/card_budget.py`); every other reply still keeps one.
* The poster shows **once per conversation**, whichever route answered (the placements fast path, the "what would
  you like to know about placements?" question, the keyword cards): `card_service.placement_poster_once`.
* A general placement question leads with the topic's **featured** video (`"featured": true` in
  `app/data/university_videos.json`; for placements "Highlights of the Past Three Years", the same story as the
  poster; for the campus "SRU Campus Life | 1st Year Student Experience"), then one more at random. A named question ("PayPal 34.4 LPA") gets the videos that name it.

### When videos are suggested, and when not

| The student asks | Videos |
| --- | --- |
| a general topic question ("how are placements?", "how is hostel life?", "tell me about the fests") | yes, once per topic per chat |
| a yes/no question about placements, rankings, the founder or SRU itself ("Is placement good?", "Is SRU good?") | yes: these are topics of their own |
| "why should I choose SR University?" (one of the six approved answers) | the campus tour video, every time (25 Dec 2026, docs/115) |
| "tell me about SRU", "why this university?", "what makes SRU different?" | the campus tour video |
| "is SRU good?", "should I join SRU?", "would you recommend SRU?" | the campus tour video, then a testimonial (what students and parents say) |
| "how is the campus?", "campus tour", "what is student life like?", "first-year experience" | the campus tour video, then another campus video |
| numbers that are part of a placement question ("highest package in 2025", "placement percentage", "51 LPA") | yes: the numbers are the topic |
| the student's own marks or rank ("I got 85%, will I get placed?", "my rank is 5000") | no |
| fees, applications, callbacks, locations | no |
| "show me hostel videos" | the asked-for videos come first, before a hostel card added on keywords |

### Welcome back

* The first reply after a break of **30 minutes or more** (`RECOVERY_RESUME_AFTER_MINUTES`, the same break after
  which the page offers to continue or start fresh) opens with **"Welcome back, {first name}!"**, once. It applies to
  every route (`agent._WelcomeBack` in `run_agent`): the start of the reply is held back for a fraction of a second,
  so a reply that already greets is not greeted twice, and the saved text matches what was shown.
* Only for a student whose name is known and may be used (not after "Start afresh", never a placeholder name).
  In another language the model is told the student is back and welcomes them in that language.
* The model is told in CONVERSATION STATE that the student is back and how long they were away ("a few hours",
  "3 days"); in English the app writes the welcome, so the model does not greet again.
* When the page shows its own welcome-back panel ("Hey Kiran! Welcome back. Continue or start fresh?"), the reply
  that follows does not repeat it: fetching the recovery context counts as the greeting.
* `last_active_at` (epoch seconds, profile key, already in `DURABLE_KEYS`) is written at the end of a turn by
  `memory.touch_active`, at most once every 5 minutes and only for a named student. The model never sees it
  (`_HIDDEN_PROFILE_KEYS`, and the `remember_student_details` result).

Tests: `backend/tests/test_videos_poster_welcome_dec2026.py`.
