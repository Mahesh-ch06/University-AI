import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

/*
 * crm.srubuddy.in opens the staff console (docs/118). It is the same site as srubuddy.in, so both names are answered
 * by the dev server here. The slug is the default one of utils/surface.ts.
 */
const OLD = "/#sru-ops-9f4a7c2e";

async function serve(page: Page, { ready = true } = {}) {
  const here = `http://localhost:${process.env.E2E_PORT || 4174}`;
  await page.route(/^https?:\/\/(?:www\.|crm\.)?srubuddy\.in\//, async (route) => {
    const url = new URL(route.request().url());
    if (!ready && url.hostname === "crm.srubuddy.in") return route.abort("namenotresolved");
    const response = await route.fetch({ url: here + url.pathname + url.search });
    await route.fulfill({ response });
  });
  await mockApi(page, {
    "/api/v1/admin/crm/permissions": (r) => r.fulfill({ json: { actor: "Shared admin", private: false, cleanup: false } }),
    "/api/v1/agent/stream": (r, body) => r.fulfill({ contentType: "text/event-stream", body: sseAnswer(`Received: ${body.message}`) }),
  });
}

const signIn = (page: Page) => page.getByRole("heading", { name: "Sign in" });

test("the console's address opens the sign-in page, for staff and not for search engines", async ({ page }) => {
  await serve(page);
  await page.goto("http://crm.srubuddy.in/");
  await expect(signIn(page)).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toHaveCount(0);
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex");
  await page.getByRole("button", { name: "Back to student chat" }).click();
  await expect(page).toHaveURL("https://srubuddy.in/");
  await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toBeVisible();
});

test("the old link leads to the new address and keeps the chosen tab", async ({ page }) => {
  await serve(page);
  await page.goto(`http://srubuddy.in/?tab=leads${OLD.slice(1)}`);
  await expect(page).toHaveURL("https://crm.srubuddy.in/?tab=leads");
  await expect(signIn(page)).toBeVisible();
});

test("the old link still works while the new address does not answer", async ({ page }) => {
  await serve(page, { ready: false });
  const asked = page.waitForEvent("requestfailed", (r) => r.url().startsWith("https://crm.srubuddy.in/favicon.svg"));
  await page.goto(`http://srubuddy.in${OLD}`);
  await asked;
  await expect(signIn(page)).toBeVisible();
  await expect(page).toHaveURL(`http://srubuddy.in${OLD}`);
});

test("students on srubuddy.in never meet the console's address", async ({ page }) => {
  await serve(page);
  const asked: string[] = [];
  page.on("request", (r) => asked.push(new URL(r.url()).hostname));
  await page.goto("https://srubuddy.in/");
  await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toBeVisible();
  expect(asked).not.toContain("crm.srubuddy.in");
});
