// A call is offered first, with no contact fields. The review shows the exact question and asks only for what is
// missing, and only "Confirm request" sends anything (docs/116, CALL-01, CALL-02, CALL-05, CALL-07, CALL-08).
import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

const QUESTION = "When are hostel visiting hours?";
const OFFER = "a".repeat(32);

async function open(page: Page, path: string, missing: string[], opts: { failOnce?: boolean; card?: object; reply?: object } = {}) {
  const sent: any[] = [];
  const declined: any[] = [];
  await mockApi(page, {
    "/api/v1/agent/profile": route => route.fulfill({ json: { profile: {} } }),
    "/api/v1/agent/callback-offer/decline": (route, body) => {
      declined.push(body);
      return route.fulfill({ status: 204, body: "" });
    },
    "/api/v1/agent/stream": async (route, body) => {
      sent.push(body);
      if (opts.failOnce && body.counsellor_update && sent.length === 2) {
        return route.fulfill({ status: 503, json: { detail: "temporarily offline" } });
      }
      const card = { type: "counsellor_update", offer_id: OFFER, question: QUESTION, missing,
        phone_last4: missing.includes("phone") ? null : "4321", ...opts.card };
      const reply = body.counsellor_update
        ? sseAnswer(opts.reply && sent.length === 2 ? "I couldn’t save your request." : "Your question is with SR University Admissions.",
          opts.reply && sent.length === 2 ? { cards: [{ ...card, ...opts.reply }] } : {})
        : sseAnswer("SR University hasn’t confirmed the visiting hours.", { cards: [card] });
      await route.fulfill({ headers: { "Content-Type": "text/event-stream" }, body: reply });
    },
  });
  await page.goto(path);
  const input = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await input.fill(QUESTION);
  await input.press("Enter");
  const box = page.locator(".buddy-update");
  await expect(box).toBeVisible();
  await expect(page.getByRole("region", { name: "Your name" })).toHaveCount(0);
  return { box, input, sent, declined };
}

for (const missing of [["name", "phone"], ["name"], ["phone"], []]) {
  test("asks first, then only missing details and one confirmed request " + (missing.join("+") || "on file"), async ({ page }) => {
    const widget = missing.length !== 1;
    await page.setViewportSize({ width: widget ? 320 : 1150, height: 840 });
    const { box, sent } = await open(page, widget ? "/?mode=widget" : "/", missing);

    await expect(box.getByRole("heading")).toHaveText("Would you like a counsellor to check and call you?");
    await expect(box).toContainText(QUESTION);
    await expect(box.getByRole("textbox")).toHaveCount(0);
    await expect(box.getByRole("button")).toHaveText(["Request a call", "Not now"]);
    expect(await box.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);

    await box.getByRole("button", { name: "Request a call" }).press("Enter");
    expect(sent).toHaveLength(1);                                                  // opening the review sends nothing
    await expect(box).toContainText(QUESTION);
    await expect(box.getByRole("textbox")).toHaveCount(missing.length);
    await expect(missing.length ? box.getByRole("textbox").first() : box.getByRole("heading")).toBeFocused();
    expect(await box.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    if (missing.includes("name")) await box.getByLabel("Your name").fill("Test Student");
    if (missing.includes("phone")) {
      await box.getByLabel("Mobile number").fill("123");
      await box.getByRole("button", { name: "Confirm request" }).click();
      await expect(box.getByRole("alert")).toBeVisible();
      expect(sent).toHaveLength(1);
      await box.getByLabel("Mobile number").fill("+91 90000-12345");
    } else {
      await expect(box).toContainText("ending in 4321");
    }
    await box.getByRole("button", { name: "Confirm request" }).press("Enter");
    await expect(page.getByText("Your question is with SR University Admissions.")).toBeVisible();
    await expect(box).toHaveCount(0);
    expect(sent).toHaveLength(2);
    expect(sent[1].message).toBe("Request a counsellor update");
    expect(sent[1].source).toBe("button");
    expect(sent[1].counsellor_update).toEqual({
      consent: true, offer_id: OFFER, phone_last4: missing.includes("phone") ? null : "4321",
      ...(missing.includes("name") && { name: "Test Student" }),
      ...(missing.includes("phone") && { phone: "9000012345" }),
    });
    await expect(page.locator(".message-text-bubble.user").last()).not.toContainText("90000");
  });
}

test("a saved number can be changed for this request", async ({ page }) => {
  const { box, sent } = await open(page, "/?mode=widget", []);
  await box.getByRole("button", { name: "Request a call" }).click();
  await box.getByRole("button", { name: "Use a different number" }).click();
  await expect(box.getByLabel("Mobile number")).toBeFocused();
  await box.getByLabel("Mobile number").fill("0 90000 54321");
  await box.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText("Your question is with SR University Admissions.")).toBeVisible();
  expect(sent[1].counsellor_update).toEqual({ consent: true, offer_id: OFFER, phone_last4: "4321", phone: "9000054321" });
});

