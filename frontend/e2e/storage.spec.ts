/*
 * Finding 9 (Dec 2026 audit): with browser storage blocked (third-party iframe, strict privacy settings) reading
 * localStorage throws a SecurityError, and the widget stayed blank. It must open and keep ONE in-memory session ID
 * for the page; with normal storage the ID is saved and survives a reload.
 */
import { expect, test, type Page, type Request } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

function sessionIdsFrom(page: Page) {
  const ids: string[] = [];
  page.on("request", (req: Request) => {
    const url = new URL(req.url());
    if (!url.hostname.endsWith("api.sru.test")) return;
    const fromHeader = req.headers()["x-session-id"];
    if (fromHeader) ids.push(fromHeader);
    const fromQuery = url.searchParams.get("session_id");
    if (fromQuery) ids.push(fromQuery);
    if (req.method() === "POST") {
      try {
        const body = req.postDataJSON();
        if (body?.session_id) ids.push(body.session_id);
      } catch {
        /* not JSON */
      }
    }
  });
  return ids;
}

// docs/85 (Dec 2026): the first questions are answered at once, with no contact form before them.
async function chat(page: Page, text: string) {
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await box.fill(text);
  await box.press("Enter");
  await expect(page.getByText(`Echo: ${text}`).first()).toBeVisible();
}

async function mockChat(page: Page) {
  await mockApi(page, {
    // synthetic student details: the server keeps them once given (GET returns nothing before that)
    "/api/v1/agent/profile": (route) =>
      route.fulfill({ json: { status: "ok", profile: route.request().method() === "PUT"
        ? { name: "Test Student", phone: "9876543210" } : {} } }),
    "/api/v1/agent/stream": (route, body) =>
      route.fulfill({ status: 200, contentType: "text/event-stream", body: sseAnswer(`Echo: ${body.message}`) }),
  });
}

test("storage blocked: the widget opens and keeps one in-memory session ID", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.addInitScript(() => {
    for (const name of ["localStorage", "sessionStorage"]) {
      Object.defineProperty(window, name, {
        configurable: true,
        get() {
          throw new DOMException("The operation is insecure.", "SecurityError");
        },
      });
    }
  });
  const ids = sessionIdsFrom(page);
  await mockChat(page);
  await page.goto("/");
  await expect(page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first())
    .toBeVisible();   // the widget is not blank
  await chat(page, "hello");
  await chat(page, "what courses are there");
  expect(ids.length).toBeGreaterThanOrEqual(3);
  expect(new Set(ids).size).toBe(1);                                   // one stable ID for the page
  expect(ids[0]).toMatch(/^[0-9a-f-]{36}$/);
  expect(errors.filter((m) => /SecurityError|insecure/i.test(m))).toEqual([]);
});

test("normal storage: the session ID is saved and survives a reload", async ({ page }) => {
  const ids = sessionIdsFrom(page);
  await mockChat(page);
  await page.goto("/");
  await chat(page, "hello");
  const saved = await page.evaluate(() => window.localStorage.getItem("university_ai_session_id"));
  expect(saved).toMatch(/^[0-9a-f-]{36}$/);
  await page.reload();
  await chat(page, "and again");
  expect(new Set(ids)).toEqual(new Set([saved]));
});
