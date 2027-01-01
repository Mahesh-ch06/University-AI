# 123. Canteen and campus dining (24 Dec 2026)

SR University asked for better knowledge about food on campus and for answers that follow the student's question instead of
a fixed list of replies. A food question is now read, matched with the facts for exactly that question, and worded by the
model in one call.

## The steps

1. `places.py` still answers what has an exact confirmed answer: mess, cafeteria and kiosk hours, midnight orders, the library.
2. `dining.read` reads any other food question: which place (canteen, cafeteria, kiosks, mess), what is asked (29 topics such as
   regional food, a dish, juices, price, hygiene, allergy, payment, visitors), the state or dish named, a day, and a price the
   student states. A short follow-up ("What about juices?", "Is it clean?") keeps the place of the last food answer. A complete
   question ("Where can I eat on campus?") starts afresh.
3. `dining.brief` gives the model `prompts/dining_reply_v1.md` and four short lists: **CONFIRMED**, **NOT KNOWN**,
   **THE STUDENT** (home state, diet, allergy, as the student said it) and **ALREADY TOLD**. Only the facts for this question go in.
4. `dining.faults` checks the words. A clock time, price, certificate, payment method, facility, promise ("100% safe") or dish
   that the facts don't hold sends the plain checked sentence from `knowledge_base/dining_lines.json` instead. The same happens
   when the words say that visitors are welcome, that a place is open every day or is spacious, give the canteen's food to the
   Central Cafeteria or a kiosk, send the student to the Admissions Office, ask for a programme, pass over a price or facility
   the student stated, say "no" where the fact is only not known ("there is no Wi-Fi"), bring up a dish the student did not ask about, say how often
   something is on the menu, give the cafeteria's hours as if they were the canteen's, call the canteen "pure vegetarian", suggest food or
   drink for an allergy or a medical condition, refuse the question, or repeat an amount of money (the fee rule would then ask for a mobile number). There is no second model call.
5. `dining.suggestions` gives at most three buttons. A button the chat has had, or one whose subject was answered, is not shown.

A message that also asks about something else ("What is the CSE fee and is the canteen food good?") takes the usual path with
`dining.note`, so the food part uses the same facts. Questions only about the hostel mess keep the hostel guide's answers, unless
the student comes to it from the canteen or names a cuisine. "How much does it cost?" about the mess is answered with "included in
the hostel fee", without the fee form. No call, form or admission question is added to a food answer. The
rules for asking the name and the mobile number are unchanged.

## Where the facts are

`knowledge_base/verified_facts.json`, key `metadata.dining`. Each category is one fact with its source and status.

| Category | Fact | Status |
| --- | --- | --- |
| about, menu, regional, drinks, people, social, hygiene | `fact.campus.canteen_*` | verified: SRU owner update, 24 Dec 2026 |
| biryani, midnight orders | `fact.campus.food` | verified: SRU owner updates, 22 and 24 Dec 2026 |
| mess | `fact.hostel.mess_food` | verified: SRU owner update, 24 Dec 2026 |
| the list of places to eat | `fact.campus.food_outlets` | verified: handbook 01 and 15 |
| how SR University describes the mess meals | `fact.hostel.mess_quality` | verified: handbook 15 |
| international | `fact.hostel.international_food` | verified: handbook 12 |
| access (ramp, step-free entrance) | `fact.campus.canteen_access` | **unverified**: no document found |
| green (plastic, biodegradable plates) | `fact.campus.canteen_green` | **unverified**: no document found |

An `unverified` fact is never given to the model as confirmed. When a document arrives, set the status to `verified`, name the
source, and the answers change without any code.

Not known, and said so by name: item prices, the menu of a day, the canteen's own hours and exact spot, payment methods, seats,
AC and Wi-Fi, separate veg and non-veg counters, Jain, vegan or halal food, ingredients, food safety certificates, outside food
and the visitor rule. The dishes in the owner's message are examples of what students ask; they are not stored as a menu. Three older FAQ
answers about the cafeteria (open all day, UPI, vegan) say more than is confirmed and are left out of the search (docs/128).

## Tests

`tests/test_canteen_dining_dec2026.py`: more than 60 different questions with their place, topic, facts and gaps; questions about
other subjects that must be left alone; follow-ups and remembered preferences; invented statements that must be refused; the chat
itself with a stand-in model; every suggested button.

Real Gemini: `live-eval.yml` with `subset=students-canteen` asks the chats marked `canteen` in `evals/student_questions.txt` and
prints the answers to be read. All 60 answers were read after each of six runs on 24 Dec 2026, and the faults found became tests.
