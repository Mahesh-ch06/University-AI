/*
 * The widget answers with text and tables, not informational cards (docs/101 Phase 4). The cards are the backend's
 * own (e2e/fixtures/widget-plain-cards.json: comparisons.build_comparison_card, library.card(), the placement and
 * hostel cards of app/services/card_service.py, and responses.placement_reply). Checks, in the widget:
 *  - the comparison, the library and the offers by company are plain tables with their facts;
 *  - the hostel facilities card is left out (the hostel reply already says it all);
 *  - the offers table is skipped when the reply already lists the companies;
 *  - the admissions contact is a row of buttons, "Apply online" first;
 * and that the full website still shows every card.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";
import fx from "./fixtures/widget-plain-cards.json" with { type: "json" };

async function ask(page: Page, path: string, answer: string, cards: unknown[]) {
  await mockApi(page, {
    "/api/v1/agent/profile": (route) =>
      route.fulfill({ json: { status: "ok", profile: { name: "Test Student", phone: "9876543210" } } }),
    "/api/v1/agent/stream": (route) =>
      route.fulfill({ headers: { "Content-Type": "text/event-stream" }, body: sseAnswer(answer, { cards }) }),
  });
  await page.goto(path);
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await box.fill("Tell me more");
  await box.press("Enter");
  const reply = page.locator(".message-bubble-row.assistant").last();
  await expect(reply.getByText(answer.split("\n")[0].replace(/\*\*/g, "").slice(0, 30))).toBeVisible();
  return reply;
}

test.use({ viewport: { width: 390, height: 844 } });

test("widget: the comparison is a table and the hostel card is left out", async ({ page }) => {
  const reply = await ask(page, "/?mode=widget", "Here is how the two programmes compare.", [
    fx.comparison,
    fx.hostel_facilities,
  ]);
  const table = reply.getByRole("table");
  await expect(table).toHaveCount(1);
  for (const col of fx.comparison.columns) await expect(table.getByText(col.name, { exact: true })).toBeVisible();
  await expect(reply.locator(".rich-card")).toHaveCount(0);
  await expect(reply.getByText(fx.hostel_facilities.title)).toHaveCount(0);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflow).toBe(false);
});

test("widget: the library's hours and figures are a table with its source", async ({ page }) => {
  const reply = await ask(page, "/?mode=widget", "The SRU library is open to every student.", [fx.library]);
  const table = reply.getByRole("table");
  await expect(table.getByRole("cell", { name: "Reading Hall", exact: true })).toBeVisible();
  await expect(table.getByText(/8 AM – 10 PM \(100 seats\)/)).toBeVisible();
  await expect(table.getByText(/53,111/)).toBeVisible();
  await expect(reply.getByText(`Source: ${fx.library.source}`)).toBeVisible();
});

test("widget: offers by company under the record reply, not under the recruiters reply", async ({ page }) => {
  const record = await ask(page, "/?mode=widget", fx.placement_record_reply, [fx.placement]);
  await expect(record.getByText("Most offers by company")).toBeVisible();
  await expect(record.getByRole("table").getByText("Accenture")).toBeVisible();

  await page.unrouteAll({ behavior: "ignoreErrors" });
  const recruiters = await ask(page, "/?mode=widget", fx.placement_recruiters_reply, [fx.placement]);
  await expect(recruiters.getByRole("table")).toHaveCount(0);
  await expect(recruiters.locator(".rich-card")).toHaveCount(0);
});

test("widget: the admissions contact is a row of buttons", async ({ page }) => {
  const reply = await ask(page, "/?mode=widget", "You can apply online or talk to the admissions team.", [
    { type: "get_contact_and_apply_links", data: fx.contact },
  ]);
  const row = reply.getByRole("group", { name: /Apply or contact/ });
  await expect(row.getByRole("link", { name: "Apply online" })).toHaveAttribute("href", fx.contact.apply_online);
  await expect(row.getByRole("link", { name: /^Call / })).toHaveAttribute("href", /^tel:\d{10}$/);
  await expect(row.getByRole("link", { name: "WhatsApp" })).toHaveAttribute("href", /^https:\/\/wa\.me\/91\d{10}/);
});

test("full website: every card is still shown", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 860 });
  const reply = await ask(page, "/", "Here is how the two programmes compare.", [fx.comparison, fx.hostel_facilities]);
  await expect(reply.locator(".rich-card")).toHaveCount(2);
  await expect(reply.locator(".widget-plain-block")).toHaveCount(0);
});
