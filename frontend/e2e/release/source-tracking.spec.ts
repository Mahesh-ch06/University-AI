/*
 * Which website did this chat come from? (SRU, 23 December 2026: chats of srubuddy.in were listed under "Unknown".)
 * The real widget and page run under the real addresses, against the real backend and PostgreSQL. Each student writes
 * one message; then the dashboard's own report, chat list and leads must name the website, whatever the browser hides.
 * No request leaves this machine: the addresses below are answered by the two local servers.
 */
import { expect, test, type BrowserContext, type Page } from "@playwright/test";

const WEB = "http://localhost:" + (process.env.E2E_WEB_PORT || 4175);
const API = "http://127.0.0.1:" + (process.env.E2E_API_PORT || 8099);
const LIVE_API = "https://university-ai-luwe.onrender.com";
const CHAT_PAGES = ["srubuddy.in", "www.srubuddy.in", "srubuddy.onrender.com", "university-ai-companion.vercel.app"];
const BUTTON = '<script src="https://srubuddy.onrender.com/widget.js" data-greeting="" data-placement="sru-srbuddy-widget"></script>';
const FRAME = '<iframe src="https://srubuddy.onrender.com/?mode=widget" width="420" height="640"></iframe>';

test.use({ serviceWorkers: "block" });

/** Answers the real addresses from the local servers; `site` is the HTML of the university page. */
async function internet(context: BrowserContext, site = BUTTON, headers: Record<string, string> = {}) {
  await context.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    const to = CHAT_PAGES.includes(url.hostname) ? WEB : [API, LIVE_API].includes(url.origin) ? API : "";
    if (to) {
      const response = await route.fetch({ url: to + url.pathname + url.search }).catch(() => null);
      return response ? route.fulfill({ response }).catch(() => {}) : route.abort().catch(() => {});
    }
    if (url.hostname.endsWith("sru.edu.in") && route.request().resourceType() === "document")
      return route.fulfill({ contentType: "text/html", headers, body: "<!doctype html><body>" + site + "</body>" });
    return route.abort();
  });
}

async function ask(page: Page, text: string) {
  const inside = await page.locator("iframe").count();
  const chat = inside ? page.frameLocator("iframe").first() : page;
  const box = chat.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await expect(box).toBeEnabled();
  await box.click(); // as a student does: a script cannot move the keyboard into another site's frame reliably
  await expect(box).toBeFocused(); // a script types at once, and the browser hands the keyboard over a moment later
  await page.keyboard.type(text);
  await expect(box).toHaveValue(text);
  await page.keyboard.press("Enter");
  await expect(chat.getByText(text, { exact: true }).first()).toBeVisible();
  await expect(chat.locator("[data-role=assistant]").last()).toContainText(/\w{3}/);
}

type Row = { label: string; opened: number; chats: number; leads: number };

async function dashboard(page: Page, path: string) {
  const response = await page.request.get(API + "/api/v1/admin/" + path, {
    headers: { "X-Admin-Key": process.env.SRU_RELEASE_TEST_KEY! },
  });
  expect(response.ok(), path).toBeTruthy();
  return response.json();
}

async function sources(page: Page): Promise<Record<string, Row>> {
  const report = await dashboard(page, "crm/report?group=host");
  return Object.fromEntries(report.sources.map((row: Row) => [row.label, row]));
}

const hide = {
  "Do Not Track": () => Object.defineProperty(navigator, "doNotTrack", { value: "1" }),
  "Global Privacy Control": () => Object.defineProperty(navigator, "globalPrivacyControl", { value: true }),
  "blocked storage": () => {
    for (const store of ["localStorage", "sessionStorage"])
      Object.defineProperty(window, store, { get: () => { throw new DOMException("blocked", "SecurityError"); } });
  },
  "a tab where staff signed in": () => sessionStorage.setItem("university_ai_admin_key", "example"),
} as const;

type Student = { from: string; url: string; site?: string; headers?: Record<string, string>; hides?: keyof typeof hide;
  setup?: (context: BrowserContext) => Promise<void> };

