# Library yes or no, the placement cell, the fine for ragging

Date: 1 Jan 2027. Three small gaps the live check after docs/130 to docs/133 had left. No fact, fee, prompt, database or setting
was changed: every figure below is read from the handbook.

## Is the library open then?

| Question | Before | Now |
|---|---|---|
| Is the library open at 7 PM on Sunday? | The whole list of hours | **No**, closed at 7:00 PM on Sundays. Its hours are 10:00 AM to 4:00 PM. The Reading Hall stays open until 10:00 PM. |
| Is the library open at 7 PM? | The whole list of hours | It depends on the day: on weekdays open, on Saturdays, Sundays and holidays closed, each with its hours |
| Is the library closed on Sunday? | "closes at 4:00 PM on Sundays" | **No**, it is open from 10:00 AM to 4:00 PM on Sundays |
| Is the library open on Diwali? | 8:00 AM to 8:00 PM (wrong) | **Yes**, 10:00 AM to 4:00 PM on holidays |

`places.py` now reads the one clock time in a library question ("at 7 PM", "till 9 PM", "before 9 AM", "7 in the evening",
"8 PM varaku") and whether the student asked "open?" or "closed?". `_open_then()` compares it with the hours of that day in the
University Library Profile. At the closing time itself the library is closed.

- "At 7" alone can be either half of the day, so the student gets the hours without a yes or no. The same goes for two times.
- "And on Monday?" keeps the time and the place. "When does it close?" drops them.
- The profile gives one timing for holidays, so a festival is answered "on holidays".
- Only the library and its Reading Hall. The canteen and the mess are answered as before.
- `quick_facts` uses the same answer (`places.library_hours()`) when the question is one part of a longer message.

## Where is the placement cell?

Only the model could answer, so the answer could be general, and there was none while the model was busy. `placement_answers.read()`
now says it from the placement policy (1st floor of the SRiX Block) with the team's e-mail address. It answers only when
nothing else is asked: "Where are CSE students placed?" is left alone.

## The fine for ragging

The answer named the penalties and left out the amount. It now says ₹25,000 to ₹1,00,000, first when the fine was asked for.
A student who is being ragged still gets help and contacts, and no amount.

"The hostel fee **with** the ragging fine" is now read as two questions, like "and": the fine at once, the form for the fee.
The bus answer also steps aside when a fine is asked in the same message, as it did for the library and the hostel.

Known limit: the bare words "ragging fine and bus fee", without a question, still get only the bus.

Tests: `tests/test_small_gaps_jan2027.py`.
