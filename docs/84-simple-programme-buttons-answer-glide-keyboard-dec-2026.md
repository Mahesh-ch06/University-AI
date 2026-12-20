# 84. Simple programme buttons, the answer glide, and the phone keyboard (Dec 2026)

From the 11 Dec student chat export and a phone screenshot of the widget on sru.edu.in.

## What went wrong
- **The programme list was hard to use.** Areas were an accordion (tap an area, then a programme), and the buttons
  showed the long official names. B.Tech CSE read "B.Tech CSE (AIML, Data Science, Cyber Security, Robotics and
  Automation, Quantum AI)", so a student looking for plain Computer Science saw no "CSE" button. A tap on that name
  also opened the first specialisation it lists (AI & ML), not core CSE.
- **New answers were easy to miss.** On send, the chat tried to move the student's message to the top, but there
  was usually not enough content below it yet. The answer then grew below the visible area and nothing moved.
- **The phone keyboard.** With the keyboard open, the page that embeds the widget showed below the panel, and the
  AI note, the "Powered by" credits and the ad strip took space above the keyboard.

## Programme list: simple buttons
- `card_service.build_programme_catalogue_card(level)`: each programme now carries `label` (a short name) and
  `message` (what a tap sends, the same short name). `catalogue_label(key)` uses `fees.short_name` and a few
  shorter names for long ones (`B.Tech IEP`, `B.Sc Hospitality`, `Specialised BBA`, `B.Sc Computer Science`,
  `B.Sc Maths & AI`, `MBA Agri Business`, `B.Tech Engineering Physics / Applied Chemistry`). `name` (the official
  name) is still sent, so older cards keep working. The subtitle is "Tap a programme."
- Rule, tested for every UG and PG button: the message resolves to that exact programme (`fees.find_program`) and
  names no specialisation (`fees.named_specialisation` is `None`). "B.Tech CSE" therefore opens core CSE, whose
  overview lists the specialisations.
- Frontend `ProgrammeCatalogueCard.tsx`: no accordion. Small area headings with the buttons under them, wrapping
  like chips (40px tall); the official name is the button's tooltip when the label is shorter. UG / PG is a small
  two-part switch. Same colours, focus outlines and dark mode as before.

Card shape (the only change is the two new fields per programme):

```json
{"key": "btech_cse", "name": "B.Tech CSE (AIML, Data Science, ...)", "label": "B.Tech CSE", "message": "B.Tech CSE"}
```

## Reading a new answer (`ChatPage.tsx` and `useChatScroll.ts`)
- Sending a question starts one short glide (240–440 ms) inside the chat. The student's own message stops
  at the top inset, with the answer immediately below it. This also works for a suggestion or an edit.
- Only the newest sent turn has a minimum height of one chat viewport. A short reply uses the space below
  the question. A longer reply grows naturally without moving the reader to the end. Saving the message ID,
  streaming words, expanding cards and loading images do not restart the glide.
- Scrolling by hand stops the glide. Choosing Latest or scrolling to the end follows later growth there.
  Reduced motion skips the animation. Restored history has no extra space under the final answer.
- The embedded widget and the portal use the same message list. The Playwright cases in
  `frontend/e2e/audit-regressions.spec.ts` measure the question position before and after replies on both surfaces.

## The phone keyboard
- Inside the chat: when the input gains focus on a touch screen, the footer gets `is-typing`. The ad strip and the
  "Powered by" credits step aside and the AI note stays as one line. All of it comes back when typing stops.
- The chat tells the embedding page (`postMessage` type `sru-buddy:keyboard`, no data) when the input gains or loses
  focus. `public/widget.js` then fits the panel to the visible area (top and height from `visualViewport`, bottom
  released) right away and again after 120, 350 and 700 ms, because some phones report the final keyboard size late.
  Window resize, orientation change and visual-viewport resize do the same. Messages from other sources are ignored.
- If a page embeds the chat as a plain `<iframe>` instead of `widget.js`, the page decides the height and none of
  this applies. Use the one-line `widget.js` tag (docs/81).

## Tests
- `backend/tests/test_programme_list_pick.py`: every button short and resolving to its own programme with no
  specialisation; plain "B.Tech CSE" button; a tap on it opens core CSE with the specialisations listed (no model
  call).
- `npm run test:widget`: 33 checks (7 new: keyboard message from the frame fits the panel, others are ignored, bottom
  released, late final size picked up, closing clears it, settle timers leave a closed panel alone).
- Browser check (local, synthetic student, Pixel 7 and laptop): 21 UG buttons, no accordion; "B.Tech CSE" opens core
  CSE; after the answer the sent message sits 12px from the top; typing on the phone hides the credits.

App version 4.20.2-beta.1.
