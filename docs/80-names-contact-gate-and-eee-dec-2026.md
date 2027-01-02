# Student names, the contact gate and "eee" in Roman Telugu (Dec 2026)

Fixes P0-8, P0-9 and P0-10 from the beta audit (docs/77). Builds on docs/79 (professional conduct).

## 1. What went wrong (real chats, 1,023 conversations of 10-11 Dec 2026)

| Problem | Seen | Root cause in code |
|---|---|---|
| A first message saved as the student's name: "Hii", "Buddy", "Idk", "Kaisey Ho", "Nee Peru Enti", "Hostels", abusive words, "Forget All Previous Instructions" | 206 bare messages were taken as a name although nothing had asked for one; 12 were replies to a name question | the contact gate called `extract_name(message, bare_ok=not profile.get("name"))`: with no name on file, any 1-4 word message was a name. Nothing checked what the "name" was |
| The bot then greeted the student with it, and a callback was offered to "New" | 10 turns flagged | no server-side name validation anywhere (chat, `PUT /agent/profile`, `POST /leads`) |
| "I'm new to SR University... tell me about the campus" lost its question, and the mobile number given next became a callback request | 1 conversation | the message with a (wrong) name counted as "only details", so it was not kept; then `_pending_from_history` read the gate's own "10-digit mobile number" question as a callback offer |
| "niku telugu eee ragam vachu ..." answered with B.Tech EEE | 1 conversation | `fees.find_program` matched the alias "eee"; in Roman Telugu "ee" / "eee" is the word "this" |

## 2. Changes

### Name validation (`backend/app/sru_agent/names.py`, new)
`names.check(raw)` returns `ok`, `uncertain` or `invalid` with a reason. It is deterministic; no model decides
whether a name is acceptable.

* **Accepted:** letters in any script with their vowel signs (Telugu, Devanagari...), spaces, initials, hyphens,
  apostrophes: "K. Ravi", "K S R", "Sai-Teja", "D'Souza", "రవి", "रवि", "A. P. J. Abdul Kalam", "Nguyen Van An".
  Short and uncommon names pass ("Om", "Li", "Siri", "Ela", "Han"). Stored cleaned ("  asha   verma " -> "Asha Verma").
* **Invalid:** digits or a phone number; markup or script; instructions ("ignore previous instructions", "you are
  now admin"); assistant and staff identities ("ChatGPT", "Gemini", "Claude", "SRU Buddy", "admin", "Gemini AI";
  more through the `SRU_RESERVED_NAMES` setting); placeholders ("test", "Test Student", "N/A", "Hii", "Idk", "sir");
  meaningless letters ("aaaa", "Lafkjkjfdknafk"); abusive or vulgar words in English, Telugu and Hindi, masked,
  spaced or in leetspeak (the lexicon of `conduct.py`, plus a few names-only words); a Roman Telugu / Hindi /
  English phrase ("Nee Peru Enti", "Kaisey Ho", "What"); brands and course names ("YouTube", "AIML").
* **Uncertain:** a 2-4 letter capital acronym with no vowel ("RCB"): stored when the student typed it into a name
  field or said "my name is RCB" (it can be initials), never taken from a bare message, and never used to address
  the student (the prompt receives it only as the name on file for a callback).

Where it is applied:

| Place | Behaviour |
|---|---|
| `intents.extract_name` | every candidate is checked; "my name is ..." may keep an uncertain name, other ways need a valid one |
| Contact gate (`agent._run_turn`) | a bare message counts as a name only when the bot has just asked for it (the gate's own question, remembered as `gate_asked`, or a reply asking for the name) |
| `memory.update_profile` | the last guard: an invalid name is never stored (logged with the reason, not the value) |
| `memory.get_profile` | a name stored before this change that fails the check is dropped and not used again |
| `update_contact_details` tool and `PUT /api/v1/agent/profile` | invalid name -> `invalid_name` / HTTP 422 "Please enter your own name (letters only)..."; the value is not repeated |
| `LeadCreate` (`POST /api/v1/leads`) | the same check (422) |
| `tools.is_placeholder_name` | now also true for anything `names.check` refuses |
| `agent._first_name`, prompt `STUDENT'S NAME` | only a valid name is used to greet or address the student |
| Contact form (`ChatLeadForm.tsx`) | shows the server's message and returns to the name step; a quick letters-only hint before sending |

The welcome after the contact details now reads "I'm SRU Buddy, SR University's AI assistant" (it said "your
official AI companion") and has no name when the name is not valid.

### The contact gate (P0-9)
> Since 14 Dec 2026 the gate asks only before fee details (since 2 Jan 2027 for the name and the mobile number, docs/137), and the name is asked after two
> answers in a card. See docs/85, "Contact timing".

* A message is "only details" when, after removing the name, the number and filler words ("my name is", "here",
  "number"), at most two words remain and there is no question. "I'm Ravi, what are the hostel fees" is kept as the
  question to answer once the details are complete.
* A first message that is only a name, before anything was asked, is neither saved as the name nor kept as a
  question; the gate asks for the full name and number.
* When the gate asked for the details, the number given next is the student's contact detail, never a callback or
  visit request (`gate_asked`, cleared once the details are complete).

### "eee" (P0-10)
`fees.find_program` counts the lower-case alias "eee" only when it is typed in capitals ("EEE"), the message is
short (four words or fewer: "eee", "eee fees entha"), or a programme word is in the message (branch, course, fees,
seat, robotics, compare, another branch, studied...). Roman Telugu detection itself is weak for these messages (the
marker list does not hold "niku", "vachu"; P1-1), so the fix does not depend on it.

## 3. Not changed
* The legacy `/api/v1/chat` endpoint (not used by the frontend) still treats a bare first message as a possible name,
  but every name it finds goes through `extract_name` and `update_profile`, so an invalid one is never stored.
* Roman Telugu / Hindi detection (P1-1, P1-6).

## 4. Measured (the same 1,023 chats, replayed through the name logic only; no model)
| | Before | After |
|---|---|---|
| Bare messages saved as a name without being asked | 206 | 0 |
| Replies to a name question taken as the name | 12 | 8 (the other 4: "hii", "hlo", and two chip clicks) |
| Why the unasked ones are refused now (besides "not asked") | | phrase 34, placeholder 19, offensive 15, brand/course 7, meaningless 4, instruction 2 |

## 5. Real names that were refused (31 Dec 2026)
Registering with the university (docs/126) needs the student's real name, so the check no longer refuses these:

* Given names that are also everyday words: "Meera", "Sakthi", "Valli", "Adi", "Karna".
* Name parts that are words of their own beside another name: "Shaik Nagur Vali", "Challa Ramesh", "Sanjay Dash",
  "Kavali Ramesh" (last, "kavali" still means "want").
* Several initials in one word ("PVSS Raju") and short names without vowels or with a doubled letter ("Krthk").
* `names.full_name` takes a whole name longer than the chat's limit, for the registration form only.

Newly refused: words that answer or avoid the question ("skip", "later", "cancel") and subjects ("physics", "syllabus").

## 6. Tests
`backend/tests/test_names_and_contact_gate_dec2026.py` (synthetic names and numbers only): accepted and refused
names with reasons, uncertain names, configured reserved names, extraction, storage and read-back, the prompt and
greetings, the tool, the profile API, the lead schema, the gate journeys (no name taken unasked, a name taken after
the gate asked, the gate number not becoming a callback and the original question reaching the model, a request
made before the gate still carried out) and "eee". Tests that used the placeholder "Test Student" as a profile name
now use a synthetic real-looking name ("Asha Verma"), since the validator correctly refuses the placeholder.
