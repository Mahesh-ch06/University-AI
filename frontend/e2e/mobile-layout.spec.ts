/*
 * Phone layout of the widget (docs/76): no sideways overflow from 320 to 430px wide, in light and dark mode, the
 * header's title, Beta chip and five buttons all on screen, and every field a student can type in at 16px or more.
 * iOS Safari zooms the whole page into a smaller field when it is focused and stays zoomed; inside the iframe on
 * the university site our viewport tag cannot stop it, and on v4.20.0 that left the language card, the input and
 * the footer cut off on the right. With MOBILE_SHOTS=<dir> it saves screenshots. The API is mocked.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi, settle, sseAnswer } from "./mockApi";

const SHOTS = process.env.MOBILE_SHOTS || "";
test.use({ isMobile: true, hasTouch: true, ...(SHOTS ? { deviceScaleFactor: 2, reducedMotion: "reduce" as const } : {}) });

// docs/85: a fee question before the mobile number gets the contact form (asked by the server, reason "fee")
const FEE_GATE = sseAnswer("Happy to help with the fees! Please add your 10-digit mobile number in the form "
  + "below, and I'll share the fee details right after.",
  { cards: [{ type: "contact_details_form", missing: ["phone"], reason: "fee" }] });

async function openWidget(page: Page, width: number, dark: boolean) {
  await page.setViewportSize({ width, height: 760 });
  await mockApi(page, {
    "/api/v1/agent/language-preferences": (route) =>
      route.fulfill({ json: { status: "ok", preferences: { preferred_language: null, preferred_script: "Latn",
        auto_language_switch: true, language_lock: false, onboarding: null } } }),
    "/api/v1/agent/stream": (route) =>
      settle(route, { headers: { "Content-Type": "text/event-stream" }, body: FEE_GATE }),
  });
  if (dark) await page.addInitScript(() => { document.documentElement.dataset.theme = "dark"; });
  await page.goto("/?mode=widget");
  await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toBeVisible();
  await expect(page.locator("form.lf-onboarding")).toHaveCount(0);       // no first-visit language form (14 Dec 2026)
}

/** Layout problems a phone would show: sideways scroll, small text fields, header pieces off screen or clipped. */
async function layoutProblems(page: Page) {
  return page.evaluate(() => {
    const vw = document.documentElement.clientWidth;
    const out: string[] = [];
    if (document.documentElement.scrollWidth > vw) out.push(`page scrolls sideways: ${document.documentElement.scrollWidth} > ${vw}`);
    const shown = (el: Element) => (el as HTMLElement).offsetParent !== null && el.getBoundingClientRect().width > 0;
    for (const el of document.querySelectorAll("input, textarea, select")) {
      const type = (el as HTMLInputElement).type;
      if (!shown(el) || ["checkbox", "radio", "range", "hidden", "file"].includes(type)) continue;
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < 16) out.push(`${el.tagName.toLowerCase()}.${el.className} is ${fs}px (iOS zooms in)`);
    }
    const header = document.querySelector(".sru-widget-header");
    for (const el of header ? header.querySelectorAll(".sru-widget-hdr-btn, .sru-widget-title, .sru-version-pill") : []) {
      if (!shown(el)) continue;
      const r = el.getBoundingClientRect();
      if (r.left < 0 || r.right > vw) out.push(`${el.className} off screen (${Math.round(r.left)}-${Math.round(r.right)})`);
    }
    for (const sel of [".sru-widget-title-row", ".sru-widget-header-left"]) {
      const el = document.querySelector(sel);
      if (el && el.scrollWidth > el.clientWidth + 1) out.push(`${sel} is clipped (${el.scrollWidth} > ${el.clientWidth})`);
    }
    return out;
  });
}

for (const width of [320, 360, 375, 390, 430]) {
  for (const dark of [false, true]) {
    const name = `${width}${dark ? "-dark" : ""}`;
    test(`widget fits a ${width}px phone${dark ? " (dark)" : ""}`, async ({ page }) => {
      await openWidget(page, width, dark);
      expect(await layoutProblems(page)).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/welcome-${name}.png` });

      // a fee question before the mobile number: the contact form and the waiting input must fit as well
      await page.getByRole("textbox", { name: "Ask SRU Buddy" }).fill("What is the B.Tech fee?");
      await page.getByRole("textbox", { name: "Ask SRU Buddy" }).press("Enter");
      await expect(page.getByRole("heading", { name: "Mobile number" }).first()).toBeVisible();
      await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toHaveAttribute("placeholder", "Or ask me anything…");
      expect(await layoutProblems(page)).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/lead-form-${name}.png` });
    });
  }
}

test("a field low in a long chat never scrolls the panel around it", async ({ page }) => {
  await openWidget(page, 360, false);
  const box = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  for (let i = 1; i <= 4; i++) {
    await box.fill("What is the B.Tech fee?");
    await box.press("Enter");
    await expect(page.locator(".message-text-bubble.user")).toHaveCount(i);
    await expect(page.getByLabel("Mobile Number")).toBeVisible();
  }
  await page.getByLabel("Mobile Number").fill("123");
  await page.getByLabel("Mobile Number").press("Enter");
  await expect(page.getByRole("alert")).toBeVisible();
  const panel = await page.locator(".sru-widget-container").evaluate(el => [el.scrollTop, el.scrollHeight - el.clientHeight]);
  expect(panel).toEqual([0, 0]);
});
