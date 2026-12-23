# 68 — Agentic relevance: chips, videos, scope and understanding the student (4 Dec 2026)

Request: make SRU Buddy behave like an agent that understands the student instead of a chatbot that pushes admissions.
Use the existing knowledge, tools and flows, add no new information, and prove every improvement with numbers.

## Root causes (audit)
| What the student saw | Root cause |
| --- | --- |
| "Apply for B.Tech CSE", "Talk to a counsellor", "Check my scholarship" under a hostel, library or club question, and under "Hi" | The chip tables in `followups.py` and the flows offer admissions next steps for most topics, and **nothing checked a chip against the conversation** before it was sent. |
| The same chips again on the next turn; chips for what the answer had just said | No memory of chips already shown, and no comparison with the answer. |
| Agriculture videos for "what research labs are there?"; hostel videos again on every hostel follow-up | Two video pickers. The keyword picker in `generate_cards` had no per-chat memory and matched rare words across topics ("labs", "research"). `topic_videos` also accepted another topic's video that shared a word. |
| A video under "show me the fee structure" or "anything else?" | `is_explicit_video_query` used substring cues ("show me", "yt" inside "anything"). |
| A video under a yes / no question ("Is there a gym?") | Topic videos were attached to any informational question. |
| Answers that end with an apply / scholarship / counsellor offer whatever was asked | The system prompt, the small-talk briefs and the persona guides told the model to steer every turn towards admission, and the scope line said SRU Buddy only helps with admissions. |
| "Tell me about the MBA programme" got Apply / WhatsApp cards | A short message naming a programme was treated as the student **choosing** it (target capture), even when it was a question. |
| "hostel lo AC rooms unnaya?" answered in English | English nouns (hostel, AC, rooms) diluted the Telugu word ratio. |
| Telugu greeting answered in English | The small-talk path (`_model_words`) did not pass the reply language to the prompt. |

## What changed
* **One chip check for every reply** (`backend/app/sru_agent/suggestion_policy.py`). `agent.run_agent` now wraps the
  turn (`_run_turn`) and passes every final `done` event through `_checked_chips`, so the fast paths, flows and model
  answers all go through the same check. A chip is kept only when all of these hold:
  * It is about this turn. It shares a subject with the message or the answer (with synonyms: mess, food and menu
    count as one subject), or the answer ends with an open invitation and the chip is not an admissions action.
    In a hostel conversation, rooms, mess, in-time rules and safety are one subject. Under a broad campus question
    ("How big is the campus?"), the facilities (sports, hostels, labs, a tour) are on topic.
  * It is not already shown in this chat. The shown chips are kept in conversation state as `chips_shown`, the
    last 20.
  * It does not repeat what the student just typed.
  * It does not ask for what the answer already said. That applies only to a chip about what the student asked,
    with all its subject words in the answer. A chip naming an item the answer lists for the student to pick ("Which
    branch would you like to explore?"), a side topic the answer mentions in passing (SRiX under a placements
    answer), or a choice the closing question offers is a next step.
  * It is not an admissions action (apply, counsellor or callback, a visit, "calculate my scholarship", a
    concession, "my fee") unless one of these holds: the student is on an admissions topic now (applying, fees,
    eligibility, marks, rank, seats, a visit), the reply itself offers it, an admissions step is open (the fee
    check), or the reply carries a fee or scholarship card. A question about a programme may get its fee,
    scholarships and eligibility; applying waits for the student. "None of these apply" is not an application.
  * At most 3 chips (4 before 23 Dec 2026, docs/116), and none is fine. An empty row is never filled up.

  When the answer ends by offering choices ("…: programmes, campus life or placements?"), those choices become the
  chips. Answer options (boards, programmes, Yes / No) keep the light check: an unasked "Apply now" is still dropped.
  The admin setting (`questions_only` / `always`) still applies after the check. The busy reply (model unreachable)
  has one button, **Try again**.
* **Videos** (`video_service.py`, `flow_helpers._with_topic_videos`, `agent.py`):
  * The keyword video picker runs only for an explicit request. Explicit cues are matched as whole words: videos,
    YouTube, campus or hostel tour, "show me the labs".
  * Topic videos come only from the question's own topic category.
  * Every video card goes through the per-chat memory: no video and no video topic is shown twice, unless the student
    asks for videos.
  * A yes / no question gets no new video.
* **Scope and prompt** (`prompt.py`, version `2026-12-04.2`):
  * SRU Buddy is the companion for the whole university: admissions, campus, academics, exams, library, clubs,
    research and contacts.
  * New "UNDERSTAND FIRST" guidance.
  * The admissions closer applies only on admission intent. Answers end with the answer or one question that moves
    the same topic forward.
  * Persona guides no longer pitch admissions to current students or parents.
  * Small-talk briefs carry the conversation forward instead of nudging towards applying.
