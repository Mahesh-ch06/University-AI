import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

const suggestion = { requested: false, platforms: ["instagram", "youtube"] };
const row = { type: "campus_links", campus_links: suggestion };

async function openChat(page: Page, path: string, replies: unknown[][], invite = false) {
  const sent: string[] = [];
  await mockApi(page, {
    "/api/v1/agent/profile": (route) => route.fulfill({ json: { profile: {} } }),
    "/api/v1/agent/stream": (route, body) => {
      sent.push(body.message);
      return route.fulfill({
        headers: { "Content-Type": "text/event-stream" },
        body: sseAnswer("Here are the campus highlights.", { cards: replies.shift(),
          ...(invite && sent.length === 2 && {name_invitation: {reason: "introduction", prompt: "I can tell you more about hostel life. What should I call you?"}}) }),
      });
    },
  });
  await page.goto(path);
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await expect(box).toBeVisible();
  await expect(page.locator(".campus-links")).toHaveCount(0);
  return {
    sent,
    ask: async (message: string) => {
      await box.fill(message);
      await box.press("Enter");
      const answer = page.locator(".message-bubble-row.assistant").last();
      await expect(answer.getByText("Here are the campus highlights.")).toBeVisible();
      return answer;
    },
  };
}

test.use({ viewport: { width: 375, height: 812 } });

