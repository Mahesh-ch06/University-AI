import { expect, test } from "@playwright/test";
import { API, mockApi } from "./mockApi";

for (const url of ["/widget", "/?mode=widget"]) {
  test("preloading " + url + " does not record an open and a reopen preserves the visit", async ({ page }) => {
    const events: { kind: string; attribution: { visit_id: string; page_url: string } }[] = [];
    await mockApi(page, {
      "/api/v1/engagement": (route, body) => {
        events.push(...body.events);
        return route.fulfill({ status: 204 });
      },
    });
    await page.route("**/admissions", (route) =>
      route.fulfill({
        contentType: "text/html",
        body:
          '<body><script src="/widget.js" data-greeting="" data-api-base="' +
          API +
          '" data-app-url="' +
          url +
          '"></script></body>',
      }),
    );
    await page.goto("/admissions");
    const launcher = page.locator(".launcher");
    await launcher.hover();
    await expect.poll(() => events.some((e) => e.kind === "seen")).toBeTruthy();
    await expect(page.frameLocator("iframe").locator(".sru-widget-container")).toBeAttached();
    const opens = () => events.filter((e) => e.kind === "open");
    expect(opens()).toHaveLength(0);
    await launcher.click();
    await expect.poll(() => opens().length).toBe(1);
    await launcher.click();
    await expect.poll(() => events.some((e) => e.kind === "close")).toBeTruthy();
    await launcher.click();
    await expect.poll(() => opens().length).toBe(2);
    expect(events.filter((e) => e.kind === "launcher")).toHaveLength(2);
    expect(new Set(events.map((e) => e.attribution.visit_id)).size).toBe(1);
    expect(opens()[0].attribution.page_url).toMatch(/\/admissions$/);
  });
}
test("Today is fixed, History uses IST, and shared credentials have no cleanup button", async ({ page }) => {
  const seen: URLSearchParams[] = [];
  const total = { label: "Total", opened: 4, clicked: 2, leads: 1, chats: 3, active: 1, clicks: 2, opens: 5 };
  await mockApi(page, {
    "/api/v1/admin/crm/permissions": (r) =>
      r.fulfill({ json: { actor: "Shared admin", private: false, cleanup: false } }),
    "/api/v1/admin/live-requests": (r) => r.fulfill({ json: { requests: [] } }),
    "/api/v1/admin/crm/report": (r) => {
      const q = new URL(r.request().url()).searchParams;
      seen.push(q);
      const start = q.get("start") + "T00:00:00+05:30",
        end = q.get("end") + "T09:00:00+05:30";
      return r.fulfill({
        json: {
          start,
          end,
          total,
          as_of: end,
          tracking: true,
          tracking_since: start,
          series: [],
          actions: [],
          sources: [],
          work: {},
          funnel: {},
        },
      });
    },
  });
  await page.setViewportSize({ width: 360, height: 820 });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/#sru-ops-9f4a7c2e");
  await expect(page.locator(".crm-kpis strong")).toHaveText(["4", "2", "3", "1", "1"]);
  expect(seen.at(-1)?.get("start")).toBe(seen.at(-1)?.get("end"));
  await expect(page.getByRole("button", { name: "Yesterday" })).toHaveCount(0);
  await page.getByRole("button", { name: "More +" }).click();
  await page.getByRole("button", { name: "Sources & reports" }).click();
  await page.getByRole("button", { name: "Last 7 days" }).click();
  await expect
    .poll(() => Date.parse(seen.at(-1)!.get("end")!) - Date.parse(seen.at(-1)!.get("start")!))
    .toBe(6 * 86400000);
  await page.getByRole("button", { name: "More +" }).click();
  await page.getByRole("button", { name: "Data controls" }).click();
  await expect(page.getByText(/Cleanup is locked/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete permanently" })).toHaveCount(0);
});

test("a chat without a saved page is named by what is known, never as Unknown, and its number opens the list", async ({ page }) => {
  const metric = (label: string, opened: number, chats: number, leads: number) => ({
    label, opened, clicked: opened, leads, chats, active: 0, clicks: opened, opens: opened });
  const listed: (string | null)[] = [];
  await mockApi(page, {
    "/api/v1/admin/crm/permissions": (r) =>
      r.fulfill({ json: { actor: "Shared admin", private: false, cleanup: false } }),
    "/api/v1/admin/live-requests": (r) => r.fulfill({ json: { requests: [] } }),
    "/api/v1/admin/crm/sites": (r) => r.fulfill({ json: ["www.sru.edu.in", "Before tracking started"] }),
    "/api/v1/admin/conversations": (r) => {
      listed.push(new URL(r.request().url()).searchParams.get("website"));
      return r.fulfill({ json: { total: 0, page: 1, page_size: 50, conversations: [] } });
    },
    "/api/v1/admin/crm/report": (r) => {
      const q = new URL(r.request().url()).searchParams;
      const start = q.get("start") + "T00:00:00+05:30",
        end = q.get("end") + "T23:00:00+05:30";
      return r.fulfill({ json: { start, end, total: metric("Total", 2, 16, 1), as_of: end, tracking: true,
        tracking_since: start, series: [], actions: [], work: {}, funnel: {},
        sources: [metric("www.sru.edu.in", 2, 2, 1), metric("Before tracking started", 0, 14, 0)] } });
    },
  });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/#sru-ops-9f4a7c2e");
  const row = (label: string) => page.locator(".crm-source", { hasText: label });
  const counts = (label: string) => row(label).locator("[data-title]");
  await expect(counts("www.sru.edu.in")).toHaveText(["2", "2", "2", "1"]);
  const earlier = row("Before tracking started");
  await expect(counts("Before tracking started")).toHaveText(["—", "—", "14", "0"]); // not counted is not zero
  await expect(earlier).toContainText("Saved before visits were tracked.");
  await expect(page.getByText("Unknown")).toHaveCount(0);
  await earlier.getByRole("button", { name: "14" }).click();
  await expect.poll(() => listed.at(-1)).toBe("Before tracking started");
  const picker = page.getByRole("combobox", { name: /website/i });
  await expect(picker).toHaveValue("Before tracking started");
  await picker.selectOption("");
  await expect.poll(() => listed.at(-1)).toBeNull();
});

test("an administrator must preview the impact, type the count and enter a fresh code", async ({ page }) => {
  const calls: unknown[] = [];
  const scope = { resource: "chats", reason: "retention", before: "2025-01-01", conversation_id: null };
  const id = "21791066-a10a-4a29-bbed-707fa60b8f44";
  const counts = { conversations: 2, messages: 8 };
  const phrase = "DELETE 2 CHATS";
  await mockApi(page, {
    "/api/v1/admin/crm/permissions": (route) =>
      route.fulfill({ json: { actor: "test", private: true, cleanup: true } }),
    "/api/v1/admin/crm/cleanup/preview": (route, body) => {
      calls.push(body);
      return route.fulfill({ json: { id, counts, phrase, token: "example", protected: 1,
        expires: new Date(Date.now() + 300000).toISOString() } });
    },
    "/api/v1/admin/crm/cleanup/confirm": (route, body) => {
      calls.push(body);
      return route.fulfill({ json: { id, counts, outcome: "committed" } });
    },
  });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/?tab=cleanup#sru-ops-9f4a7c2e");
  await page.getByLabel("Record type").selectOption("chats");
  await page.getByLabel("Before midnight IST on").fill(scope.before);
  const submit = page.getByRole("button", { name: "Delete permanently" });
  await expect(submit).toHaveCount(0);
  await page.getByRole("button", { name: "Preview impact" }).click();
  await expect(submit).toBeDisabled();
  await page.getByLabel("Type DELETE").fill("DELETE 1 CHATS");
  await page.getByLabel("Authenticator code").fill("000000");
  await expect(submit).toBeDisabled();
  expect(calls).toEqual([scope]);
  await page.getByLabel("Type DELETE").fill(phrase);
  await submit.click();
  await expect(page.getByText("Deletion confirmed in PostgreSQL")).toBeVisible();
  expect(calls).toEqual([scope, { id, scope, token: "example", code: "000000", phrase }]);
});

test("a widget with tracking turned off sends no engagement on open", async ({ page }) => {
  let events = 0;
  await mockApi(page, {
    "/api/v1/engagement": (route) => {
      events++;
      return route.fulfill({ status: 204 });
    },
  });
  await page.route("**/optout", (route) => route.fulfill({
    contentType: "text/html",
    body: '<body><script src="/widget.js" data-tracking="false" data-greeting="" data-api-base="' +
      API + '" data-app-url="/?mode=widget"></script></body>',
  }));
  await page.goto("/optout");
  await page.locator(".launcher").click();
  await expect(page.frameLocator("iframe").locator(".sru-widget-container")).toBeVisible();
  await page.locator(".launcher").click();
  expect(events).toBe(0);
});
