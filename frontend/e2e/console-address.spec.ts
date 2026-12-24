import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

/*
 * crm.srubuddy.in opens the staff console (docs/118). It is the same site as srubuddy.in, so both names are answered
 * by the dev server here. The slug is the default one of utils/surface.ts.
 */
const OLD = "/#sru-ops-9f4a7c2e";

async function serve(page: Page, { ready = true, more = {} }: { ready?: boolean; more?: Parameters<typeof mockApi>[1] } = {}) {
  const here = `http://localhost:${process.env.E2E_PORT || 4174}`;
  await page.context().route(/^https?:\/\/(?:www\.|crm\.)?srubuddy\.in\//, async (route) => {
    const url = new URL(route.request().url());
    if (!ready && url.hostname === "crm.srubuddy.in") return route.abort("namenotresolved");
    const response = await route.fetch({ url: here + url.pathname + url.search });
    await route.fulfill({ response });
  });
  await mockApi(page, {
    "/api/v1/admin/crm/permissions": (r) => r.fulfill({ json: { actor: "Shared admin", private: false, cleanup: false } }),
    "/api/v1/agent/stream": (r, body) => r.fulfill({ contentType: "text/event-stream", body: sseAnswer(`Received: ${body.message}`) }),
    "/api/v1/crm-auth/mode": (r) => r.fulfill({ json: { email: false } }),
    ...more,
  });
}

// "Open student chat" opens a second tab. Whatever it still loads when a test is over is not part of the test.
test.afterEach(({ context }) => context.unrouteAll({ behavior: "ignoreErrors" }));

const signIn = (page: Page) => page.getByRole("heading", { name: "Sign in" });

test("the console's address opens the sign-in page, for staff and not for search engines", async ({ page }) => {
  await serve(page);
  await page.goto("http://crm.srubuddy.in/");
  await expect(signIn(page)).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toHaveCount(0);
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex");
  const opened = page.context().waitForEvent("page");
  await page.getByRole("button", { name: "Back to student chat" }).click();
  await expect(await opened).toHaveURL("https://srubuddy.in/");
  await expect(signIn(page)).toBeVisible();
});

const staff = { actor: "staff", role: "Admin", owner: false, permissions: ["reports", "chats"], private: false, cleanup: false };
const byEmail = {
  "/api/v1/crm-auth/mode": (r) => r.fulfill({ json: { email: true } }),
  "/api/v1/crm-auth/login": (r) => r.fulfill({ json: { ...staff, token: "crm1_" + "y".repeat(43), expires: new Date(Date.now() + 600_000).toISOString() } }),
  "/api/v1/admin/crm/permissions": (r) => r.fulfill({ json: staff }),
} satisfies Parameters<typeof mockApi>[1];

async function signInByEmail(page: Page) {
  await page.getByLabel("Email").fill("staff@example.org");
  await page.getByLabel("Password", { exact: true }).fill("a".repeat(24));
  await page.getByLabel("Authenticator code").fill("123456");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
}

test("a copied chat link opens that chat after the email sign-in", async ({ page }) => {
  const asked: string[] = [];
  const id = "11111111-1111-4111-8111-111111111111";
  await serve(page, { more: { ...byEmail, [`/api/v1/admin/conversations/${id}`]: (r) => {
    asked.push(id);
    return r.fulfill({ json: { id, title: "Hostel question", messages: [], created_at: "2026-12-24T05:00:00Z", updated_at: "2026-12-24T05:00:00Z" } });
  } } });
  await page.goto(`http://crm.srubuddy.in/?tab=chats&cid=${id}`);
  await signInByEmail(page);
  await expect(page.getByRole("heading", { name: "Student chats", level: 1 })).toBeVisible();
  await expect.poll(() => asked.length).toBeGreaterThan(0);
  // The student chat opens beside the console, which stays signed in.
  const opened = page.context().waitForEvent("page");
  await page.getByRole("button", { name: "Open student chat" }).click();
  await expect(await opened).toHaveURL("https://srubuddy.in/");
  await expect(page.getByRole("heading", { name: "Student chats", level: 1 })).toBeVisible();
});

test("a link from a staff email keeps its code when the old address opens it", async ({ page }) => {
  const ticket = "x".repeat(43);
  await serve(page, { more: { ...byEmail, "/api/v1/crm-auth/link": (r, body) => {
    expect(body).toEqual({ token: ticket });
    return r.fulfill({ json: { kind: "invite", secret: "EXAMPLE" } });
  } } });
  await page.goto(`http://srubuddy.in${OLD}?ticket=${ticket}`);
  await expect(page.getByText("EXAMPLE", { exact: true })).toBeVisible();
  await page.waitForTimeout(800);        // longer than the new address needs to answer
  expect(new URL(page.url()).hostname).toBe("srubuddy.in");
  await expect(page.getByText("EXAMPLE", { exact: true })).toBeVisible();
});

test("a reset on the CRM domain keeps the ticket out of requests and clears the fragment", async ({ page }) => {
  const ticket = "z".repeat(43);
  const exposed: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes(ticket)) exposed.push(request.resourceType());
  });
  await serve(page, { more: { ...byEmail, "/api/v1/crm-auth/link": (r, body) => {
    expect(body).toEqual({ token: ticket });
    return r.fulfill({ json: { kind: "reset", secret: null } });
  } } });
  await page.goto(`http://crm.srubuddy.in/#?ticket=${ticket}`);
  await expect(page.getByRole("heading", { name: "Reset your password" })).toBeVisible();
  await expect(page).toHaveURL("http://crm.srubuddy.in/");
  expect(exposed).toEqual([]);
});

test("the old link leads to the new address and keeps the chosen tab", async ({ page }) => {
  await serve(page);
  await page.goto(`http://srubuddy.in/?tab=leads${OLD.slice(1)}`);
  await expect(page).toHaveURL("https://crm.srubuddy.in/?tab=leads");
  // The stand-in server speaks plain http, so an https page cannot ask it which sign-in is on. The staff page is enough.
  await expect(page.getByRole("heading", { name: "Staff workspace" })).toBeVisible();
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