* **Understanding the student**:
  * A question about a programme is not target capture (`_PROGRAMME_QUESTION_RE`). Since the Dec 2026 widget
    check, a bare programme name is not either unless the student said they want to join (docs/83).
  * More current-student phrasings are recognised: "I'm a 2nd year", "my mid exams", "my class coordinator".
  * Neutral English nouns no longer hide romanized Telugu.
  * The small-talk path is told the reply language.

No new knowledge, tools, model calls or dependencies. The model calls per scenario run are the same before and
after (44).

## Measurement
`evals/agentic/` has 22 realistic chats with 48 turns:
* hostel parent, visitor from an ad, current student, fee seeker, Telugu student, topic change, multi-intent
  question, campus explorer, research, clubs, fests follow-up, sceptic, parent safety question, visit intent, apply
  intent, correction, pronoun follow-up, international student, ambiguous fee, agriculture programme, Telugu greeting,
  and greeting then bye.

`run_agentic_eval.py` runs them through the real `agent.run_agent` with a scripted model: every turn gets the same
answer text before and after a change. It then scores what the student sees besides the answer: chips, videos, cards,
workflow interruptions, the reply language, and the instructions given on informational turns.

Base commit `1080b37` against this branch, the same scenarios and harness, a fixed video seed and no network:

| chips setting | | clean turns | violations | chips shown | chip precision | info turns with an admissions chip | video cards |
| --- | --- | --- | --- | --- | --- | --- | --- |
| questions_only (default) | before | 13 / 48 | 64 | 60 | 0.78 | 2 | 22 |
| | after | **48 / 48** | **0** | 42 | **1.00** | **0** | 13 |
| always | before | 7 / 48 | 146 | 166 | 0.43 | 20 | 22 |
| | after | **48 / 48** | **0** | 68 | **1.00** | **0** | 13 |

Violations before, by kind:

| kind | questions_only | always |
| --- | --- | --- |
| instructions on an informational turn push admissions | 31 | 31 |
| admissions chip | 3 | 35 |
| off-topic chip | 5 | 26 |
| repeated chip | 3 | 32 |
| chip for what was already answered | 2 | 2 |
| unwanted video | 8 | 8 |
| video off the topic | 6 | 6 |
| repeated video | 4 | 4 |
| unrelated card | 1 | 1 |
| wrong reply language | 1 | 1 |

All of these are 0 after the change.

Run it (local disposable Redis only, outbound HTTPS blocked):

    REDIS_URL=redis://localhost:6379/12 python evals/agentic/run_agentic_eval.py --chips both --out /tmp/agentic.json

### Limits of this evidence
* The harness measures the **code's decisions** (chips, videos, cards, routing, language and instructions), not the
  model's wording, because the answer text is scripted. The prompt changes are checked as instructions: an
  informational turn's prompt no longer tells the model to push admissions. That is not a measurement of how the real
  model now writes. A real-model run (`evals/`, see the `sru-ai-evaluation` skill) needs an API key and quota and was
  not part of this change.
* The scenarios and the scoring rules (regular expressions per topic) were written together with the fix. They
  cover realistic chats but are not an independent test set. New chats should be added when a real conversation
  shows a miss.

## Tests
* `backend/tests/test_agentic_relevance.py` covers the chip rules (greeting, hostel, admissions question, repeats,
  already answered, choices from the closing question, answer options, B.Tech as one word, admissions topic), the
  explicit video cues, topic videos staying in their topic, no video for a yes / no question or a repeat, programme
  questions not captured as a target, Telugu detection, current-student phrasing, the reply language on small talk,
  and the scenario harness in both chip modes (0 violations).
* Two older tests changed with the new contract:
  * `test_v331_intelligence_and_context.py`: a hostel follow-up's chips stay in the hostel context and never repeat
    the chips of the turn before (it expected the same hostel chips again).
  * `test_welcome_cards_and_suggestions.py`: the greeting after the contact form shows its topic chips without the
    unasked "Plan a campus visit".

  All other existing chip, card and video tests pass unchanged. They pinned the programme menus, fee trees, branch
  choices, fee-agent buttons and the busy reply's buttons, and those pins found 6 defects in the first version of
  the check, which are now fixed: answer menus taken as "already answered", a side topic taken as answered, choices in
  brackets taken as options, "None of these apply" taken as applying, the fee check not seen as an open admissions
  step, and the busy reply's buttons filtered.
* The scenario harness uses Redis database 12 when run on its own. Databases 13–15 belong to the test suites.
* Prompt-version pins were updated in `test_admission_hint_conversion.py`, `test_security_ai.py` and
  `test_response_length_and_scannability.py`; `test_agent_scenarios.py` now expects the new scope line.
