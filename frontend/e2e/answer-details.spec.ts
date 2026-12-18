import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

async function reply(page: Page, path: string, answer: string) {
  let requests = 0;
  await mockApi(page, {
    "/api/v1/agent/profile": route => route.fulfill({ json: { status: "ok", profile: {} } }),
    "/api/v1/agent/stream": route => {
      requests++;
      return route.fulfill({ headers: { "Content-Type": "text/event-stream" }, body: sseAnswer(answer) });
    },
  });
  await page.goto(path);
  if (path === "/") await page.getByRole("button", { name: "Open SRU Buddy AI Assistant" }).click();
  const input = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await input.fill("What can I do on campus?");
  await input.press("Enter");
  const bubble = page.locator(".message-text-bubble.assistant").last();
  await expect(bubble).toContainText(answer.split(" ")[0]);
  return { bubble, requests: () => requests };
}

for (const [path, width] of [["/?mode=widget", 320], ["/", 1100]] as const) {
  test("answer details expand inside the same message " + path, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    const { bubble, requests } = await reply(page, path,
      "You can explore campus at your own pace. • **Sports:** Visit the sports complex. • **Fitness**: Ask about gym hours.\n" +
      "- **Clubs:** Meet a student coordinator.\n\n- **Library:** Find a quiet space to study.\n" +
      "- **Events:** Check the student calendar.\n\nWhich activity interests you?");
    const toggle = bubble.getByRole("button", { name: "Show all (5)" });
    await expect(bubble.locator(".chat-lead")).toContainText("explore campus");
    await expect(toggle).toHaveAttribute("aria-expanded", "false");
    await expect(bubble.locator(".chat-detail-label")).toHaveCount(3);
    await expect(bubble.locator(".chat-followup")).toBeVisible();
    await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });
    await expect(bubble.locator(".chat-answer-details")).toHaveCSS("color-scheme", "dark");
    await toggle.press("Enter");
    await expect(bubble.locator(".chat-detail-label")).toHaveCount(5);
    await expect(bubble.getByText("Check the student calendar.")).toBeVisible();
    expect(await bubble.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    const less = bubble.getByRole("button", { name: "Show less" });
    await expect(less).toHaveAttribute("aria-expanded", "true");
    await less.click();
    await expect(toggle).toBeVisible();
    expect(requests()).toBe(1);
  });
}

test("prices and important conditions stay visible and maps links are usable", async ({ page }) => {
  const { bubble } = await reply(page, "/?mode=widget",
    "Check the charges for your visit.\n- **One:** Example\n- **Two:** Example\n- **Three:** Example\n" +
    "- **Four:** Example\n- **Bus:** ₹100\n\n[Open in Google Maps](https://www.google.com/maps/search/?api=1&query=SR%20University)");
  await expect(bubble.getByText("₹100")).toBeVisible();
  await expect(bubble.locator(".chat-list-toggle")).toHaveCount(0);
  await expect(bubble.getByRole("link", { name: /Open in Google Maps/ }))
    .toHaveAttribute("href", "https://www.google.com/maps/search/?api=1&query=SR%20University");
});

test("a single fact stays a simple sentence", async ({ page }) => {
  const { bubble } = await reply(page, "/?mode=widget", "You can contact Admissions before travelling.");
  await expect(bubble.locator(".chat-paragraph")).toHaveCount(1);
  await expect(bubble.locator("ul,button")).toHaveCount(0);
});

test("a long plain answer separates the lead and next question without losing its wording", async ({ page }) => {
  const prose = "Choose a department before planning your visit. Check with the office that a member of staff can meet you. " +
    "You could also ask whether you can see the labs while classes are in session. Allow time to get back to your bus stop. " +
    "Which department would you like to visit?";
  const { bubble } = await reply(page, "/?mode=widget", prose);
  await expect(bubble.locator(".chat-lead")).toHaveText("Choose a department before planning your visit.");
  await expect(bubble.locator(".chat-followup")).toHaveText("Which department would you like to visit?");
  expect((await bubble.locator(".chat-paragraph").allTextContents()).join(" ")).toBe(prose);
});
