/*
 * Widget header and welcome message (Dec 2026). Students were confused by the profile button ("Student Profile &
 * Settings", which opened "My details"): details are given once in the chat's own form, so the button is gone.
 * The fixed welcome greeting is not an answer, so it has no Copy / Good response / Poor response row.
 * The API is mocked.
 */
import { expect, test } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

test.use({ isMobile: true, hasTouch: true, viewport: { width: 390, height: 760 } });

test("the tiger appears on the launcher and widget header while messages keep the SRU logo", async ({ page }) => {
  await mockApi(page);
  await page.goto("/widget-demo.html");
  const launcher = page.locator(".launcher");
  await expect(launcher.locator("img")).toHaveAttribute("src", /\/sru-buddy-tiger\.webp$/);
  await launcher.click();
  const widget = page.frameLocator("#sru-buddy-panel iframe");
  await expect(widget.locator(".sru-widget-avatar-img")).toHaveAttribute("src", "/sru-buddy-tiger.webp");
  await expect(widget.locator(".assistant-avatar-img").first()).toHaveAttribute("src", "/sru-logo.png");
});

for (const path of ["/?mode=widget", "/"]) {
  test(`new chat shows the short multilingual greeting on ${path}`, async ({ page }) => {
    await mockApi(page);
    await page.goto(path);
    if (path === "/") {
      // The site itself is the full-page chat (docs/112): no landing page or launcher to open first.
      await expect(page.getByRole("button", { name: /register now|get guidance/i })).toHaveCount(0);
      await expect(page.locator(".sru-page")).toBeVisible();
      await expect(page.locator(".sru-page-brand-logo")).toHaveAttribute("src", "/sru-logo.png");
      await expect(page.locator('link[rel="icon"]')).toHaveAttribute("href", "/sru-favicon.png");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toBeEnabled();
      await expect(page.getByRole("heading", { name: "Hi, I’m SRU Buddy" })).toBeVisible();
      await expect(page.locator(".sru-page-languages")).toHaveText("Chat in English, తెలుగు or हिंदी.");
    } else {
      const greeting = page.locator(".message-text-bubble.assistant").filter({ visible: true }).first();
      await expect(greeting.locator(".chat-paragraph")).toHaveText([
        "Hi! 👋 I'm SRU Buddy,",
        "your AI companion at a Next-Gen Living and Learning Campus.",
        "Ask me anything: in English, తెలుగు or हिंदी.",
      ]);
    }
    await expect(page.getByText("Quick start").first()).toBeVisible();
  });
}

test("widget header has no profile button and the welcome greeting has no copy or rating buttons", async ({ page }) => {
  await mockApi(page, {
    "/api/v1/agent/language-preferences": (route) =>
      route.fulfill({ json: { status: "ok", preferences: { preferred_language: "en", preferred_script: "Latn",
        auto_language_switch: true, language_lock: false, onboarding: "done" } } }),
  });
  await page.goto("/?mode=widget");

  const header = page.locator(".sru-widget-header");
  await expect(header.getByRole("button", { name: "Close" })).toBeVisible();
  await expect(header.getByRole("button", { name: "Fee Calculator" })).toBeVisible();
  await expect(header.getByRole("button", { name: "Reset Chat" })).toBeVisible();
  await expect(header.getByRole("button", { name: /profile|my details/i })).toHaveCount(0);
  await expect(header.locator(".sru-widget-hdr-btn")).toHaveCount(4); // language, calculator, reset, close

  await expect(page.getByText("Quick start").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy message" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Good response" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Poor response" })).toHaveCount(0);
});

test("an explicit typed restart clears the old course and does not submit another question", async ({ page }) => {
  let sent = 0;
  await mockApi(page, {
    "/api/v1/agent/stream": route => {
      sent++;
      return route.fulfill({ headers: { "Content-Type": "text/event-stream" }, body: sseAnswer("Previous course") });
    },
  });
  await page.goto("/?mode=widget");
  const input = page.getByRole("textbox").first();
  await input.fill("Mechanical Engineering");
  await input.press("Enter");
  await expect(page.getByText("Previous course")).toBeVisible();
  await expect(input).toBeEnabled();
  await input.fill("no start the convo new");
  await input.press("Enter");
  await expect(page.getByText("Previous course")).toHaveCount(0);
  expect(sent).toBe(1);
});
