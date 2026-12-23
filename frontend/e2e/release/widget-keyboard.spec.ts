/*
 * The chat button on a university page hands the keyboard to the chat (23 December 2026). It used to do so 50 ms after
 * the press, while the chat was still loading. In about 1 of 11 openings on a busy computer the student saw the cursor
 * in the box and the letters went to the website behind.
 */
import { expect, test, type Page } from "@playwright/test";

const WEB = "http://localhost:" + (process.env.E2E_WEB_PORT || 4175);
const BUTTON = '<script src="https://srubuddy.onrender.com/widget.js" data-greeting=""></script>';
test.use({ serviceWorkers: "block" });

/** A university page with the button. The chat's own page arrives only when `chat` is called. */
async function website(page: Page, body = "") {
  let chat = () => {};
  const arrives = new Promise<void>((resolve) => { chat = resolve; });
  await page.route("**/*", async (route) => {
    const url = new URL(route.request().url());
    if (url.hostname === "srubuddy.onrender.com") {
      if (route.request().resourceType() === "document") await arrives;
      const response = await route.fetch({ url: WEB + url.pathname + url.search }).catch(() => null);
      return response ? route.fulfill({ response }).catch(() => {}) : route.abort().catch(() => {});
    }
    if (url.hostname === "admission.sru.edu.in" && route.request().resourceType() === "document")
      return route.fulfill({ contentType: "text/html", body: `<!doctype html><body>${body}${BUTTON}</body>` });
    return route.abort();
  });
  await page.goto("https://admission.sru.edu.in/");
  return chat;
}

const holder = (page: Page) => page.evaluate(() => {
  const at = document.activeElement;
  return (at?.shadowRoot?.activeElement ?? at)?.tagName;
});

test("the chat gets the keyboard when it has loaded, not before", async ({ page }) => {
  const chat = await website(page);
  await page.locator(".launcher").click();
  await expect(page.locator("iframe")).toBeAttached();
  await page.waitForTimeout(400);
  expect(await holder(page)).not.toBe("IFRAME");
  chat();
  await expect.poll(() => holder(page)).toBe("IFRAME");
  const box = page.frameLocator("iframe").getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await box.click();
  await page.keyboard.type("Where is the gym?");
  await expect(box).toHaveValue("Where is the gym?");
});

test("a student who is writing on the website keeps the keyboard", async ({ page }) => {
  const chat = await website(page, '<input aria-label="Search the site">');
  await page.locator(".launcher").click();
  await page.getByLabel("Search the site").click();
  chat();
  await expect(page.frameLocator("iframe").getByRole("textbox").filter({ visible: true }).first()).toBeEnabled();
  await page.waitForTimeout(400);
  await page.keyboard.type("hostel");
  await expect(page.getByLabel("Search the site")).toHaveValue("hostel");
});
