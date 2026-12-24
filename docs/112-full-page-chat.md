# Full-page chat on srubuddy.in (21 Dec 2026)

## What changed

Opening the site directly (https://srubuddy.in, https://www.srubuddy.in, https://srubuddy.onrender.com) now shows
a full-page chat, laid out like other AI assistants: a sidebar, one centred conversation column and a composer at the
bottom. It replaces the mock university landing page (top ribbon, navigation bar, hero section with figures) and its
floating "Ask SRU Buddy" bar and pop-up panel.

**The embeddable widget is unchanged.** `public/widget.js` still opens `/?mode=widget`, which renders exactly the same
widget as before on sru.edu.in and other sites. The staff console (secret admin slug) is also unchanged; since
24 Dec 2026 it has its own address, https://crm.srubuddy.in (docs/118).

## Layout

| Area | Contents |
|---|---|
| Sidebar (drawer on screens under 900 px) | Logo, SRU Buddy, Beta; New chat; Fee & scholarship calculator; Language settings; Share this chat (once a chat has an ID); Talk to admissions (call, WhatsApp, sru.edu.in); staff-only Copy widget code and Admin console; Powered by |
| Top bar | Connection status ("Your AI University Companion" when connected), language button; on phones also the menu button, name and a New chat button |
| Conversation | The same messages, cards, tables, forms and chips as the widget, in a column up to 768 px wide |
| Composer | Text box (Enter sends, Shift+Enter adds a line), voice typing, send button; reply bar, ad strip and voice status as in the widget; "SRU Buddy is AI and can make mistakes." |

A new chat shows the greeting and the Quick Start tiles in the middle of the screen (on phones the composer stays at
the bottom). After the first question the layout becomes a normal conversation.

## How it works

- `frontend/src/utils/surface.ts` decides the surface before the first render (`main.tsx`) and when staff switch
  between the chat and the console (`App.tsx`):
  - widget: `html[data-surface="widget"]` (as before);
  - page: `data-surface="widget"` too, so answers use the widget's look, plus `html[data-layout="page"]`;
  - admin: neither attribute.
- Content stays as the full website had it: the widget's answer rules (dropping cards the text already covers and
  turning some cards into plain tables, docs/101 Phase 4) apply in the widget only. `isWidgetSurface()` is false on the
  page, so it keeps every card (programme comparison, hostel facilities, library, Home Away journey, contacts).
- `frontend/src/styles/full-page.css` holds the page layout. Every rule is scoped to `html[data-layout="page"]` or to
  `.sru-page*` classes, so it cannot change the widget.
- `ChatPage.tsx` keeps one chat body (`chatBody`) for both surfaces; only the frame around it differs.
- The landing page's CSS (about 680 lines in `ChatPage.css`) was removed: no component rendered those classes any more.

## Content fixes that came with it

- The landing page's hardcoded figures ("₹51 LPA", "91st NIRF", "170 Acres", "NBA Tier-I") are gone. They were not
  read from verified sources, and "NBA Tier-I" is a programme accreditation, not a university tier (AGENTS.md rule
  22). Facts now appear only in answers grounded in the handbook.
- The landing page linked WhatsApp to 9640606408, which is the transport in-charge's number. The page now uses the
  admissions numbers from `config/university.ts` (call 833 100 3030, WhatsApp +91 83310 03030, as in the handbook),
  which can be overridden with `VITE_ADMISSIONS_PHONE` and `VITE_ADMISSIONS_WHATSAPP`.
- "Copy widget code" was visible to every visitor on the landing page. It is now in the sidebar only for staff (the
  same condition that shows Admin console).

## Checks

- `npm run lint`, `npm run build`, `npm test` (all 9 suites; `test-widget-surface.mjs` now also checks that the page
  keeps every card) and the Playwright suite (141 passed). Tests that opened the old
  launcher or the landing page's calculator button now use the page directly (answer-details, audit-regressions,
  calculator, campus-guide, campus-social, counsellor-update, version, widget-header); the version test covers the
  Beta chip in both the widget header and the page sidebar.
- The landing-page CSS removal was checked by pixel comparison of 12 screens (widget, page and admin at phone and
  desktop sizes, before and after): all identical.
- Browser checks at 390, 820, 1024 and 1440 px: empty state, drawer (Escape closes it and returns focus), calculator,
  language panel, a programmes answer, the mobile-number form and the placement card; no console or page errors.
- Widget at 390 px compared with the live widget: unchanged.

## Deploying

Merging to `main` redeploys the `srubuddy` static site on Render automatically (srubuddy.in). The backend, the widget
script and the CORS settings need no change.
