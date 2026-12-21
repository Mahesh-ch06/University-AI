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
        if (body?.contact_action === "phone_skipped") {
          return route.fulfill({headers: {"Content-Type": "text/event-stream"}, body: sseAnswer("You can keep exploring.")});
        }
        turn += 1;
        const msg = String(body?.message || "").toLowerCase();
        if (turn === 1) {
          return route.fulfill({
            status: 200,
            headers: { "Content-Type": "text/event-stream" },
            body: sseAnswer(
              "B.Tech CSE is a four-year programme. Please add your 10-digit mobile number in the form below to unlock your fee estimate.",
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
    await expect(page.getByText(/B\.Tech CSE is a four-year programme/)).toBeVisible();
    await page.getByRole("button", { name: /not now/i }).first().click();

    await expect(page.getByText(/B\.Tech CSE is a four-year programme/)).toBeVisible();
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
  for (const surface of ["phone", "desktop", "portal"]) {
    test(`sent question stays at the top through waiting, short replies and tall answers (${surface})`, async ({ page }) => {
      const phone = surface === "phone";
      const portal = surface === "portal";
      await page.setViewportSize(phone ? { width: 360, height: 740 } : { width: 1280, height: 850 });
      if (portal) await page.emulateMedia({ reducedMotion: "reduce" });
      let release!: () => void;
      const pending = new Promise<void>((resolve) => { release = resolve; });
      let count = 0;
      await mockApi(page, {
        "/api/v1/agent/stream": async (route) => {
          const first = ++count === 1;
          if (first) await pending;
          const answer = first ? "Here is a short reply." : Array.from({ length: 35 },
            (_, i) => `Interview preparation step ${i + 1} for this test.`).join("\n\n");
          await route.fulfill({
            contentType: "text/event-stream",
            body: sseAnswer(answer, { suggestions: first ? ["Explore interview preparation"] : [] }),
          });
        },
      });
      await page.goto(portal ? "/" : "/?mode=widget");
      const input = page.locator(portal ? ".sru-page-textarea" : ".sru-widget-textarea").first();
      const body = page.locator(".sru-widget-body");
      const question = body.locator('[data-role="user"]').last();
      const offset = () => question.evaluate((row) => {
        const list = row.closest(".sru-widget-body")!;
        return Math.abs(row.getBoundingClientRect().top - list.getBoundingClientRect().top
          - parseFloat(getComputedStyle(list).paddingTop));
      });
      await input.fill("Tell me about placements");
      await input.press("Enter");
      try {
        await expect(body.locator(".sru-thinking-bubble-row")).toBeVisible();
        await question.evaluate(row => { row.dataset.waitingQuestion = "true"; });
        // Enough scroll range to align the question even before the first token.
        await expect.poll(offset).toBeLessThan(2);
      } finally {
        release();
      }
      const chip = page.getByRole("button", { name: "Explore interview preparation" });
      await expect(chip).toBeInViewport();
      // The server replaced the local ID. The same question should still be on screen.
      await expect(question).toHaveAttribute("data-waiting-question", "true");
      await expect.poll(offset).toBeLessThan(2);

      // A late-loading poster makes the formerly short turn taller than the whole widget.
      await body.locator('[data-role="assistant"]').last().evaluate(async (row) => {
        row.style.minHeight = "1400px";
        await new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
      });
      expect(await offset()).toBeLessThan(2);
      // A delayed change above the question should also preserve the reading position.
      await body.locator('[data-role="assistant"]').first().evaluate(row => { row.style.paddingBottom = "68px"; });
      await expect.poll(offset).toBeLessThan(2);
      await chip.click();
      await expect(question).toContainText("Explore interview preparation");
      await expect(body.getByText(/Interview preparation step 1 for this test/).first()).toBeVisible();
      await expect.poll(offset).toBeLessThan(2);
      await expect(body.locator('[data-role="assistant"]').last()).toBeInViewport();
      expect(await body.evaluate(el => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeGreaterThan(300);
      if (phone) {
        // Releasing the keyboard must not reveal the end of the answer.
        await page.setViewportSize({ width: 360, height: 540 });
        await page.setViewportSize({ width: 360, height: 800 });
        await expect.poll(offset).toBeLessThan(2);
      }
    });
  }

  test("scrolling up during the wait cancels the question glide and the late answer cannot take over", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 660 });
    let release!: () => void;
    const pending = new Promise<void>((resolve) => { release = resolve; });
    await mockApi(page, {
      "/api/v1/agent/stream": async (route) => {
        await pending;
        await route.fulfill({
          contentType: "text/event-stream",
          body: sseAnswer("Delayed response. " + "Here is a further detail. ".repeat(110)),
        });
      },
    });
    await page.goto("/?mode=widget");
    const input = page.locator(".sru-widget-textarea").first();
    const body = page.locator(".sru-widget-body");
    await input.fill("Tell me more about courses");
    await input.press("Enter");
    try {
      await expect.poll(() => body.evaluate(el => el.scrollTop)).toBeGreaterThan(30);
      await body.evaluate(el => {
        el.dispatchEvent(new WheelEvent("wheel", { deltaY: -200, bubbles: true }));
        el.scrollTop = 0;
      });
    } finally {
      release();
    }
    await expect(body.getByText(/Delayed response/).first()).toBeVisible();
    await page.waitForTimeout(500); // longer than a complete glide
    expect(await body.evaluate(el => el.scrollTop)).toBeLessThan(2);
    // Scroll up from within the long answer to expose Latest even if the welcome was short.
    await body.evaluate(el => {
      el.scrollTop = 200;
      el.dispatchEvent(new Event("scroll"));
      el.scrollTop = 0;
      el.dispatchEvent(new Event("scroll"));
    });
    await body.getByRole("button", { name: "Scroll to the latest message" }).click();
    await expect.poll(() => body.evaluate(el => el.scrollHeight - el.scrollTop - el.clientHeight)).toBeLessThan(3);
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
    // Wait for sent-message glide (up to 440ms) to finish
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
