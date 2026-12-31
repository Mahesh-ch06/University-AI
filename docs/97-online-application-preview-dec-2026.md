# Online application preview (frontend only, Dec 2026)

**Replaced on 31 Dec 2026** by the real registration ([126](126-university-crm-leads.md)). This sample and its files are
gone. The text below is kept as the record of the owner's brief: the 50% offer and paying in the chat are not built.

**Status then:** sample for testing. The owner asked for this on 14 Dec 2026: build the frontend of the "register through
SRU Buddy" journey now, with no backend, and wire it to the university CRM later, once the CRM team supplies the API.

## What a student sees

1. A fee card arrives in the chat (`fee_summary`, `calculate_fee`, `concession_fee` or `fee_plan`).
2. About a second later the **registration offer** opens: "SRU Buddy exclusive · 50% off your application registration
   fee". The registration fee is ₹1,500, struck through; the student's fee is ₹750 and they save ₹750. It names the
   programme from the fee card and the academic year 2027–28. Buttons: **Register now**, **Not now**.
3. **Register now** leads through four short steps, with a progress bar:
   - **Programme.** "Your selected programme" comes from the fee card. **Yes, continue** goes on; **Change programme**
     offers every programme in the fee data.
   - **Details.** One form holds first name, last name, mobile, e-mail, state and district.
     - Name and mobile are already filled from the chat.
     - A dot (`.`) counts as a last name for a student without one.
     - There is no PIN code.
     - For Telangana, the district field suggests the 33 districts.
     - One required consent: "These details are correct, and SR University may contact me about my application".
     - A separate, optional box opts in to updates.
   - **Verify.** A 6-digit code "sent" to the masked number. The sample code is `123456`.
   - **Pay.** A summary: registration fee ₹1,500 struck through, SRU Buddy benefit −₹750, amount to pay ₹750.
4. **Confirmation:** "Registration complete", with a sample application number `SRU-PRV-27-NNNNNN`, the fee paid and
   the amount saved.
5. **Not now** closes the offer, and it does not open by itself again in that tab. A **Register online** button stays
   under the latest fee card ("Registration fee ₹750 instead of ₹1,500"). After registering, the button reads
   **View my registration**.

Every screen carries a **Preview** chip and says that no application is created and nothing is charged.

Progress is kept for the browser tab (`sessionStorage`). Closing the dialog and tapping the button again continues
where the student left off. **Start afresh** clears it.

## What it does not do

The preview never calls the backend, the CRM or a payment gateway: no lead or application is created, and no money
is taken (`e2e/application-preview.spec.ts` checks that no request is sent). The amounts are sample values from the
owner's brief (`src/config/applicationPreview.ts`).

## Who sees it

Real students do not see it by default. It shows only when:

- the page is opened with `?apply_preview=1`, which is kept for that browser tab (`?apply_preview=0` turns it off).
  Examples: `https://srubuddy.onrender.com/?apply_preview=1` and `…/?mode=widget&apply_preview=1`;
- or the site is built with `VITE_APPLICATION_PREVIEW=true`.

## Files

| File | What it holds |
|---|---|
| `frontend/src/config/applicationPreview.ts` | the switch, the sample amounts, the saved progress and the programme read from a fee card |
| `frontend/src/components/application/ApplicationPreview.tsx` + `.css` | the dialog: the offer and the four steps |
| `frontend/src/components/application/ApplyCta.tsx` | the button under the latest fee card |
| `frontend/src/data/districts.ts` | district suggestions; the live journey takes these from the CRM's master data |
| `frontend/src/pages/ChatPage.tsx` | opens the offer after a new fee card and renders the dialog |
| `frontend/src/components/MessageBubble.tsx` | renders the button under the latest fee card |
| `frontend/e2e/application-preview.spec.ts` | the browser test (phone, desktop, dark; off by default; 320px fit) |

## Turning it into the real journey (later, with the CRM API)

The backend groundwork is paused on branch `feat/agentic-application-crm`. It holds the CRM contract, a sandbox CRM,
feature flags and the application tables. The real journey still needs the CRM team to supply the following, with the
change each one brings to the screens:

| What the CRM team supplies | What changes |
|---|---|
| The offer quotation: original fee, discount, payable amount, validity, eligible programmes | The offer shows the CRM's figures, not the sample constants, and only when the CRM validates the offer |
| Master data: states, districts, course IDs | The details step uses the CRM's lists |
| Lead and application creation, with idempotency | "Confirm and continue" creates or matches the applicant, never twice |
| Mobile verification (OTP) | The verify step sends and checks a real code |
| Easebuzz payment links through the CRM, plus the payment webhook | "Pay" opens the payment page; the confirmation waits for the CRM to confirm the payment |
| The official application number and receipt | The confirmation shows them |

Open question for the owner: an older advertisement card in the code says "Early Bird: 50% off the application fee
(pay ₹550)". It is hidden by `SHOW_EARLY_BIRD_OFFER=false`. That suggests a ₹1,100 fee, while this preview uses the
brief's ₹1,500 → ₹750. The CRM quotation will settle it.
