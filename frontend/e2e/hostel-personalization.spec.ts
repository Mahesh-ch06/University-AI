/*
 * Hostel interest and regional personalization (docs/74). The cards are the backend's own (e2e/fixtures, written by
 * app/services/card_service.py). Checks the home state form (searchable list, keyboard, Continue only after a
 * valid choice, structured submission, Maybe later) and the Home Away From Home choices (four actions that ask the
 * agent, Change state), on desktop and mobile. The widget shows them as plain text and buttons (docs/101 Phase 4);
 * the full website keeps the card with its journey. With HOSTEL_SHOTS=<dir> it also saves screenshots.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";
import formCard from "./fixtures/home-state-form.json" with { type: "json" };
import awayCard from "./fixtures/home-away-card.json" with { type: "json" };

const SHOTS = process.env.HOSTEL_SHOTS || "";

async function openChat(page: Page, sent: any[], path = "/?mode=widget") {
  await mockApi(page, {
    "/api/v1/agent/profile": (route) =>
      route.fulfill({ json: { status: "ok", profile: { name: "Test Student", phone: "9876543210" } } }),
    "/api/v1/agent/stream": (route, body) => {
      sent.push(body);
      if (body?.home_state?.choice === "select") {
        return route.fulfill({
          headers: { "Content-Type": "text/event-stream" },
          body: sseAnswer("Thank you for sharing that.", { cards: [awayCard] }),
        });
      }
      if (body?.home_state?.choice === "later") {
        return route.fulfill({
          headers: { "Content-Type": "text/event-stream" },
          body: sseAnswer("No problem at all. I'm here whenever you'd like help with the hostel."),
        });
      }
      if (sent.length === 1) {
        return route.fulfill({
          headers: { "Content-Type": "text/event-stream" },
          body: sseAnswer("Great choice! SR University has separate hostels for boys and girls on campus.", {
            cards: [formCard],
          }),
        });
      }
      return route.fulfill({
        headers: { "Content-Type": "text/event-stream" },
        body: sseAnswer("Here is what I can share about that."),
      });
    },
  });
  await page.goto(path);
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await box.fill("I am planning to stay in the hostel");
  await box.press("Enter");
  const gate = page.getByRole("region", { name: "Student details" });
  if (await gate.isVisible().catch(() => false)) {
    await gate.getByRole("textbox", { name: "Your Name" }).fill("Test Student");
    await gate.getByRole("button", { name: /Continue/ }).click();
    await gate.getByRole("textbox", { name: "Mobile Number" }).fill("9876543210");
    await gate.getByRole("button", { name: /Continue/ }).click();
  }
  await expect(page.getByText("Great choice!").first()).toBeVisible();
}

for (const viewport of [{ name: "desktop", width: 1280, height: 860 }, { name: "mobile", width: 390, height: 844 }]) {
  test(`home state form and Home Away card (${viewport.name})`, async ({ page }) => {
    await page.setViewportSize({ width: viewport.width, height: viewport.height });
    const sent: any[] = [];
    await openChat(page, sent);

    const form = page.locator("form.hs-card").last();
    await expect(form.getByRole("heading", { name: "Let's get to know you better" })).toBeVisible();
    await expect(form.getByText("Personalized hostel assistance")).toBeVisible();
    await expect(form.getByText("Used to personalize your university guidance.")).toBeVisible();
    const input = form.getByRole("combobox", { name: "Home state" });
    await expect(input).toHaveAttribute("placeholder", "Select your state");
    const cont = form.getByRole("button", { name: "Continue" });
    await expect(cont).toBeDisabled();

    // searchable list: all 37 options, then filtered; no "Other State"
    await input.click();
    await expect(form.getByRole("option")).toHaveCount(37);
    await expect(form.getByRole("option", { name: "Other State" })).toHaveCount(0);
    await input.fill("kar");
    await expect(form.getByRole("option")).toHaveCount(1);
    if (SHOTS) await form.screenshot({ path: `${SHOTS}/form-open-${viewport.name}.png` });
    await input.press("ArrowDown");
    await input.press("Enter");
    await expect(input).toHaveValue("Karnataka");
    await expect(cont).toBeEnabled();
    // free text that is not on the list keeps Continue disabled
    await input.fill("Atlantis");
    await expect(cont).toBeDisabled();
    await input.fill("Karna");
    await form.getByRole("option", { name: "Karnataka" }).click();
    if (SHOTS) await form.screenshot({ path: `${SHOTS}/form-chosen-${viewport.name}.png` });
    await cont.click();

    await expect.poll(() => sent.length).toBe(2);
    expect(sent[1].home_state).toEqual({ choice: "select", state_code: "KA" });
    expect(sent[1].form).toBeUndefined();
    expect(sent[1].message).toBe("My home state: Karnataka");

    // the widget: the welcome and the four choices as plain text and buttons, no card
    const card = page.getByRole("region", { name: "Your Home Away From Home" }).last();
    await expect(card.getByText(/Moving to a new state is a big step/)).toBeVisible();
    await expect(card.locator(".ha-path-flow")).toHaveCount(0);
    for (const title of ["Your New Home", "Comfort & Food", "Find Your Community", "Plan Your Journey"]) {
      await expect(card.getByRole("button", { name: new RegExp(title) })).toBeVisible();
    }
    await card.scrollIntoViewIfNeeded();
    if (SHOTS) await card.screenshot({ path: `${SHOTS}/home-away-${viewport.name}.png` });

    await card.getByRole("button", { name: /Your New Home/ }).click();
    await expect.poll(() => sent.length).toBe(3);
    expect(sent[2].message).toBe("Tell me about the hostel rooms, accommodation types, facilities and fees");
    expect(sent[2].source).toBe("button");
    await expect(page.getByText("Here is what I can share about that.").first()).toBeVisible();

    await card.getByRole("button", { name: "Change state" }).click();
    await expect.poll(() => sent.length).toBe(4);
    expect(sent[3].home_state).toEqual({ choice: "change" });
  });
}

test("Maybe later is sent as a choice and the form closes", async ({ page }) => {
  const sent: any[] = [];
  await openChat(page, sent);
  const form = page.locator("form.hs-card").last();
  await form.getByRole("button", { name: "Maybe later" }).click();
  await expect.poll(() => sent.length).toBe(2);
  expect(sent[1].home_state).toEqual({ choice: "later" });
  await expect(page.locator("form.hs-card")).toHaveCount(0);
});

async function chooseState(page: Page, sent: any[], text: string) {
  const form = page.locator("form.hs-card").last();
  const input = form.getByRole("combobox", { name: "Home state" });
  await input.fill(text);
  await input.press("ArrowDown");
  await input.press("Enter");
  await form.getByRole("button", { name: "Continue" }).click();
  await expect.poll(() => sent.length).toBe(2);
}

test("the full website keeps the Home Away card with its journey", async ({ page }) => {
  const sent: any[] = [];
  await openChat(page, sent, "/");
  await chooseState(page, sent, "kar");
  const card = page.getByRole("region", { name: "Your Home Away From Home" }).last();
  await expect(card.getByText("A new place. New friendships. A new beginning.")).toBeVisible();
  await expect(card.getByRole("img", { name: /from Karnataka to SR University/ })).toBeVisible();
  for (const title of ["Your New Home", "Comfort & Food", "Find Your Community", "Plan Your Journey"]) {
    await expect(card.getByRole("button", { name: new RegExp(title) })).toBeVisible();
  }
});

test("reduced motion stops the journey animation", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const sent: any[] = [];
  await openChat(page, sent, "/");
  const form = page.locator("form.hs-card").last();
  const input = form.getByRole("combobox", { name: "Home state" });
  await input.fill("tamil");
  await input.press("ArrowDown");
  await input.press("Enter");
  await form.getByRole("button", { name: "Continue" }).click();
  const card = page.getByRole("region", { name: "Your Home Away From Home" }).last();
  await expect(card).toBeVisible();
  const animation = await card.locator(".ha-path-flow").evaluate((el) => getComputedStyle(el).animationName);
  expect(animation).toBe("none");
});
