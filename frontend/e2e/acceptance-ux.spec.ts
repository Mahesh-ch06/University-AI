// The chat on every screen size, with the keyboard only, zoomed in and in both themes (docs/116: UX-01, UX-02).
// With UX_SHOTS=<dir> it also saves the screens it checks. The API is mocked.
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import { mockApi, settle, sseAnswer } from "./mockApi";

const SHOTS = process.env.UX_SHOTS || "";
if (SHOTS) test.use({ deviceScaleFactor: 2, reducedMotion: "reduce" });

const NAME = { name_invitation: { reason: "introduction", prompt: "I can tell you more about hostel life. What should I call you?" } };
const PHONE = { cards: [{ type: "contact_details_form", missing: ["phone"], reason: "fee" }] };
const STAGE = { cards: [{"type": "counsellor_stage_selection", "title": "Have you finished Intermediate?", "subtitle": null, "board_label": "Telangana Intermediate (TSBIE)", "selected_stage": null, "options": [{"key": "1st_year", "label": "Intermediate 1st Year (11th)", "desc": "Currently in 1st year / completed 1st year exams"}, {"key": "2nd_year", "label": "Intermediate 2nd Year (12th)", "desc": "Currently in 2nd year; preliminary assessment on completed 1st year marks"}, {"key": "completed", "label": "Completed Intermediate (Passed out)", "desc": "Completed 10+2 / Intermediate with final examination score"}], "step_label": "Step 2 of 4", "program": "btech_cse"}] };
const OFFER = { cards: [{ type: "counsellor_update", offer_id: "offer-1", missing: ["name", "phone"], phone_last4: null,
  question: "What is the median salary for ECE?" }] };

async function open(page: Page, path: string, width: number, height: number, dark = false) {
  await page.setViewportSize({ width, height });
  await mockApi(page, {
    "/api/v1/agent/profile": (route: Route, body: any) => settle(route, { json: { status: "ok", profile: { name: body?.name || "" } } }),
    "/api/v1/agent/stream": (route: Route, body: any) => {
      const text = String(body.message);
      const answer = body.contact_action ? sseAnswer("No problem. You can ask about anything else.")
        : /fee/i.test(text) ? sseAnswer("To see **the B.Tech CSE fee details**, enter your 10-digit mobile number. It is needed for fees and scholarships.", PHONE)
        : /back to my estimate/i.test(text) ? sseAnswer("Back to your **B.Tech CSE** estimate.\n\nWhat is your current Intermediate status?", STAGE)
        : /median/i.test(text) ? sseAnswer("SRU’s 2026–27 brochure doesn’t specify the **median salary** for **ECE**.", OFFER)
        : sseAnswer("The badminton court is beside **Block 3**.", /sport|badminton/i.test(text) ? NAME : { suggestions: ["Sports", "Clubs"] });
      return settle(route, { headers: { "Content-Type": "text/event-stream" }, body: answer });
    },
  });
  await page.goto(path);
  if (dark) await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });    // the page itself starts light
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await expect(box).toBeVisible();
  return { box, ask: async (text: string) => { await box.fill(text); await box.press("Enter"); } };
}

/** Really on the screen: inside the window and not under something else. Scrolls again if the chat was still moving. */
async function reachable(target: Locator) {
  await expect(async () => {
    await target.scrollIntoViewIfNeeded();
    await expect(target).toBeInViewport({ ratio: 0.95, timeout: 500 });
    expect(await target.evaluate(el => {
      const r = el.getBoundingClientRect();
      const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return Boolean(top && (el === top || el.contains(top) || top.contains(el)));
    })).toBe(true);
  }).toPass({ timeout: 8000 });
}
const noSideways = async (page: Page) =>
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);

