import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

/*
 * Google Analytics runs on the student chat at srubuddy.in and nowhere else (docs/124-google-analytics.md). The dev
 * server answers for the real addresses here, and Google's file is a stand-in: nothing reaches Google.
 */
const HERE = `http://localhost:${process.env.E2E_PORT || 4174}`;
const STAFF = "#sru-ops-9f4a7c2e";
const CHAT = "00000000-0000-4000-8000-000000000001";

/** Opens an address like a visitor and returns the addresses asked of Google. */
async function visit(page: Page, address: string, { google = "/* stand-in */", robot = false } = {}) {
  const asked: string[] = [];
  if (!robot) await page.addInitScript(() => Object.defineProperty(Navigator.prototype, "webdriver", { get: () => false }));
  // Browsers offer randomUUID on https only; the stand-in for the real address is http.
  await page.addInitScript(() => {
    crypto.randomUUID ??= () => "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
      (Number(c) ^ (crypto.getRandomValues(new Uint8Array(1))[0] & (15 >> (Number(c) / 4)))).toString(16)) as `${string}-${string}-${string}-${string}-${string}`;
  });
  await page.context().route(/^https?:\/\/(?:(?:www\.|crm\.)?srubuddy\.in|srubuddy\.onrender\.com)\//, async (route) => {
    const url = new URL(route.request().url());
    await route.fulfill({ response: await route.fetch({ url: HERE + url.pathname + url.search }) });
  });
  await page.context().route(/^https:\/\/[^/]*google(?:tagmanager|-analytics)\.com\//, (route) => {
    asked.push(route.request().url());
    return google ? route.fulfill({ contentType: "text/javascript", body: google }) : route.abort("blockedbyclient");
  });
  await mockApi(page, {
    "/api/v1/agent/stream": (r, body) => r.fulfill({ contentType: "text/event-stream", body: sseAnswer(`Received: ${body.message}`) }),
    "/api/v1/crm-auth/mode": (r) => r.fulfill({ json: { email: false } }),
  });
  await page.goto(address);
  return asked;
}

/** What Google's file would read: the commands on window.dataLayer. */
const commands = (page: Page) => page.evaluate(() =>
  ((window as any).dataLayer || []).map((c: any) => [Object.prototype.toString.call(c), ...Array.from(c)].map((v) => v instanceof Date ? "a date" : v)));

/** Google's automatic counters as they are in the real file (29 Dec 2026): they read the address bar themselves. */
const COUNTERS = `window.googleSaw = [];
  for (const name of ["pushState", "replaceState"]) {
    const real = history[name];
    history[name] = function () { real.apply(history, arguments); googleSaw.push("page view " + location.href); };
  }
  for (const name of ["popstate", "hashchange"]) addEventListener(name, () => {
    googleSaw.push(name + " " + location.href); sessionStorage.setItem("google_saw", location.href); });
  document.addEventListener("change", (e) => googleSaw.push("form " + e.target.form?.action), true);
  window.googleReady = true;`;
const googleSaw = (page: Page) => page.evaluate(() => (window as any).googleSaw as string[]);

const composer = (page: Page) => page.getByRole("textbox", { name: "Ask SRU Buddy" });

test.afterEach(({ context }) => context.unrouteAll({ behavior: "ignoreErrors" }));

test("a student's visit to srubuddy.in is counted, once, without private parts of the address", async ({ page }) => {
  const asked = await visit(page, `http://srubuddy.in/?utm_source=instagram&gclid=click&chat=${CHAT}&name=Test#s=c2VjcmV0`);
  await expect(composer(page)).toBeVisible();
  await expect.poll(() => asked).toEqual(["https://www.googletagmanager.com/gtm.js?id=GTM-KQBQ8X4K"]);
  expect(await commands(page)).toEqual([
    ["[object Arguments]", "consent", "default",
      { ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "granted" }],
    ["[object Arguments]", "set", { page_location: "http://srubuddy.in/?utm_source=instagram&gclid=click", page_referrer: "" }],
    ["[object Arguments]", "js", "a date"],
  ]);
});

