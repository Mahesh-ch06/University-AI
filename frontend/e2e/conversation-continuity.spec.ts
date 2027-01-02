// The conversation goes on where the student left it: a question beside the open fee step, an answer that was cut off,
// a reload while Buddy was answering, and an approved answer that is shown alone (docs/116).
import { readFileSync } from "node:fs";
import { expect, test, type Page, type Route } from "@playwright/test";
import { mockApi, settle, sseAnswer } from "./mockApi";

const STREAM = { headers: { "Content-Type": "text/event-stream" } };
const FEE_FORM = { type: "contact_details_form", missing: ["phone"], reason: "fee" };
const chatBox = (page: Page) => page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();

async function open(page: Page, reply: (body: any, n: number) => string | null, path = "/?mode=widget") {
  const sent: any[] = [];
  const saved: any[] = [];
  await mockApi(page, {
    "/api/v1/agent/profile": (route: Route, body: any) => {
      if (route.request().method() === "PUT") saved.push(body);
      return settle(route, { json: { status: "ok", profile: {} } });
    },
    "/api/v1/agent/stream": (route: Route, body: any) => {
      sent.push(body);
      const text = reply(body, sent.length);
      return text === null ? settle(route, { status: 503, json: { detail: "busy" } }) : settle(route, { ...STREAM, body: text });
    },
  });
  await page.goto(path);
  const ask = async (text: string) => {
    await chatBox(page).fill(text);
    await chatBox(page).press("Enter");
  };
  return { sent, saved, ask };
}

// ------------------------------------------------------------------------------------------ the open fee step
const feeStep = (body: any) => {
  if (body.contact_action) return sseAnswer("Here is the fee.");
  if (/fee/i.test(body.message)) return sseAnswer("Add your mobile number to see the fee.", { cards: [FEE_FORM] });
  if (/why/i.test(body.message)) return sseAnswer("The number opens the fee in this chat.", { keep_form: true });
  return sseAnswer("The library opens at 8 AM.");
};

test("asking why the number is needed keeps the form and what was typed in it", async ({ page }) => {
  const { ask, sent } = await open(page, feeStep);
  await ask("What is the CSE fee?");
  const number = page.getByLabel("Mobile Number");
  await number.fill("98765");
  await ask("Why do you need my number?");
  await expect(page.getByText("The number opens the fee in this chat.")).toBeVisible();
  await expect(number).toBeVisible();
  await expect(number).toHaveValue("98765");
  await expect(page.getByLabel("Mobile Number")).toHaveCount(1);
  await number.fill("9876511111");
  await page.getByRole("button", { name: /View Fee Details/i }).click();
  await expect(page.getByText("Here is the fee.")).toBeVisible();
  await expect(number).toHaveCount(0);
  await expect(chatBox(page)).toBeEnabled();
  expect(sent.map(b => b.contact_action || null)).toEqual([null, null, "phone_saved"]);
});

test("a question about something else closes the form without asking again", async ({ page }) => {
  const { ask, sent } = await open(page, feeStep);
  await ask("What is the CSE fee?");
  await expect(page.getByLabel("Mobile Number")).toBeVisible();
  await ask("When does the library open?");
  await expect(page.getByText("The library opens at 8 AM.")).toBeVisible();
  await expect(page.getByLabel("Mobile Number")).toHaveCount(0);
  expect(sent).toHaveLength(2);
});

for (const [typed, kept] of [["+91 90000 12345", "9000012345"], ["919000012345", "9000012345"], ["09000012345", "9000012345"],
  ["90000-12345", "9000012345"], ["90000 12345", "9000012345"]]) {
  test("the whole pasted number is read: " + typed, async ({ page }) => {
    const { ask, saved } = await open(page, feeStep);
    await ask("What is the CSE fee?");
    await page.getByLabel("Mobile Number").fill(typed);
    await page.getByRole("button", { name: "View Fee Details" }).click();
    await expect(page.getByText("Here is the fee.")).toBeVisible();
    expect(saved.filter(b => b?.phone).map(b => b.phone)).toEqual([kept]);
  });
}

