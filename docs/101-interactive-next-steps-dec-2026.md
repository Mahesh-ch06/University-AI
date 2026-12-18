# 101. Interactive replies and next steps: the plan, Phase 1 and Phase 2 (15 Dec 2026)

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