for (const [name, path] of [["widget", "/?mode=widget"], ["full page", "/"]]) {
  for (const width of [320, 360, 390, 768, 1440]) {
    test(`UX-01: the name and the number are separate, reachable steps at ${width}px (${name})`, async ({ page }) => {
      const tall = width < 500 ? 700 : 900;
      const { box, ask } = await open(page, path, width, tall);
      await ask("Where can I play badminton?");
      const nameStep = page.getByRole("region", { name: "Your name" });
      await expect(nameStep).toBeVisible();
      await expect(page.getByLabel("Mobile Number")).toHaveCount(0);
      const nameField = nameStep.getByRole("textbox");
      await reachable(nameField);
      await reachable(nameStep.getByRole("button", { name: "Continue" }));
      await expect(nameStep.getByRole("button")).toHaveCount(1);        // nothing to skip it with
      await expect(box).toHaveCount(0);
      await noSideways(page);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/name-${name.replace(" ", "-")}-${width}.png` });

      await nameField.fill("Asha");
      await nameField.press("Enter");
      await expect(nameStep).toHaveCount(0);
      await ask("What is the CSE fee?");
      const number = page.getByLabel("Mobile Number");
      await expect(number).toBeVisible();
      await expect(nameStep).toHaveCount(0);
      await expect(page.getByRole("checkbox")).not.toBeChecked();
      const save = page.getByRole("button", { name: /View fee details/i });
      await expect(page.getByRole("button", { name: /Not now|Skip/i })).toHaveCount(0);      // nothing to skip it with
      await number.fill("12345");
      await save.click();
      const problem = page.getByRole("alert").filter({ hasText: /10|digit/ }).first();
      await expect(problem).toBeVisible();
      for (const part of [number, problem, save]) await reachable(part);
      await noSideways(page);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/number-${name.replace(" ", "-")}-${width}.png` });

      if (width < 500) {                                                // the phone keyboard takes the lower half
        await number.focus();
        await page.setViewportSize({ width, height: 380 });
        await reachable(number);
        await page.setViewportSize({ width, height: tall });
      }
      await ask("Where can I play badminton?");                          // another question is still answered
      await expect(number).toHaveCount(0);
      await expect(box).toBeEnabled();
      await reachable(box);
      await expect(page.getByRole("region", { name: "Your name" })).toHaveCount(0);
    });
  }
}

test("UX-02: the fee step works with the keyboard alone and nothing traps the focus", async ({ page }) => {
  const { ask } = await open(page, "/", 1280, 800);
  await ask("What is the CSE fee?");
  const number = page.getByLabel("Mobile Number");
  await number.focus();
  const seen: string[] = [];
  // Focus shows as an outline or as an edge around the control or the box it sits in, and that box looks different without it.
  const name = () => page.evaluate(async () => {
    const el = document.activeElement as HTMLElement;
    const around: HTMLElement[] = [];
    for (let node: HTMLElement | null = el; node && around.length < 3; node = node.parentElement) around.push(node);
    const look = async () => {
      await new Promise(done => setTimeout(done, 250));
      return around.map(n => { const s = getComputedStyle(n); return [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow, s.borderColor].join(); }).join("|");
    };
    const focused = await look();
    el.blur();
    const plain = await look();
    el.focus({ focusVisible: true } as FocusOptions);
    return { label: el.getAttribute("aria-label") || (el as HTMLInputElement).labels?.[0]?.textContent || el.textContent || "", ring: focused !== plain };
  });
  for (let i = 0; i < 4; i++) {
    await page.keyboard.press("Tab");
    const at = await name();
    expect(at.label.trim(), "a control without a name").not.toBe("");
    expect(at.ring, `no visible focus on ${at.label}`).toBe(true);
    seen.push(at.label.trim());
  }
  expect(seen.join(" | ")).toMatch(/View fee details/i);
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Shift+Tab");
  await number.focus();
  await page.keyboard.type("9876511111");
  while (!/View fee details/i.test((await name()).label)) await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await expect(page.getByText("No problem. You can ask about anything else.")).toBeVisible();
});