for (const [path, width] of [["/?mode=widget", 375], ["/", 375], ["/", 1280]] as const) {
  test(`one quiet row under event media on ${path} at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    const chat = await openChat(page, path, [[{
      type: "event_highlights", items: [{ id: "fest", title: "Sparkrill" }], campus_links: suggestion,
    }]]);
    const reply = await chat.ask("Tell me about Sparkrill");
    await expect(reply.getByText("Sparkrill", { exact: true })).toBeVisible();
    const links = reply.locator(".campus-links");
    await expect(links.getByText("Campus updates")).toBeVisible();
    await expect(links.getByRole("link")).toHaveCount(2);
    const instagram = links.getByRole("link", { name: /Instagram/ });
    await expect(instagram).toHaveAttribute("href", "https://www.instagram.com/sr_university/?hl=en");
    await expect(links.getByRole("link", { name: /YouTube/ })).toHaveAttribute("href", "https://www.youtube.com/@SRUniversity");
    await expect(instagram).toHaveAttribute("target", "_blank");
    await expect(instagram).toHaveAttribute("rel", "noopener noreferrer");
    await instagram.focus();
    await expect(instagram).toBeFocused();
    expect(await links.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    await instagram.evaluate((el) => el.addEventListener("click", (event) => event.preventDefault(), { once: true }));
    await instagram.press("Enter");
    expect(chat.sent).toEqual(["Tell me about Sparkrill"]);
    await expect(reply.locator(".suggestion-chip")).toHaveCount(0);
  });
}

test("allow only the requested official destination, even with an unexpected payload", async ({ page }) => {
  const chat = await openChat(page, "/?mode=widget", [[{ ...row, campus_links: {
    requested: true, platforms: ["youtube", "youtube", "other"], href: "https://example.invalid",
  } }]]);
  const reply = await chat.ask("YouTube link?");
  await expect(reply.getByRole("link")).toHaveCount(1);
  await expect(reply.getByRole("link")).toHaveAttribute("href", "https://www.youtube.com/@SRUniversity");
  await expect(reply.getByText("Campus updates")).toHaveCount(0);
});

test("a video keeps its playback link with just one channel link", async ({ page }) => {
  const chat = await openChat(page, "/?mode=widget", [[{
    type: "get_university_videos", campus_links: suggestion,
    data: { videos: [{ id: "ITwoDHleH8g", title: "Lumina", url: "https://www.youtube.com/watch?v=ITwoDHleH8g" }] },
  }]]);
  const reply = await chat.ask("Tell me about Lumina");
  await expect(reply.locator('a[href*="watch?v="]')).toHaveCount(1);
  await expect(reply.locator('a[href*="@SRUniversity"]')).toHaveCount(1);
  await expect(reply.locator(".campus-links a")).toHaveCount(2);
});

test("a text-only campus tour in the widget retains the links without a card", async ({ page }) => {
  const chat = await openChat(page, "/?mode=widget", [[{ ...row, type: "campus_tour", title: "Campus tour" }]]);
  const reply = await chat.ask("How is campus life?");
  await expect(reply.locator(".campus-links a")).toHaveCount(2);
  await expect(reply.locator(".campus-tour-card")).toHaveCount(0);
});

test("the second-answer name form takes priority", async ({ page }) => {
  const chat = await openChat(page, "/?mode=widget", [[], [row]], true);
  await chat.ask("Hello");
  await chat.ask("How is campus life?");
  await expect(page.getByRole("region", { name: "Your name" })).toBeVisible();
  await expect(page.locator(".campus-links")).toHaveCount(0);
});

test("Campus media switch saves only the automatic suggestion preference", async ({ page }) => {
  await page.setViewportSize({ width: 1360, height: 900 });
  const updates: unknown[] = [];
  await mockApi(page, {
    "/api/v1/admin/stats": (route) => route.fulfill({ json: {} }),
    "/api/v1/admin/documents": (route) => route.fulfill({ json: { documents: [] } }),
    "/api/v1/admin/feedback": (route) => route.fulfill({ json: { items: [] } }),
    "/api/v1/admin/conversations": (route) => route.fulfill({ json: { conversations: [], total: 0 } }),
    "/api/v1/admin/leads/stats": (route) => route.fulfill({ json: {} }),
    "/api/v1/admin/leads": (route) => route.fulfill({ json: { items: [], total: 0 } }),
    "/api/v1/admin/settings": (route, body) => {
      if (route.request().method() === "PUT") updates.push(body);
      return route.fulfill({ json: { settings: { event_highlights: [], campus_social_suggestions: true, ...body } } });
    },
  });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/?tab=media#sru-ops-9f4a7c2e");
  const toggle = page.getByRole("checkbox", { name: "Suggest official campus links" });
  await expect(toggle).toBeChecked();
  // The controlled switch updates only once the settings PUT succeeds.
  await toggle.click();
  await expect(page.getByText(/Saved. Students see it/)).toBeVisible();
  await expect(toggle).not.toBeChecked();
  expect(updates).toEqual([{ campus_social_suggestions: false }]);
});

for (const width of [320, 1280]) {
  test(`Sparkrill keeps its full description and drops unavailable photos at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 860 });
    const summary = "SRU’s annual cultural festival brings student performances, live music and the fashion ramp walk together on campus. Choose the video below to see previous celebrations.";
    await page.route("https://images.example.test/**", route => route.request().url().endsWith("ok.jpg")
      ? route.fulfill({ path: "public/campus-architecture-bg.jpg", contentType: "image/jpeg" })
      : route.abort());
    const chat = await openChat(page, "/?mode=widget", [[{
      type: "event_highlights", items: [
        { id: "fest", title: "Sparkrill – Annual Cultural Fest", when: "Sparkrill ’27", summary,
          image_url: "https://images.example.test/ok.jpg", video_url: "https://www.youtube.com/watch?v=kFkaSToBX-A" },
        { id: "other", title: "Campus activities", summary, image_url: "https://images.example.test/offline.jpg" },
      ],
    }]]);
    const reply = await chat.ask("Tell me about Sparkrill");
    const cards = reply.locator(".sru-event");
    const first = cards.first();
    const image = first.locator("img");
    await expect(image).toBeVisible();
    await expect.poll(() => image.evaluate(el => el.naturalWidth)).toBeGreaterThan(0);
    const caption = first.locator(".sru-event-summary");
    await expect(caption).toHaveText(summary);
    expect(await caption.evaluate(el => el.scrollHeight <= el.clientHeight + 1)).toBe(true);
    expect(await first.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await expect(first.getByRole("link", { name: "Watch video" })).toBeVisible();
    if (process.env.EVENT_SHOTS) {
      await first.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${process.env.EVENT_SHOTS}/event-${width}.png` });
    }
    await cards.last().scrollIntoViewIfNeeded();
    await expect(cards.last().locator(".sru-event-img")).toHaveCount(0);
    await expect(cards.last().getByText("Campus activities")).toBeVisible();
  });
}
