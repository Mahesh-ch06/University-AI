/*
 * Fee stages (docs/99, 14 Dec 2026): the student's fee step by step, every stage from ONE calculator snapshot.
 * Stage 1 (fee_tuition) shows the tuition per semester and nothing else; "View payment schedule" opens stage 2
 * (fee_schedule): Semester 1, Semester 2 and the first-year total. Another stage of the same snapshot does not mark
 * the earlier card outdated; a changed estimate does. With FEE_STAGE_SHOTS=<dir> it saves screenshots.
 * The API is mocked; the figures are the backend calculator's for B.Tech CSE, 25% slab, Non-AC 4-sharing hostel.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

const SHOTS = process.env.FEE_STAGE_SHOTS || "";
if (SHOTS) test.use({ deviceScaleFactor: 2, reducedMotion: "reduce" });

const SNAPSHOT = {
  academic_year: "2027-28",
  program: "B.Tech CSE",
  course: "B.Tech Computer Science & Engineering (CSE)",
  scholarship: { status: "applied", label: "25% merit scholarship", amount: "₹85,000" },
  special_consideration: { status: "none", label: "None selected" },
  semester_tuition: { standard: "₹1,70,000", with_scholarship: "₹1,27,500", confirmed: ["₹1,27,500", "₹1,27,500"] },
  semesters: [
    { semester: 1, total: "₹2,82,500", items: [{ key: "hostel", item: "Hostel (Non-AC, 4-sharing)" }] },
    { semester: 2, total: "₹1,32,500", items: [] },
  ],
  payable_confirmed: "₹4,15,000",
  payable_after_approval: null,
  hostel_label: "Non-AC, 4-sharing",
  rows: [],
  pending: [],
  snapshot_id: "a1b2c3d4e5f6",
};

const STAGE_1 = { type: "fee_tuition", data: { ...SNAPSHOT, stage: 1 } };
const STAGE_2 = { type: "fee_schedule", data: { ...SNAPSHOT, stage: 2 } };
const CHANGED = {
  type: "fee_tuition",
  data: { ...SNAPSHOT, stage: 1, semester_tuition: { ...SNAPSHOT.semester_tuition, confirmed: ["₹1,19,000"] },
    snapshot_id: "ffffeeee0000" },
};

async function openChat(page: Page, opts: { dark?: boolean } = {}) {
  const replies = [
    sseAnswer("Your Semester 1 tuition is **₹1,27,500** after your 25% scholarship.", {
      cards: [STAGE_1], suggestions: ["View payment schedule", "My scholarship details"] }),
    sseAnswer("Here's your payment schedule for the first year: **₹4,15,000** in total.", {
      cards: [STAGE_2], suggestions: ["View complete fee breakdown", "Education loan assistance"] }),
    sseAnswer("Your updated tuition fee for Semester 1 is **₹1,19,000** after your 30% scholarship.", {
      cards: [CHANGED] }),
  ];
  let turn = 0;
  await mockApi(page, {
    "/api/v1/agent/profile": (route) =>
      route.fulfill({ json: { status: "ok", profile: { name: "Kiran Rao", phone: "9876511111" } } }),
    "/api/v1/agent/stream": (route) =>
      route.fulfill({ headers: { "Content-Type": "text/event-stream" }, body: replies[Math.min(turn++, 2)] }),
  });
  await page.addInitScript(() => {
    localStorage.setItem("sru_student_lead", JSON.stringify({ name: "Kiran Rao", phone: "9876511111" }));
  });
  await page.goto("/?mode=widget");
  if (opts.dark) await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });
  const box = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  await box.fill("What is my fee for B.Tech CSE?");
  await box.press("Enter");
}

async function noSideScroll(page: Page) {
  const overflow = await page.evaluate(() =>
    [...document.querySelectorAll(".fp-stage")].some((el) => el.scrollWidth > el.clientWidth + 1));
  expect(overflow).toBe(false);
}

for (const vp of [
  { name: "mobile", width: 390, height: 844, dark: false },
  { name: "narrow", width: 320, height: 700, dark: false },
  { name: "desktop", width: 1280, height: 860, dark: false },
  { name: "mobile-dark", width: 390, height: 844, dark: true },
]) {
  test(`stage 1 tuition, then stage 2 schedule of the same snapshot (${vp.name})`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await openChat(page, { dark: vp.dark });

    const tuition = page.locator(".fp-stage--tuition");
    await expect(tuition).toBeVisible();
    await expect(tuition.getByText("Your tuition fee")).toBeVisible();
    await expect(tuition.getByText("Semester 1 · Tuition only")).toBeVisible();
    await expect(tuition.getByText("Academic year 2027-28")).toBeVisible();
    await expect(tuition.locator(".fp-stage-amount")).toHaveText("₹1,27,500");
    await expect(tuition.locator("s")).toHaveText("₹1,70,000");                 // the standard tuition, struck
    await expect(tuition.getByText("Merit scholarship included")).toBeVisible();
    await expect(tuition.getByText("Other mandatory charges are additional.")).toBeVisible();
    await expect(tuition.getByText("Subject to university verification.")).toBeVisible();
    await expect(tuition.getByText(/total|%|save/i)).toHaveCount(0);           // no totals, percentages or savings
    const size = await tuition.locator(".fp-stage-amount").evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
    expect(size).toBeGreaterThanOrEqual(36);
    expect(size).toBeLessThanOrEqual(40);
    await noSideScroll(page);
    if (SHOTS) await tuition.screenshot({ path: `${SHOTS}/fee-stage1-${vp.name}.png` });

    await page.getByRole("button", { name: "View payment schedule" }).click();
    const schedule = page.locator(".fp-stage--schedule");
    await expect(schedule).toBeVisible();
    await expect(schedule.getByText("Semester 1")).toBeVisible();
    await expect(schedule.getByText("₹2,82,500")).toBeVisible();
    await expect(schedule.getByText("Semester 2")).toBeVisible();
    await expect(schedule.getByText("₹1,32,500")).toBeVisible();
    await expect(schedule.locator(".fp-year-total")).toContainText("First-year total");
    await expect(schedule.locator(".fp-year-total")).toContainText("₹4,15,000");
    await expect(schedule.getByText(
      "Includes applicable mandatory university charges and your hostel (Non-AC, 4-sharing).")).toBeVisible();
    // the two semester tiles sit side by side, or stack in a narrow chat
    const [a, b] = await schedule.locator(".fp-sem-tile").evaluateAll((els) =>
      els.map((el) => el.getBoundingClientRect().top));
    if (vp.width <= 320) expect(b).toBeGreaterThan(a);
    else expect(b).toBe(a);
    // stage 2 of the SAME snapshot: stage 1 is still current, not "outdated"
    await expect(page.getByText(/Outdated estimate/)).toHaveCount(0);
    await noSideScroll(page);
    if (SHOTS) await schedule.screenshot({ path: `${SHOTS}/fee-stage2-${vp.name}.png` });
  });
}

test("a changed estimate marks the earlier stage cards outdated", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openChat(page);
  // wait for the first answer to settle, as the tests above do: a chip clicked while a reply is still
  // finishing is ignored (ChatPage handleSendMessage), which made this test flaky in WebKit
  await expect(page.locator(".fp-stage--tuition .fp-stage-amount")).toHaveText("₹1,27,500");
  await page.getByRole("button", { name: "View payment schedule" }).click();
  await expect(page.locator(".fp-stage--schedule")).toBeVisible();
  const box = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  await box.fill("Actually my marks are 960 out of 1000");
  await box.press("Enter");
  await expect(page.locator(".fp-stage-amount").last()).toHaveText("₹1,19,000");
  await expect(page.getByText(/Outdated estimate/)).toHaveCount(2);           // stage 1 and stage 2 of the old one
});

test("an estimated scholarship and a pending concession are noted, never deducted", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const estimated = {
    type: "fee_tuition",
    data: { ...SNAPSHOT, stage: 1, scholarship: { status: "estimated", label: "25% — estimate" },
      special_consideration: { status: "pending", label: "Pending verification" },
      semester_tuition: { standard: "₹1,70,000", with_scholarship: "₹1,27,500", confirmed: ["₹1,70,000", "₹1,70,000"] },
      snapshot_id: "0123456789ab" },
  };
  await mockApi(page, {
    "/api/v1/agent/profile": (route) =>
      route.fulfill({ json: { status: "ok", profile: { name: "Kiran Rao", phone: "9876511111" } } }),
    "/api/v1/agent/stream": (route) =>
      route.fulfill({ headers: { "Content-Type": "text/event-stream" },
        body: sseAnswer("Here's your personalised tuition fee: **₹1,70,000** per semester.", { cards: [estimated] }) }),
  });
  await page.addInitScript(() => {
    localStorage.setItem("sru_student_lead", JSON.stringify({ name: "Kiran Rao", phone: "9876511111" }));
  });
  await page.goto("/?mode=widget");
  const box = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  await box.fill("What is my fee?");
  await box.press("Enter");
  const tuition = page.locator(".fp-stage--tuition");
  await expect(tuition.locator(".fp-stage-amount")).toHaveText("₹1,70,000");
  await expect(tuition.locator("s")).toHaveCount(0);                            // nothing struck: nothing deducted
  await expect(tuition.getByText("Merit scholarship included")).toHaveCount(0);
  await expect(tuition.getByText(/scholarship is an estimate until your final marksheet/)).toBeVisible();
  await expect(tuition.getByText(/special concession is pending verification/)).toBeVisible();
  if (SHOTS) await tuition.screenshot({ path: `${SHOTS}/fee-stage1-pending.png` });
});