/** Words whose colour is too close to what is behind them (WCAG AA). Pictures and gradients behind words are skipped. */
async function lowContrast(page: Page, within: string) {
  await page.evaluate(() => Promise.all(document.getAnimations()     // words still fading in are not judged
    .filter(a => Number.isFinite(Number(a.effect?.getComputedTiming().endTime))).map(a => a.finished.catch(() => null))));
  return page.evaluate((root) => {
    const canvas = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
    const rgba = (css: string) => { canvas.clearRect(0, 0, 1, 1); canvas.fillStyle = css; canvas.fillRect(0, 0, 1, 1); return [...canvas.getImageData(0, 0, 1, 1).data]; };
    const over = (top: number[], under: number[]) => top.slice(0, 3).map((c, i) => c * top[3] / 255 + under[i] * (1 - top[3] / 255));
    const light = (c: number[]) => { const [r, g, b] = c.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
    const problems: string[] = [];
    for (const el of document.querySelectorAll<HTMLElement>(`${root} *`)) {
      const words = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent!.trim()).join(" ").trim();
      const box = el.getBoundingClientRect(), style = getComputedStyle(el);
      if (!words || !/[A-Za-z0-9]/.test(words) || !box.width || box.width < 3 || style.visibility === "hidden" || el.closest("[aria-hidden=true],[disabled]")) continue;
      let node: HTMLElement | null = el, picture = false, faded = 1;
      const layers: number[][] = [];
      while (node) {
        const s = getComputedStyle(node);
        if (s.backgroundImage !== "none") { picture = true; break; }
        faded *= parseFloat(s.opacity);
        const c = rgba(s.backgroundColor);
        layers.push(c);
        if (c[3] === 255) break;
        node = node.parentElement;
      }
      if (picture || faded < 0.05) continue;
      let behind = [255, 255, 255];
      for (const layer of layers.reverse()) behind = over(layer, behind);
      const ink = rgba(style.color); ink[3] *= faded;
      const a = light(over(ink, behind)), b = light(behind);
      const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      const px = parseFloat(style.fontSize), large = px >= 24 || px >= 18.66 && Number(style.fontWeight) >= 700;
      if (ratio < (large ? 3 : 4.5)) problems.push(`${ratio.toFixed(2)} "${words.slice(0, 40)}" (${px}px, ${el.className || el.tagName})`);
    }
    return [...new Set(problems)];
  }, within);
}

for (const [name, path] of [["widget", "/?mode=widget"], ["full page", "/"]]) {
  for (const dark of [false, true]) {
    test(`UX-02: words are readable in the ${dark ? "dark" : "light"} theme (${name})`, async ({ page }) => {
      const { ask } = await open(page, path, name === "widget" ? 390 : 1280, 800, dark);
      expect(await lowContrast(page, "body")).toEqual([]);              // the opening screen with its tiles and badges
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/open-${name.replace(" ", "-")}-${dark ? "dark" : "light"}.png` });
      await ask("What is the median salary for ECE?");
      await expect(page.getByRole("button", { name: "Request a call" })).toBeVisible();
      expect(await lowContrast(page, "body")).toEqual([]);
      if (SHOTS) await page.screenshot({ path: `${SHOTS}/offer-${name.replace(" ", "-")}-${dark ? "dark" : "light"}.png` });
      await ask("What is the CSE fee?");
      await expect(page.getByLabel("Mobile Number")).toBeVisible();
      expect(await lowContrast(page, "body")).toEqual([]);
    });
  }
}

test("UX-02: at 200% zoom every step is still reachable", async ({ page }) => {
  // Zooming a 1280px window to 200% leaves the page 640 by 400 pixels.
  const { ask, box } = await open(page, "/", 640, 400);
  await ask("What is the CSE fee?");
  for (const part of [page.getByLabel("Mobile Number"), page.getByRole("button", { name: /View fee details/i })]) await reachable(part);
  await noSideways(page);
  await reachable(box);
});

test("a step card is not followed by its own question again", async ({ page }) => {
  const { ask } = await open(page, "/?mode=widget", 390, 780);
  await ask("Okay, back to my estimate");
  const question = page.getByText("What is your current Intermediate status?");
  const card = page.getByText("Have you finished Intermediate?");
  await expect(card).toBeVisible();
  await expect(question).toHaveCount(1);
  // Both places in the same moment: the chat is still gliding, and two measurements one after the other can swap them.
  const above = await question.evaluate((q, c) => c!.getBoundingClientRect().top - q.getBoundingClientRect().bottom, await card.elementHandle());
  expect(above).toBeGreaterThanOrEqual(0);
});
