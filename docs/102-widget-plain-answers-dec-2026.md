# Widget answers as text and tables (15 Dec 2026)

Phase 4 of the interactive-replies plan (docs/101). The owner asked for the widget only (not the full website):
"Use some primary colors… Make each and everything aligned properly. Tables and remove all the cards."

Frontend only. Nothing changes on the full website or in the backend, so this can be deployed on its own.

## What the widget shows now

A card that only repeats or decorates the reply is gone. A card that holds facts the reply leaves out becomes a plain
table in the chat's one table style. Interactive cards stay.

| Card | Widget now | Why |
| --- | --- | --- |
| Programme comparison | One table, a row per programme (stacked on the narrow panel) | Same facts, aligned; no icon lines |
| Library showcase | Table of hours and figures, the e-resources and services in lines, the source named | The library brief tells the model the card carries the numbers, so the reply leaves them out |
| Placement highlights | "Most offers by company (as reported by SRU)": top five companies with their offers | The reply gives the averages and highest packages but not the offers by company. Skipped when the reply already lists each company with its offers (the recruiters reply) |
| Admissions contact | A row of buttons: **Apply online** (SRU red), WhatsApp, Call, e-mail | Same links, no card |
| Home Away From Home | Greeting and message as text, the four choices and Change state as buttons | Same choices and messages sent; no illustration |
| Hostel facilities | Not shown | Every hostel reply lists rooms, dining and safety |
| Campus tour | Not shown | The about-SRU and why-SRU replies are built from the same facts |
| Agent plan (fee steps) | Not shown | The fee card that follows is the answer |
| Programmes offered | Not shown | Renders nothing on any surface already |

Unchanged in the widget: forms (name, mobile, marks, home state), fee cards and the fee plan, programme buttons,
videos, event photos, the application preview and the campus-visit contact card.

## Colours and alignment

- SRU blue `#194F90` stays the primary colour (links, buttons, table headers, the programme name leading each stacked
  row). SRU red `#D82020` (`--o-accent`) is used once: the main action, **Apply online**.
- Buttons are at least 44 px tall with a visible focus ring; the selected choice is tinted; reduced motion is
  respected.
- One table style: the stacked layout for 3+ columns now leads each row with its first cell in SRU blue (it was
  black), with even row padding.

Checked at 360, 390 and 430 px (phones) and the 400 px laptop panel: no page or panel overflow in any of 28 shots.
Reply heights at 390 px (CSS px, before → after): comparison 1,432 → 1,049; library 1,021 → 671; placement record
1,918 → 476; admissions contact 362 → 237; hostel 1,490 → 493 (the "before" hostel reply was a short stand-in, so the
real saving is larger).

## Code

- `frontend/src/components/widgetSurface.ts`: `WIDGET_TEXT_ONLY`, `surfaceCards(cards, answer)`,
  `widgetMarkdown(card)` (comparison, library, offers by company) and `admissionsContact` (shared with the full card).
- `frontend/src/components/WidgetPlainCards.tsx`: `PlainTable` and `ContactActions`.
- `Cards.tsx` (`RenderCard`), `MessageBubble.tsx` (the same filter, so a reply whose cards are all left out has no
  card area) and `HostelCards.tsx` (`HomeAwayCard plain`). Everything is behind `html[data-surface="widget"]`.
- `frontend/src/styles/official-widget.css`: accent tokens and the plain-answer styles.

## Tests

- `npm run test:surface` (in `npm test`): 33 checks of which cards each surface shows and of the tables' contents.
- `e2e/widget-plain-answers.spec.ts`: the widget tables, the hostel card left out, the offers table skipped under
  the recruiters reply, the contact buttons, and every card still on the full website. The fixtures are the
  backend's own cards (`e2e/fixtures/widget-plain-cards.json`).
- `e2e/hostel-personalization.spec.ts`: the widget checks the plain choices; the journey illustration and its
  reduced-motion check moved to the full website, where the card is unchanged.

## Known, not changed here

The campus tour card (full website) says "20+ student clubs"; the clubs answer says 39. Both are true, but the card
should match. That is a backend data change for a later phase.
