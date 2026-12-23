import { expect, test, type Page } from "@playwright/test";
import { WELCOME_QUICK_ACTIONS } from "../src/data/welcomeQuickActions";
import { mockApi, sseAnswer } from "./mockApi";

const tiles = [...WELCOME_QUICK_ACTIONS, {
  id: "campus", icon: "building", title: "Explore Campus", badge: "Discover", prompt: "Show me campus life",
}];

async function openChat(page: Page) {
  await mockApi(page, {
    "/api/v1/agent/welcome-actions": route => route.fulfill({ json: { items: tiles } }),
    "/api/v1/agent/stream": (route, body) => route.fulfill({
      contentType: "text/event-stream", body: sseAnswer(`Received: ${body.message}`),
    }),
  });
  await page.goto("/");
  await expect(page.getByRole("button", { name: /Explore Campus/ })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

test.use({ hasTouch: true, reducedMotion: "reduce" });

const viewports = [
  [320, 568], [350, 625], [360, 740], [365, 786], [375, 667], [381, 701], [390, 844], [412, 915],
  [559, 850], [560, 800], [768, 1024], [1024, 768], [1366, 768],
];

for (const [width, height] of viewports) {
  test(`full-page chat at ${width}×${height} keeps Quick Start and typing controls usable`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await openChat(page);
    const buttons = page.locator(".welcome-action-tile");
    await expect(buttons).toHaveCount(6);
    const positions = await buttons.evaluateAll(els => els.map(el => el.getBoundingClientRect().toJSON()));
    expect(new Set(positions.map(p => p.left)).size).toBe(width < 560 ? 1 : 3);
    expect(positions.every(p => p.left >= 0 && p.right <= width && p.height >= 44)).toBe(true);
    if (width < 560) {
      expect(positions.every((p, i) => p.width >= width * 0.85 && (!i || p.top >= positions[i - 1].bottom))).toBe(true);
      const controls = await page.locator(".sru-page-topbar button").evaluateAll(els =>
        els.map(el => el.getBoundingClientRect().toJSON()));
      expect(controls).toHaveLength(3);
      expect(controls.every(p => p.width >= 44 && p.height >= 44 && p.left >= 0 && p.right <= width)).toBe(true);
    }
    await expect(buttons.last()).toBeInViewport({ ratio: 1 });
    const input = page.getByRole("textbox", { name: "Ask SRU Buddy" });
    await expect(input).toBeInViewport({ ratio: 1 });
    await expect(page.locator(".sru-page-menu-btn")).toBeVisible({ visible: width < 900 });
    await expect(page.locator(".sru-page-nav")).toBeVisible({ visible: width >= 900 });
  });
}

for (const [width, height, top, bottom] of [[320, 568, 20, 0], [375, 812, 47, 34], [393, 852, 59, 34]]) {
  test(`phone safe areas keep the last action and controls visible at ${width}×${height}`, async ({ page, browserName }) => {
    test.skip(browserName !== "chromium", "Safe area emulation uses the Chromium protocol.");
    await page.setViewportSize({ width, height });
    const session = await page.context().newCDPSession(page);
    await session.send("Emulation.setSafeAreaInsetsOverride", { insets: { top, bottom, left: 0, right: 0 } });
    await openChat(page);
    const menu = page.getByRole("button", { name: "Open menu" });
    expect(await menu.evaluate(el => el.getBoundingClientRect().top)).toBeGreaterThanOrEqual(top);
    await expect(page.locator(".welcome-action-tile").last()).toBeInViewport({ ratio: 1 });
    const disclaimer = page.locator(".sru-page-disclaimer");
    expect(await disclaimer.evaluate(el => el.getBoundingClientRect().bottom)).toBeLessThanOrEqual(height - bottom);
  });
}

test("the mobile menu isolates focus, closes on Escape and resets across a desktop resize", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openChat(page);
  const open = page.getByRole("button", { name: "Open menu" });
  await open.click();
  await expect(page.getByRole("button", { name: "Close menu" })).toBeFocused();
  await expect(page.locator("main")).toHaveJSProperty("inert", true);
  await page.keyboard.press("Escape");
  await expect(open).toBeFocused();
  await open.click();
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(page.locator("main")).toHaveJSProperty("inert", false);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(open).toHaveAttribute("aria-expanded", "false");
});

test("the input stays reachable with a short viewport and Quick Start keeps the configured prompt", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 667 });
  await openChat(page);
  const input = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  await input.focus();
  await page.setViewportSize({ width: 375, height: 336 });
  await input.fill("A question\nwith a second line");
  await expect(input).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("button", { name: "Send message" })).toBeInViewport({ ratio: 1 });
  await input.fill("");
  await input.blur();
  await page.setViewportSize({ width: 375, height: 667 });
  await page.getByRole("button", { name: /Explore Campus/ }).click();
  await expect(page.getByText("Received: Show me campus life")).toBeVisible();
  await expect(page.locator(".assistant-avatar-img").last()).toHaveAttribute("src", "/sru-logo.png");
  await expect(input).toBeEnabled();
});

for (const [language, script, name] of [["te", "Telu", "నేను"], ["hi", "Deva", "मैं"]]) {
  test(`the ${language} introduction separates the greeting from the campus description`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await mockApi(page, {
      "/api/v1/agent/language-preferences": route => route.fulfill({
        json: { status: "ok", preferences: {
          preferred_language: language, preferred_script: script, auto_language_switch: false,
          language_lock: true, onboarding: "completed",
        } },
      }),
    });
    await page.goto("/");
    const title = page.getByRole("heading", { level: 1 });
    await expect(title).toContainText(name);
    await expect(title).not.toContainText("Next-Gen");
    await expect(page.locator(".sru-page-intro p").first()).toContainText("Next-Gen");
    await expect(page.getByRole("button", { name: /Why Choose SRU/ })).toBeInViewport({ ratio: 1 });
  });
}
