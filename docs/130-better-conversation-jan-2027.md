# A conversation that holds together

Date: 1 Jan 2027. Stage 3 of the audit of 1 Jan 2027 (findings SB-04, SB-12 and the repair part of SB-08; checks T09, T10,
T18, T19, T23, T24 and T31).

## What changed

| Finding | Before | Now |
|---|---|---|
| SB-04 "Try again" | Sending a question again after a busy or interrupted reply removed the last exchange from memory, whatever it was. Often that was the good answer before it. | An exchange that got no answer is marked when it is saved. Only a marked exchange is removed, or one whose question is the same as the one sent again (chats read back from the database). |
| SB-12 placement follow-ups | "I am asking about CSE only" after "How many students were placed?" lost the question. The old branch stayed in memory. | It is the same question for that branch, and the branch is updated. A specialisation ("CSE AIML") keeps its own figures. |
| SB-12 years | "What about the previous year?" reached Gemini without the placement instructions and without the verified figure. | The reading step writes the question out ("What was the highest package at SRU in 2025?"). If SRU has confirmed an answer, Gemini gets it as evidence. If not, no figure is supplied. |
| SB-08 missed parts | A missed part of a question was noticed in English only, and only for topics on a fixed list. | When the reply shows no word of a part, Gemini compares its own reply with the parts, in any language, and completes it. |
| T31 added charge | "Include the hostel also" after a fee answer was read as a question about living in the hostel, in every language. | It is the same fee with the hostel (or the bus) added. |

Not changed: forms, the name and number rules, the fee calculator, the approved "Why choose SRU" answers, the tone.

## How a missed part is repaired

1. `answer_repair.unseen_parts()` looks for parts of which the reply shows no word of its own. Words in Telugu, Hindi and
   Tamil script are read through their English meaning.
2. If there is such a part, one more Gemini call gets the draft and the list of parts (`prompts/answer_repair.md`). It
   returns the numbers of the missing parts and a complete reply, or nothing when the draft was complete.
3. The draft stays when nothing was missing, when the new reply lost a part that was answered, or when the call fails.
   The new reply goes through the same checks of figures and sources as any other.

The older repair for English (a known topic is missing) still runs first. A reply to one question never causes the extra call.

## When the student has moved on

* A new question is never turned into an old one. `placement_answers.completed()` only acts when placements are the topic,
  the message itself names no placement word, and the question that was written out is about placements.
* "Include the hostel also" is added to a fee only if the student's last subject was a fee. After "Library timings?" it is
  about the hostel.
* No amount is shown before the mobile number, also for an added charge.

## Files

`memory.py`, `agent.py`, `followups.py`, `placement_answers.py`, `open_question.py`, `understanding.py`, `guidance.py`,
`answer_repair.py` (new), `prompts/answer_repair.md` (new), `prompts/understanding.md` (v5),
`tests/test_conversation_stage3.py` (new).

There is no change to the database, the API, the settings or the stored index. To undo: revert the commits of this page.