for (const typed of ["98765432101", "+1 9000012345", "12345", "9000012345 9000012346"]) {
  test("an unclear number is refused, never shortened: " + typed, async ({ page }) => {
    const { ask, saved, sent } = await open(page, feeStep);
    await ask("What is the CSE fee?");
    await page.getByLabel("Mobile Number").fill(typed);
    await page.getByRole("button", { name: "View Fee Details" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page.getByLabel("Mobile Number")).toHaveValue(typed);
    await expect(page.getByLabel("Mobile Number")).toBeFocused();
    expect(saved.filter(b => b?.phone)).toEqual([]);
    expect(sent).toHaveLength(1);
  });
}

test("GATE-10 changing the number clears the agreement to be contacted", async ({ page }) => {
  const { ask } = await open(page, feeStep);
  await ask("What is the CSE fee?");
  await page.getByLabel("Mobile Number").fill("9000012345");
  const agree = page.getByRole("checkbox");
  await expect(agree).not.toBeChecked();
  await agree.check();
  await page.getByLabel("Mobile Number").fill("9000012346");
  await expect(agree).not.toBeChecked();
});

// ------------------------------------------------------------------------------------------ Retry
test("Retry sends the same message once more, with the same key, and shows it once", async ({ page }) => {
  let broken = true;
  const { ask, sent } = await open(page, () => broken ? null : sseAnswer("SR University is in Warangal."));
  await ask("Where is SRU?");
  const alert = page.getByRole("alert").filter({ has: page.getByRole("button", { name: "Retry" }) });
  await expect(alert).toBeVisible();
  broken = false;
  await alert.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("SR University is in Warangal.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
  await expect(page.locator(".message-text-bubble.user")).toHaveCount(1);
  expect(sent.length).toBeGreaterThan(1);
  expect(new Set(sent.map(b => b.turn_key)).size).toBe(1);
  await ask("Where is SRU?");
  await expect(page.locator(".message-text-bubble.user")).toHaveCount(2);
  expect(sent.at(-1).turn_key).not.toBe(sent[0].turn_key);                         // asked again: a new message
});

for (const [name, path] of [["widget", "/?mode=widget"], ["full page", "/"]]) {
  test("a reload while Buddy was answering offers that question again: " + name, async ({ page }) => {
    const sent: any[] = [];
    let slow = true;
    await mockApi(page, {
      "/api/v1/agent/profile": route => settle(route, { json: { profile: {} } }),
      "/api/v1/agent/stream": async (route, body) => {
        sent.push(body);
        if (!slow) await settle(route, { ...STREAM, body: sseAnswer("The hostel has a gym.") });
      },
    });
    await page.goto(path);
    await chatBox(page).fill("Is there a gym?");
    await chatBox(page).press("Enter");
    await expect.poll(() => sent.length).toBe(1);
    await page.reload();
    slow = false;
    await expect(page.locator(".message-text-bubble.user")).toHaveText("Is there a gym?");
    await expect(page.getByText("Your last message wasn’t answered.")).toBeVisible();
    expect(sent).toHaveLength(1);                                                  // never sent again by itself
    await page.getByRole("button", { name: "Retry" }).click();
    await expect(page.getByText("The hostel has a gym.")).toBeVisible();
    await expect(page.locator(".message-text-bubble.user")).toHaveCount(1);
    expect(sent.map(b => b.turn_key)).toEqual([sent[0].turn_key, sent[0].turn_key]);
    await page.reload();
    await expect(chatBox(page)).toBeEnabled();
    await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);
  });
}

test("the message box has the focus again after a reply and after the form", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const { ask } = await open(page, feeStep, "/");
  await ask("When does the library open?");
  await expect(page.getByText("The library opens at 8 AM.")).toBeVisible();
  await expect(chatBox(page)).toBeFocused();
  await ask("What is the CSE fee?");
  await page.getByLabel("Mobile Number").fill("9876511111");
  await page.getByRole("button", { name: /View Fee Details/i }).click();
  await expect(page.getByText("Here is the fee.")).toBeVisible();
  await expect(chatBox(page)).toBeFocused();
});

// ------------------------------------------------------------------------------------------ an approved answer
const APPROVED = JSON.parse(readFileSync(new URL("../../backend/tests/fixtures/why_sru_approved_answers.json", import.meta.url), "utf8"));
const answers: string[] = Object.values(APPROVED);
const TOUR = {
  type: "video_recommendations", title: "Campus tour", channel_name: "SR University Official",
  channel_url: "https://www.youtube.com/@SRUniversity/videos",
  videos: [{ id: "tEeZIPsLp4E", type: "video", url: "https://www.youtube.com/watch?v=tEeZIPsLp4E",
    title: "SRU Campus Life | 1st Year Student Experience | Best Private University in Telangana" }],
};

for (const [index, answer] of answers.entries()) {
  test("UX-03 approved answer " + (index + 1) + " is shown whole, with only the campus tour video, also after a reload", async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 640 });
    await page.route("https://i.ytimg.com/**", route => route.fulfill({ contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="360"/>' }));
    const extra = { protected: "why_sru", suggestions: ["Explore programmes"], cards: [
      { type: "library_showcase", stats: [{ value: "1", label: "Not for this answer" }] }, TOUR] };
    await open(page, () => sseAnswer(answer, extra));
    await chatBox(page).fill("Why should I choose SR University?");
    await chatBox(page).press("Enter");
    const row = page.locator(".message-bubble-row.assistant").last();
    const words = answer.replace(/[*#]/g, "").split("\n").map(l => l.replace(/^\s*(?:\d+\.|[-•])\s+/, "").trim()).filter(Boolean);
    const check = async () => {
      const shown = (await row.innerText()).replace(/\s+/g, " ");
      for (const line of words) expect(shown).toContain(line.replace(/\s+/g, " "));
      expect(await row.getByRole("listitem").count()).toBe(10);
      await expect(row.getByRole("button")).toHaveCount(0);
      const video = row.getByRole("link", { name: "SRU Campus Life · 1st Year Student Experience" });
      await expect(video).toHaveAttribute("href", "https://www.youtube.com/watch?v=tEeZIPsLp4E");
      await expect(row.locator(".rich-card")).toHaveCount(1);
      expect(await video.evaluate((el, text) => Boolean(
        el.closest(".message-bubble-row")!.querySelector(text)!.compareDocumentPosition(el) & 4), "li")).toBe(true);
      await expect(page.locator(".suggestion-chips-list")).toHaveCount(0);
      await expect(page.getByRole("region", { name: "Your name" })).toHaveCount(0);
      expect(await row.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    };
    await expect(row).toContainText(words.at(-1)!.slice(0, 40));
    await check();
    await page.route("**/api/v1/conversations/**", route => route.fulfill({ json: {
      id: "00000000-0000-4000-8000-000000000001", title: "Why SRU", created_at: new Date().toISOString(), messages: [
        { id: "1", role: "user", content: "Why should I choose SR University?", created_at: new Date().toISOString() },
        { id: "2", role: "assistant", content: answer, created_at: new Date().toISOString(), ...extra },
      ] } }));
    await page.reload();
    await expect(row).toContainText(words.at(-1)!.slice(0, 40));
    await check();
  });
}
