# Google Analytics on srubuddy.in

Date: 29 Dec 2026

Visits to the student chat at srubuddy.in are counted with Google Analytics, through the Google Tag Manager container
`GTM-KQBQ8X4K` (a public id, not a secret). The code is `frontend/src/utils/googleTag.ts`, started in `main.tsx`.

## Why the snippet is not pasted into index.html

`index.html` is one page for the student chat, the widget on sru.edu.in and the staff console, so a snippet there would
run on all of them, and on private staff links. The site's Content-Security-Policy also refuses scripts written into the
page. The same commands (`dataLayer`, `gtag('js', new Date())`, `gtm.js?id=...`) therefore run from our own file.

| Page | Google Analytics |
|---|---|
| srubuddy.in, the student chat | yes |
| Widget on sru.edu.in and other sites (`?mode=widget`) | no |
| Staff console (crm.srubuddy.in, old staff address, staff email links, a tab staff use) | no |
| srubuddy.onrender.com, Vercel, the version under test, developers' machines, automated browsers | no |
| Visitors with Do Not Track or Global Privacy Control, known bots, `VITE_CRM_TRACKING=false` | no |

A staff link opened in a tab that shows the student chat reloads the page, so the console never runs beside Google.
On srubuddy.in the address bar no longer keeps the `#s=...` part of a shared chat link; nothing in the site reads it.

## What Google receives

- We send the page address with campaign tags only (`utm_*`, `gclid`, `gbraid`, `wbraid`, `dclid`). The chat id
  (`?chat=`), a shared chat (`#s=`) and every other value are removed first.
- Google's automatic counters (page changes, forms, clicks) read the address bar themselves. `keepAddressPrivate()` and
  `replaceAddress()` keep the chat id and shared chats out of them, and a chat does not count as a second page view. Use
  `replaceAddress()` for every later change of the address in the student chat.
- We never pass names, phone numbers, marks or chat text to Google. Do not add them to `dataLayer`.
- Google's own script reads technical data of the browser (device, language, approximate place) and sets its cookies.
- Advertising use is switched off in code (`ad_storage`, `ad_user_data`, `ad_personalization`: denied). Many visitors are
  under 18 ([DATA_PRIVACY.md](../security/DATA_PRIVACY.md)). Only visit measurement is allowed.

## Settings outside this repository

1. **Tag Manager**: on 29 Dec 2026 the published container (version 1) held one Google tag, `G-FLFHDTB1MP`, for all pages,
   with the automatic events page view, scroll, outbound click, form, video, search and download.
2. **Google Analytics**: on the same day Google signals was off and **automatic collection of user-provided data was on**
   (phone numbers, e-mail addresses and postal addresses in forms). Switch it off: Admin > Data collection > User-provided
   data collection. Until then the `ad_user_data: denied` in our code is what forbids its use, so do not loosen it.
3. **Security header**: the hosts below are in `frontend/vercel.json` and `render.yaml`. The live header of srubuddy.in is
   set in the Render dashboard (static site, Headers) and must be changed there too, or the browser refuses the tag.

| Directive | Added |
|---|---|
| `script-src` | `https://www.googletagmanager.com` |
| `connect-src` | `https://www.googletagmanager.com https://*.google-analytics.com https://analytics.google.com` |

Inline scripts and all other hosts stay refused. "Custom HTML" tags and tags of other services (Meta Pixel, Hotjar, ...)
added in Tag Manager do not run here until someone changes this header on purpose. Google lists more hosts for Tag
Manager's preview window; they are not allowed here, so use the Realtime report instead.

## Check and undo

- Measured on 29 Dec 2026 with the real container, the production build and this header, with everything for Google
  Analytics caught before it left: a visit with three messages and a filled form gave one `page_view`, one `scroll` and
  one `form_start`. None held the made-up name, phone number, e-mail address, chat id or shared chat, in plain text or
  hashed. The header blocked nothing.
- Check: open srubuddy.in in a normal browser window and look at Google Analytics > Reports > Realtime.
- Tests: `frontend/e2e/google-tag.spec.ts` (which pages load it, what it is given, chat works when it is blocked),
  `backend/tests/test_security_config.py` (header).
- Undo: pause the tag in Tag Manager (at once, no release), or remove `startGoogleTag()` from `main.tsx`.