const blocker = (context: BrowserContext) => context.route("**/api/v1/engagement", (route) => route.abort());
/** A page opened before visits were tracked sends its address with a message, and nothing about a visit. */
const olderCopy = async (context: BrowserContext) => {
  await blocker(context);
  await context.route("**/api/v1/agent/stream", (route) => {
    const body = route.request().postDataJSON();
    delete body.attribution?.visit_id;
    return route.fallback({ postData: JSON.stringify(body) });
  });
};

const students: Record<string, Student> = {
  "the full page": { from: "srubuddy.in", url: "https://srubuddy.in/" },
  "the full page, Do Not Track": { from: "srubuddy.in", url: "https://srubuddy.in/", hides: "Do Not Track" },
  "the full page, Global Privacy Control": { from: "srubuddy.in", url: "https://srubuddy.in/", hides: "Global Privacy Control" },
  "the full page, blocked storage": { from: "srubuddy.in", url: "https://srubuddy.in/", hides: "blocked storage" },
  "the full page, staff tab": { from: "srubuddy.in", url: "https://srubuddy.in/", hides: "a tab where staff signed in" },
  "the full page, visit signals blocked": { from: "srubuddy.in", url: "https://srubuddy.in/", setup: blocker },
  "the full page, open since before an update": { from: "srubuddy.in", url: "https://srubuddy.in/", setup: olderCopy },
  "the Render address": { from: "srubuddy.onrender.com", url: "https://srubuddy.onrender.com/" },
  "the first address": { from: "university-ai-companion.vercel.app", url: "https://university-ai-companion.vercel.app/" },
  "the button on the admission site": { from: "admission.sru.edu.in", url: "https://admission.sru.edu.in/" },
  "the button on the main site": { from: "www.sru.edu.in", url: "https://www.sru.edu.in/admissions/" },
  "the button, Global Privacy Control": { from: "admission.sru.edu.in", url: "https://admission.sru.edu.in/", hides: "Global Privacy Control" },
  "a plain frame that names no page": { from: "www.sru.edu.in", url: "https://www.sru.edu.in/", site: FRAME,
    headers: { "Referrer-Policy": "no-referrer" } },
};

// Visits are counted from the first recorded one, so an empty database has to see one before a hidden visit counts.
test.beforeAll(async ({ request }) => {
  const origin = "https://srubuddy.onrender.com";
  const event = { id: crypto.randomUUID(), kind: "seen",
    attribution: { channel: "page", page_url: origin + "/", visit_id: crypto.randomUUID() } };
  const sent = await request.post(API + "/api/v1/engagement", { headers: { origin }, data: { events: [event] } });
  expect(sent.status()).toBe(204);
});

for (const [name, student] of Object.entries(students)) {
  test(`${name}: the chat is counted under ${student.from}`, async ({ page, context }) => {
    await internet(context, student.site, student.headers);
    if (student.hides) await context.addInitScript(hide[student.hides]);
    await student.setup?.(context);
    const signals: number[] = [];
    page.on("response", (r) => { if (r.url().endsWith("/engagement")) signals.push(r.status()); });
    const before = await sources(page);
    await page.goto(student.url);
    if (student.site === undefined && !CHAT_PAGES.includes(new URL(student.url).hostname))
      await page.locator(".launcher").click();
    await ask(page, "Where is the gym?");
    const grew = async () => {
      const after = await sources(page);
      return Object.fromEntries(Object.values(after).map((row) => {
        const old = before[row.label] ?? { opened: 0, chats: 0 };
        return [row.label, [row.opened - old.opened, row.chats - old.chats]];
      }).filter(([, [opened, chats]]) => opened || chats));
    };
    await expect.poll(grew).toEqual({ [student.from]: [1, 1] });
    if (!student.setup) {
      const followed = !student.site && (!student.hides || student.hides === "blocked storage");
      if (followed) expect(signals.length).toBeGreaterThan(0); // an ordinary visit is followed from the start
      expect(signals.filter((status) => status !== 204)).toEqual([]);
    }
    const list = await dashboard(page, "conversations?page_size=100&website=" + student.from);
    expect(list.conversations[0].website).toBe(student.from);
    expect(list.total).toBe((before[student.from]?.chats ?? 0) + 1);
  });
}
