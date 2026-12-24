/*
 * CRM loading and refresh (docs/120): the first load shows that data is coming, never "nothing found"; Refresh turns,
 * says "Updated just now" and marks what is new; a tab opens again with its last data; a failed refresh keeps the page.
 * With REFRESH_SHOTS=<dir> it saves screenshots.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi } from "./mockApi";

const SHOTS = process.env.REFRESH_SHOTS || "";
const lead = (n: number, more: object = {}) => ({
  id: `00000000-0000-4000-8000-00000000000${n}`, name: ["", "Asha Verma", "Ravi Teja", "Kiran Rao"][n], phone: "XXXXXX000" + n,
  email: null, score: null, exam_type: null, conversation_id: null, status: "new", home_state: null, hostel_interested: false,
  hostel_interest_at: null, state_captured_at: null, program_interest: "B.Tech CSE", source: "chat_inquiry",
  created_at: `2026-12-2${n}T10:00:00Z`, website: "srubuddy.in",
  metadata: { request_type: "callback", attribution: { page_url: "https://srubuddy.in/", channel: "page" } }, ...more,
});

async function open(page: Page, width = 1360) {
  const server = { leads: [lead(1)], slow: 0, down: false, asked: 0, searches: [] as (string | null)[] };
  await mockApi(page, {
    "/api/v1/admin/stats": (route) => route.fulfill({ json: { total_documents: 0, active_documents: 0,
      total_conversations: 0, total_messages: 0, positive_feedback: 0, negative_feedback: 0 } }),
    "/api/v1/admin/documents": (route) => route.fulfill({ json: { documents: [] } }),
    "/api/v1/admin/feedback": (route) => route.fulfill({ json: { items: [] } }),
    "/api/v1/admin/conversations": (route) => route.fulfill({ json: { conversations: [], total: 0 } }),
    "/api/v1/admin/leads/stats": (route) => route.fulfill({ json: { total_leads: 1, chat_leads: 1,
      calculator_leads: 0, today_leads: 0, enrolled_leads: 0 } }),
    "/api/v1/admin/leads": async (route) => {
      server.asked++;
      server.searches.push(route.request().headers()["x-search"] || new URL(route.request().url()).searchParams.get("search"));
      const items = [...server.leads];
      const down = server.down;
      if (server.slow) await new Promise((r) => setTimeout(r, server.slow));
      await (down ? route.fulfill({ status: 503, json: { detail: "down" } })
        : route.fulfill({ json: { total: items.length, items } })).catch(() => {});
    },
  });
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  return server;
}
const URL_LEADS = "/?tab=leads#sru-ops-9f4a7c2e";

for (const width of [390, 1360]) {
  test(`the first load says data is coming, and Refresh turns, ticks and marks what is new at ${width}px`, async ({ page }) => {
    const server = await open(page, width);
    server.slow = 900;
    await page.goto(URL_LEADS);
    const loading = page.getByText("Loading students…");
    await expect(loading).toBeVisible();
    await expect(page.getByText("No leads found")).toHaveCount(0);
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/first-load-${width}.png` });
    const rows = page.locator("tr.lead-row");
    await expect(rows).toHaveCount(1);
    await expect(loading).toHaveCount(0);

    server.leads = [lead(2), lead(1, { status: "contacted" })];
    server.slow = 300;
    const box = page.locator(".crm-refresh").first();
    await expect(box).toContainText("Updated just now");
    await box.getByRole("button", { name: "Refresh" }).click();
    await expect(box).toHaveAttribute("data-phase", "busy");
    await expect(box).toContainText("Refreshing…");
    await expect(rows).toHaveCount(1);                                 // the old rows stay while it works
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/refreshing-${width}.png` });
    await expect(box).toHaveAttribute("data-phase", "done");
    await expect(box).toContainText("Updated just now · 2 new or changed");
    await expect(box.locator(".crm-tick")).toBeVisible();
    await expect(page.locator("tr.lead-row.crm-new")).toHaveCount(2);
    if (SHOTS) { await page.waitForTimeout(450); await page.screenshot({ path: `${SHOTS}/refreshed-${width}.png` }); }
    await expect(box).not.toHaveAttribute("data-phase", /./);          // and it calms down again
    await expect(box).toContainText("Updated just now");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  });
}

test("nothing changed is said too, and two quick clicks ask once", async ({ page }) => {
  const server = await open(page);
  await page.goto(URL_LEADS);
  await expect(page.locator("tr.lead-row")).toHaveCount(1);
  const before = server.asked;
  server.slow = 300;
  const button = page.locator(".crm-refresh").first().getByRole("button", { name: "Refresh" });
  await button.evaluate((b: HTMLButtonElement) => { b.click(); b.click(); });
  await expect(page.locator(".crm-refresh").first()).toContainText("no changes");
  expect(server.asked).toBe(before + 1);
});

test("a tab opens again with its last data at once, and the newest replaces it", async ({ page }) => {
  const server = await open(page);
  await page.goto(URL_LEADS);
  await expect(page.locator("tr.lead-row")).toHaveCount(1);
  const nav = page.getByRole("complementary", { name: "Admin navigation" });
  await nav.getByRole("button", { name: "Feedback" }).click();
  await expect(page.locator("tr.lead-row")).toHaveCount(0);
  server.leads = [lead(3), lead(1)];
  server.slow = 1500;
  await nav.getByRole("button", { name: "Students" }).click();
  await expect(page.locator("tr.lead-row")).toHaveCount(1, { timeout: 700 });
  await expect(page.locator("tr.lead-row")).toHaveCount(2);
});

test("a failed refresh keeps the rows, says so and can be tried again", async ({ page }) => {
  const server = await open(page);
  await page.goto(URL_LEADS);
  await expect(page.locator("tr.lead-row")).toHaveCount(1);
  server.down = true;
  await page.locator(".crm-refresh").first().getByRole("button", { name: "Refresh" }).click();
  const alert = page.getByRole("alert").filter({ hasText: "Showing earlier results." });
  await expect(alert).toBeVisible();
  await expect(page.locator(".crm-refresh").first()).toContainText("Couldn’t refresh");
  await expect(page.locator("tr.lead-row")).toHaveCount(1);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/failed.png` });
  server.down = false;
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(alert).toHaveCount(0);
});

test("a programme the student only asked about is not shown as chosen", async ({ page }) => {
  const server = await open(page);
  server.leads = [lead(1, { program_interest: "MBA", program_asked: true }), lead(2), lead(3, { program_interest: null })];
  await page.goto(URL_LEADS);
  const rows = page.locator("tr.lead-row");
  await expect(rows.nth(0)).toContainText("Asked about MBA");
  await expect(rows.nth(1).locator(".program-badge")).toHaveText("B.Tech CSE");
  await expect(rows.nth(2).locator(".program-badge")).toHaveCount(0);
});