test("Not now sends no message, tells the server once and stays away after a reload", async ({ page }) => {
  const { box, input, sent, declined } = await open(page, "/?mode=widget", []);
  await box.getByRole("button", { name: "Not now" }).click();
  await expect(box).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "No call was requested." })).toBeVisible();
  await expect(input).toBeEnabled();
  expect(sent).toHaveLength(1);
  await expect.poll(() => declined.length).toBe(1);
  expect(declined[0]).toEqual({ session_id: sent[0].session_id, offer_id: OFFER,
    conversation_id: "00000000-0000-4000-8000-000000000001" });
  await page.route("**/api/v1/conversations/**", route => route.fulfill({ json: {
    id: "00000000-0000-4000-8000-000000000001", title: "Hostel", created_at: new Date().toISOString(),
    messages: [
      { id: "1", role: "user", content: QUESTION, created_at: new Date().toISOString() },
      { id: "2", role: "assistant", content: "SR University hasn’t confirmed the visiting hours.",
        created_at: new Date().toISOString(),
        cards: [{ type: "counsellor_update", offer_id: OFFER, question: QUESTION, missing: [], phone_last4: "4321" }] },
    ] } }));
  await page.reload();
  await expect(page.getByText("SR University hasn’t confirmed the visiting hours.")).toBeVisible();
  await expect(box).toHaveCount(0);
  await expect(page.getByText("No call was requested.")).toHaveCount(0);
});

test("a call the student asked for opens on the review", async ({ page }) => {
  const { box } = await open(page, "/?mode=widget", ["phone"], { card: { requested: true } });
  await expect(box.getByRole("button", { name: "Request a call" })).toHaveCount(0);
  await expect(box.getByLabel("Mobile number")).toBeVisible();
  await expect(box.getByLabel("Mobile number")).not.toBeFocused();                 // it came with a reply, not by a tap
  await expect(box.getByRole("button", { name: "Confirm request" })).toBeVisible();
});

test("a lost acknowledgement keeps the original offer available for a safe retry", async ({ page }) => {
  const { box, sent } = await open(page, "/?mode=widget", [], { failOnce: true });
  await box.getByRole("button", { name: "Request a call" }).click();
  await box.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText(/couldn’t confirm your request/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Retry" })).toHaveCount(0);        // the card itself is the retry
  await box.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText("Your question is with SR University Admissions.")).toBeVisible();
  expect(sent[2].counsellor_update).toEqual(sent[1].counsellor_update);
});

test("when saving fails the typed details are still there", async ({ page }) => {
  const { box, sent } = await open(page, "/?mode=widget", ["name", "phone"], { reply: { review: true } });
  await box.getByRole("button", { name: "Request a call" }).click();
  await box.getByLabel("Your name").fill("Test Student");
  await box.getByLabel("Mobile number").fill("9000012345");
  await box.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText("I couldn’t save your request.")).toBeVisible();
  await expect(box.getByLabel("Your name")).toHaveValue("Test Student");
  await expect(box.getByLabel("Mobile number")).toHaveValue("9000012345");
  await box.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText("Your question is with SR University Admissions.")).toBeVisible();
  expect(sent[2].counsellor_update).toEqual(sent[1].counsellor_update);
});

for (const [language, script, request, confirm, dismiss, invalid] of [
  ["te", "Telu", "కాల్ కోరండి", "అభ్యర్థన పంపండి", "ఇప్పుడు వద్దు", "దయచేసి సరైన 10 అంకెల మొబైల్ నంబర్ ఇవ్వండి."],
  ["te", "Latn", "Call korandi", "Request pampandi", "Ippudu vaddu", "Dayachesi saraina 10 ankela mobile number ivvandi."],
  ["hi", "Deva", "कॉल का अनुरोध करें", "अनुरोध भेजें", "अभी नहीं", "कृपया 10 अंकों का सही मोबाइल नंबर लिखें।"],
  ["hi", "Latn", "Call ka anurodh karein", "Anurodh bhejein", "Abhi nahi", "Kripya 10 ankon ka sahi mobile number likhein."],
]) {
  test("localised callback and validation in " + language + "-" + script, async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 840 });
    await mockApi(page, {
      "/api/v1/agent/stream": (route, body) => route.fulfill({
        headers: { "Content-Type": "text/event-stream" },
        body: sseAnswer("SR University", {
          language: { language, script, source: "preferred", status: "supported" },
          cards: [{ type: "counsellor_update", offer_id: "b".repeat(32), review: Boolean(body.counsellor_update),
            missing: body.counsellor_update ? [] : ["name", "phone"],
            phone_last4: body.counsellor_update ? "4321" : null }],
        }),
      }),
    });
    await page.goto("/?mode=widget");
    const chat = page.getByRole("textbox").first();
    await chat.fill("Campus visit");
    await chat.press("Enter");
    const box = page.locator(".buddy-update").last();
    await expect(box.getByRole("button", { name: dismiss })).toBeVisible();
    await box.getByRole("button", { name: request }).click();
    await box.locator('[name="name"]').fill("Asha");
    await box.locator('[name="phone"]').fill("123");
    await box.getByRole("button", { name: confirm }).click();
    await expect(box.getByRole("alert")).toHaveText(invalid);
    await box.locator('[name="phone"]').fill("9000014321");
    await box.getByRole("button", { name: confirm }).click();
    await expect(box).toContainText("4321");
    await expect(box).not.toContainText("9000014321");
    await expect(box.getByRole("textbox")).toHaveCount(0);
    expect(await box.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  });
}
