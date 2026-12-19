import { expect, test } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

test.describe("SRU Buddy Dec 2026 Audit Regressions", () => {
  test("language panel auto-closes on Save and stays opaque on mobile", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    const prefs = {
      preferred_language: "en",
      preferred_script: "Latn",
      auto_language_switch: false,
      language_lock: true,
      onboarding: "completed",
    };
    await mockApi(page, {
      "/api/v1/agent/profile": (route) => route.fulfill({ json: { status: "ok", profile: {} } }),
      "/api/v1/agent/language-preferences": (route) =>
        route.fulfill({ json: { status: "ok", preferences: prefs } }),
    });
    await page.goto("/?mode=widget");

    const langTrigger = page.locator("button.lf-hdr-btn").filter({ visible: true }).first();
    await expect(langTrigger).toBeVisible();
    await langTrigger.click();

    const panel = page.locator(".lf-settings").filter({ visible: true }).first();
    await expect(panel).toBeVisible();

    const bg = await panel.evaluate((el) => getComputedStyle(el).backgroundColor);
    expect(bg).not.toBe("rgba(0, 0, 0, 0)");

    await panel.getByRole("option", { name: /Tamil/ }).first().click();
    const saveBtn = panel.locator("button.lf-primary");
    await saveBtn.scrollIntoViewIfNeeded();
    await saveBtn.click();
    await expect(panel).toBeHidden();
  });

  test("language panel Save button stays unobstructed while language list is open", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    const prefs = {
      preferred_language: "en",
      preferred_script: "Latn",
      auto_language_switch: true,
      language_lock: false,
      onboarding: "completed",
    };
    await mockApi(page, {
      "/api/v1/agent/profile": (route) => route.fulfill({ json: { status: "ok", profile: {} } }),
      "/api/v1/agent/language-preferences": (route) =>
        route.fulfill({ json: { status: "ok", preferences: prefs } }),
    });
    await page.goto("/?mode=widget");

    await page.locator("button.lf-hdr-btn").filter({ visible: true }).first().click();
    const panel = page.locator(".lf-settings").filter({ visible: true }).first();
    await expect(panel).toBeVisible();
    await expect(panel.locator(".lf-list")).toBeVisible();

    // Clicking Save directly while .lf-list is open must not be intercepted by dropdown options.
    const saveBtn = panel.locator("button.lf-primary");
    await saveBtn.click();
    await expect(panel).toBeHidden();
  });

  test("Quick Start card selected/dimmed state clears cleanly on Reset", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await mockApi(page, {
      "/api/v1/agent/profile": (route) => route.fulfill({ json: { status: "ok", profile: {} } }),
      "/api/v1/agent/stream": (route) =>
        route.fulfill({
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
          body: sseAnswer("SR University offers B.Tech, BBA, MBA, and M.Tech programmes."),
        }),
    });

    await page.goto("/?mode=widget");
    const progBtn = page.getByRole("button", { name: /Explore Programmes/i }).first();
    await expect(progBtn).toBeVisible();
    await progBtn.click();

    await expect(page.getByText("SR University offers B.Tech, BBA, MBA, and M.Tech programmes.")).toBeVisible();

    await expect(page.locator(".welcome-action-tile.selected")).toHaveCount(1);
    await expect(page.locator(".welcome-action-tile.dimmed")).toHaveCount(4);
    const resetBtn = page.locator("button[title*='New' i], button[aria-label*='New' i], button[title*='Reset' i], button[aria-label*='Reset' i]").first();
    await expect(resetBtn).toBeVisible();
    await resetBtn.click();

    await expect(page.locator(".welcome-action-tile.selected")).toHaveCount(0);
    await expect(page.locator(".welcome-action-tile.dimmed")).toHaveCount(0);
  });

  test("stale form prompt is surgically stripped, 5-turn cooldown suppresses and expires, and callback_only bypasses", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    let turn = 0;
    await mockApi(page, {
      "/api/v1/agent/profile": (route) => route.fulfill({ json: { profile: {} } }),
      "/api/v1/agent/stream": (route, body) => {
        turn += 1;
        const msg = String(body?.message || "").toLowerCase();
        if (turn === 1) {
          return route.fulfill({
            status: 200,
            headers: { "Content-Type": "text/event-stream" },
            body: sseAnswer(
              "B.Tech CSE tuition is ₹1,75,000 per semester. Please add your 10-digit mobile number in the form below to unlock your fee estimate.",
              {
                cards: [{ type: "contact_details_form", missing: ["phone"], reason: "fee" }],
              },
            ),
          });
        }
        if (msg.includes("call me back")) {
          return route.fulfill({
            status: 200,
            headers: { "Content-Type": "text/event-stream" },
            body: sseAnswer("Sure, leave your number for a callback.", {
              cards: [
                {
                  type: "counsellor_update",
                  offer_id: "b".repeat(32),
                  missing: ["phone"],
                  phone_last4: null,
                  callback_only: true,
                },
              ],
            }),
          });
        }
        return route.fulfill({
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
          body: sseAnswer(`Turn ${turn} answer.`, {
            cards: [
              {
                type: "counsellor_update",
                offer_id: `${turn}`.repeat(32).slice(0, 32),
                missing: ["phone"],
                phone_last4: null,
                callback_only: false,
              },
            ],
          }),
        });
      },
    });

    await page.goto("/?mode=widget");
    const input = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();

    // Turn 1: contact_details_form dismissal preserves university info, strips "in the form below", and starts 5-turn cooldown
    await input.fill("B.Tech CSE fees");
    await input.press("Enter");
    await expect(page.getByText(/B\.Tech CSE tuition is/)).toBeVisible();
    await page.getByRole("button", { name: /not now/i }).first().click();

    await expect(page.getByText(/B\.Tech CSE tuition is/)).toBeVisible();
    await expect(page.getByText(/in the form below/i)).toHaveCount(0);

    // Turn 2 (cooldown active: 5 -> 4): unsolicited counsellor_update is suppressed
    await input.fill("Question 2");
    await input.press("Enter");
    await expect(page.getByText("Turn 2 answer.")).toBeVisible();
    await expect(page.getByRole("form", { name: "Counsellor follow-up" })).toHaveCount(0);

    // Turn 3 (cooldown active: 4 -> 3, explicit callback_only: true): bypasses cooldown!
    await input.fill("Please call me back");
    await input.press("Enter");
    await expect(page.getByText("Sure, leave your number for a callback.")).toBeVisible();
    await expect(page.getByRole("form", { name: "Counsellor follow-up" })).toBeVisible();

    // Turns 4, 5, 6 (decrement remaining cooldown: 3 -> 2 -> 1 -> 0)
    for (const n of [4, 5, 6]) {
      await input.fill(`Question ${n}`);
      await input.press("Enter");
      await expect(page.getByText("Turn " + n + " answer.")).toBeVisible();
      await expect(page.getByRole("form", { name: "Counsellor follow-up" })).toHaveCount(0);
    }

    // Turn 7 (cooldown expired = 0): unsolicited counsellor_update is allowed again!
    await input.fill("Question 7");
    await input.press("Enter");
    await expect(page.getByText("Turn 7 answer.")).toBeVisible();
    await expect(page.getByRole("form", { name: "Counsellor follow-up" }).last()).toBeVisible();
  });

  test("placement backlog query renders grounded placement reply and chips without admission forms", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await mockApi(page, {
      "/api/v1/agent/stream": (route) =>
        route.fulfill({
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
          body: sseAnswer(
            "SRU lists **6.0 CGPA** for general placement drives and **7.5** for top recruiters. Both require no active backlogs. Since you’re still in an earlier year of your B.Tech, you have time to clear your active backlogs before final-year placement drives.",
            {
              suggestions: [
                "Placement eligibility criteria",
                "Minimum CGPA requirements",
                "Placements with cleared backlogs",
              ],
              cards: [],
            },
          ),
        }),
    });

    await page.goto("/?mode=widget");
    const input = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
    await input.fill("I am BTech 2nd year I have backlogs. Am I eligible for campus placements?");
    await input.press("Enter");

    await expect(page.getByText(/6\.0 CGPA/)).toBeVisible();
    await expect(page.getByText(/no active backlogs/i)).toBeVisible();
    await expect(page.getByRole("button", { name: "Placement eligibility criteria" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Minimum CGPA requirements" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Placements with cleared backlogs" })).toBeVisible();
    await expect(page.getByRole("button", { name: "How do I apply?" })).toHaveCount(0);
    await expect(page.getByText(/10\+2|Intermediate/i)).toHaveCount(0);
  });
  test("ResizeObserver auto-scroll follows bottom and preserves user scroll-up intent", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 600 });
    let count = 0;
    await mockApi(page, {
      "/api/v1/agent/profile": (route) => route.fulfill({ json: { status: "ok", profile: {} } }),
      "/api/v1/agent/stream": (route) => {
        count += 1;
        const longText = Array.from({ length: 30 }, (_, i) => `Paragraph ${count}.${i + 1}: SR University offers campus facilities, hostels, labs, and career services.`).join("\n\n");
        return route.fulfill({
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
          body: sseAnswer(longText),
        });
      },
    });

    await page.goto("/?mode=widget");
    const input = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
    await input.fill("Tell me about campus");
    await input.press("Enter");
    await expect(page.getByText(/Paragraph 1\.12:/)).toBeVisible();

    const scroller = page.locator(".sru-widget-body").first();
    // Wait for initial glide-to-answer-top animation (up to 900ms) to finish
    await page.waitForTimeout(1000);

    // 1. User scrolls to bottom -> ResizeObserver follows async height growth
    await scroller.evaluate((el) => {
      el.scrollTo({ top: el.scrollHeight, behavior: "instant" });
      el.dispatchEvent(new Event("scroll"));
    });
    await scroller.evaluate((el) => {
      const div = document.createElement("div");
      div.style.height = "260px";
      el.appendChild(div);
    });
    await page.waitForTimeout(150);
    const distFromBottomAfterFollow = await scroller.evaluate(
      (el) => el.scrollHeight - el.scrollTop - el.clientHeight,
    );
    expect(distFromBottomAfterFollow).toBeLessThan(40);

    // 2. User scrolls up away from bottom -> async height growth must NOT yank user back down
    await scroller.evaluate((el) => {
      el.dispatchEvent(new WheelEvent("wheel", { deltaY: -300, bubbles: true }));
      el.scrollTo({ top: 0, behavior: "instant" });
      el.dispatchEvent(new Event("scroll"));
    });
    const topBefore = await scroller.evaluate((el) => el.scrollTop);
    expect(topBefore).toBeLessThan(20);

    await scroller.evaluate((el) => {
      const div = document.createElement("div");
      div.style.height = "300px";
      el.appendChild(div);
    });
    await page.waitForTimeout(200);
    const topAfter = await scroller.evaluate((el) => el.scrollTop);
    expect(topAfter).toBeLessThan(50);
  });
});