test("nothing a student types is handed to Google", async ({ page }) => {
  await visit(page, "http://srubuddy.in/");
  await composer(page).fill("My name is Test Student, 9000000001");
  await composer(page).press("Enter");
  await expect(page.getByText("Received: My name is Test Student")).toBeVisible();
  const given = JSON.stringify(await commands(page));
  expect(given).not.toMatch(/Test Student|9000000001|00000000-0000/);
  expect((await commands(page)).length).toBe(3);
});

for (const [name, address] of [
  ["the staff console", "http://crm.srubuddy.in/"],
  ["the old staff address", `http://srubuddy.in/${STAFF}`],
  ["a private staff link", `http://srubuddy.in/${STAFF}?ticket=${"x".repeat(43)}`],
  ["the widget", "http://srubuddy.in/?mode=widget&host_page=https%3A%2F%2Fsru.edu.in%2F"],
  ["another address of the site", "http://srubuddy.onrender.com/"],
  ["a developer's machine", "/"],
]) {
  test(`${name} does not load Google`, async ({ page }) => {
    const asked = await visit(page, address);
    await expect(page.locator("#root > *").first()).toBeVisible();
    expect(await commands(page)).toEqual([]);
    expect(asked).toEqual([]);
  });
}

for (const [name, wish] of [
  ["Do Not Track", () => Object.defineProperty(Navigator.prototype, "doNotTrack", { get: () => "1" })],
  ["Global Privacy Control", () => Object.defineProperty(Navigator.prototype, "globalPrivacyControl", { get: () => true })],
  ["a tab staff use", () => sessionStorage.setItem("sru_staff_mode", "1")],
] as [string, () => void][]) {
  test(`${name}: the chat works and Google is not loaded`, async ({ page }) => {
    await page.addInitScript(wish);
    const asked = await visit(page, "http://srubuddy.in/");
    await expect(composer(page)).toBeVisible();
    expect(await commands(page)).toEqual([]);
    expect(asked).toEqual([]);
  });
}

test("an automated browser is not a visitor", async ({ page }) => {
  const asked = await visit(page, "http://srubuddy.in/", { robot: true });
  await expect(composer(page)).toBeVisible();
  expect(asked).toEqual([]);
});

test("Google's automatic counters never see the chat id or a shared chat", async ({ page }) => {
  await visit(page, `http://srubuddy.in/?utm_source=instagram&chat=${CHAT}#s=c2VjcmV0`, { google: COUNTERS });
  await page.waitForFunction(() => (window as any).googleReady);
  await composer(page).fill("Where is SRU?");
  await composer(page).press("Enter");
  await expect(page.getByText("Received: Where is SRU?")).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`chat=${CHAT}$`));             // the address still names the chat, for a refresh
  await composer(page).fill("And the hostel?");
  await composer(page).blur();
  await page.evaluate(() => { location.hash = "s=c2VjcmV0"; });           // a shared link pasted into the open tab
  await expect(page).toHaveURL(new RegExp(`chat=${CHAT}$`));
  expect(await googleSaw(page)).toEqual(["form http://srubuddy.in/"]);
});

test("a staff link opened in a student's tab starts again without Google", async ({ page }) => {
  const asked = await visit(page, "http://srubuddy.in/", { google: COUNTERS });
  await page.waitForFunction(() => (window as any).googleReady);
  await page.evaluate((hash) => { location.hash = hash; }, `${STAFF}?ticket=${"x".repeat(43)}`);
  await page.waitForFunction(() => !(window as any).googleReady);
  await expect(page.getByRole("heading").first()).toBeVisible();
  expect(await commands(page)).toEqual([]);
  expect(await page.evaluate(() => sessionStorage.getItem("google_saw"))).toBeNull();
  expect(asked).toHaveLength(1);
  await expect(composer(page)).toHaveCount(0);
});

test("the chat answers when a browser or network blocks Google", async ({ page }) => {
  const asked = await visit(page, "http://srubuddy.in/", { google: "" });
  await composer(page).fill("Where is SRU?");
  await composer(page).press("Enter");
  await expect(page.getByText("Received: Where is SRU?")).toBeVisible();
  expect(asked).toHaveLength(1);
});
