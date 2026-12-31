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
| Placement highlights | The three-year poster (highest packages 2024, 2025, 2026), three headline figures, a full-size view, and under it "Most offers by company (as reported by SRU)": the top five companies with their offers (see below) | The owner (16 Dec 2026): "visual is more important than the texture" and "the table should be also there"; the poster stays for placements only |
| Admissions contact | A row of buttons: **Apply online** (SRU red), WhatsApp, Call, e-mail | Same links, no card |
| Home Away From Home | Greeting and message as text, the four choices and Change state as buttons | Same choices and messages sent; no illustration |
| Hostel facilities | Not shown | Every hostel reply lists rooms, dining and safety |
| Campus tour | Not shown | The about-SRU and why-SRU replies are built from the same facts |
| Agent plan (fee steps) | Not shown | The fee card that follows is the answer |
| Programmes offered | Not shown | Renders nothing on any surface already |

### The placement poster (16 Dec 2026)

Placements are the one topic where the widget keeps a picture: the owner's own poster,
`/placements-three-years.png` ("Three Consecutive Years of Excellence in Highest Packages & Internships"). It shows
under every placement reply, never under another topic (the backend sends the card only for placements, once per
conversation; docs/101).

- The poster fills the reply width, keeps its 1020 × 525 shape while it loads, and is one button: tapping it opens a
  full-size view (dark backdrop, a 44 px **Close** button, Escape closes it, focus returns to the poster).
- Under it, three headline figures from the same card: **1,300+** Total Job Offers, **3,500+** Paid Internships,
  **150+** Recruiters, and the line "As reported by SR University · Tap the poster to see it full size." (AGENTS.md
  rule 22: university-reported figures are attributed).
- The image's text alternative names all three years: 51 LPA at Microsoft (2024), 46.38 LPA at Amazon (2025) and
  49.30 LPA at ServiceNow (2026), with each student's name, so a screen reader gets what the picture says.
- Under the figures, the 15 Dec table stays: "Most offers by company (as reported by SRU)", the top five companies with
  their offers (Accenture 254, Cognizant 165, Brakes India 66, Capgemini 57, Virtusa 48). It is left out only when the
  reply itself already lists every one of those companies with its offers (the recruiters reply), so the same five
  numbers are not shown twice; the poster still shows there.
- The placement videos follow as one video card ("SR University Placements: Highlights of the Past Three Years"
  first); the card budget lets the poster and that one video card share a reply.

Unchanged in the widget: forms (name, mobile, marks, home state), fee cards and the fee plan, programme buttons,
videos, event photos, registering ([126](126-university-crm-leads.md)) and the campus-visit contact card.

## Colours and alignment

- SRU blue `#194F90` stays the primary colour (links, buttons, table headers, the programme name leading each stacked
  row). SRU red `#D82020` (`--o-accent`) is used once: the main action, **Apply online**.
- Buttons are at least 44 px tall with a visible focus ring; the selected choice is tinted; reduced motion is
  respected.
- One table style: the stacked layout for 3+ columns now leads each row with its first cell in SRU blue (it was
  black), with even row padding.

Checked at 360, 390 and 430 px (phones) and the 400 px laptop panel: no page or panel overflow in any of 28 shots.
Reply heights at 390 px (CSS px, before → after): comparison 1,432 → 1,049; library 1,021 → 671; admissions contact 362 → 237; hostel 1,490 → 493 (the "before" hostel reply was a short stand-in, so the
real saving is larger).

## Code

- `frontend/src/components/widgetSurface.ts`: `WIDGET_TEXT_ONLY`, `surfaceCards(cards, answer)` (marks the placement
  card `offers_in_text` when the reply already lists the offers), `widgetMarkdown(card)` (comparison, library),
  `placementMarkdown` (the offers table), `posterStats` and `posterAlt` (the poster's figures and text alternative)
  and `admissionsContact` (shared with the full card).
- `frontend/src/components/WidgetPlainCards.tsx`: `PlainTable`, `ContactActions` and `PlacementPoster`.
- `Cards.tsx` (`RenderCard`), `MessageBubble.tsx` (the same filter, so a reply whose cards are all left out has no
  card area) and `HostelCards.tsx` (`HomeAwayCard plain`). Everything is behind `html[data-surface="widget"]`.
- `frontend/src/styles/official-widget.css`: accent tokens and the plain-answer styles.

## Tests

- `npm run test:surface` (in `npm test`): 44 checks of which cards each surface shows, the tables' contents (the
  offers table included), the poster's three figures and its text alternative.
- `e2e/widget-plain-answers.spec.ts`: the widget tables, the hostel card left out, the poster under both placement
  replies with the offers table under the record reply only (poster first, no overflow), the full-size view (Escape
  closes it, focus back on the poster), the contact buttons, and every card still on the full website. The fixtures
  are the backend's own cards (`e2e/fixtures/widget-plain-cards.json`).
- `e2e/hostel-personalization.spec.ts`: the widget checks the plain choices; the journey illustration and its
  reduced-motion check moved to the full website, where the card is unchanged.

## Known, not changed here

The campus tour card (full website) says "20+ student clubs"; the clubs answer says 39. Both are true, but the card
should match. That is a backend data change for a later phase.
