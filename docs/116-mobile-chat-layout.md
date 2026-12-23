# Mobile layout for the standalone SRU Buddy chat

The direct chat page has a new introduction and larger Quick Start controls. The embedded widget continues to use the original greeting, tiger header and SRU reply badges. The two views share the configured tiles, prompts, language preferences and message handling.

## Layout

- Below 560 CSS pixels the blue welcome area leads into one list of full-width actions. Each row keeps the badge below its title, with at least 44 pixels of tap height. On shorter phones the English greeting fits on one line. The chat area scrolls if an advertisement, a longer translation or larger text needs more space.
- The compact toolbar uses a single translucent surface during conversations. The scroll inset keeps the latest question below it. Reduced transparency and higher contrast settings use a solid background.
- From 560 CSS pixels the options use three columns. At 900 pixels the menu becomes a permanent sidebar. A resize across that boundary clears the modal state so the conversation stays interactive.
- The message box respects the safe area and the visual viewport. The language panel scrolls independently above the keyboard.
- The mobile drawer moves focus to Close, makes the conversation behind it inert and returns focus to Menu when dismissed. The staff controls still depend on the existing staff mode.

## Maintenance

The introduction lives in `frontend/src/components/PageWelcome.tsx`. The shared welcome card still fetches the live options from the admin configuration. The page uses the configured icon to pick a colour, so rearranging tiles keeps the colours consistent. All visual overrides live in `frontend/src/styles/full-page.css`.

Run `npx playwright test e2e/full-page-layout.spec.ts e2e/widget-header.spec.ts` from `frontend` for the page and widget regression checks. The tests use a mocked API. A short viewport simulates keyboard height. On a physical phone, also check focus, voice input and keyboard dismissal in portrait and landscape.
