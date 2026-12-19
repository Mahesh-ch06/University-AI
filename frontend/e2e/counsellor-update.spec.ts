import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

async function open(page: Page, path: string, missing: string[], failOnce = false) {
  const sent: any[] = [];
  await mockApi(page, {
    "/api/v1/agent/profile": route => route.fulfill({ json: { profile: {} } }),
    "/api/v1/agent/stream": async (route, body) => {
      sent.push(body);
      if (failOnce && body.counsellor_update && sent.length === 2) {
        return route.fulfill({ status: 503, json: { detail: "temporarily offline" } });
      }
      const card = { type: "counsellor_update", offer_id: "a".repeat(32), missing,
        phone_last4: missing.includes("phone") ? null : "4321" };
      const reply = body.counsellor_update
        ? sseAnswer("Your question is with SR University Admissions.")
        : sseAnswer("We don’t have a confirmed update on visiting hours yet.", { cards: [card] });
      await route.fulfill({ headers: { "Content-Type": "text/event-stream" }, body: reply });
    },
  });
  await page.goto(path);
  if (path === "/") await page.getByRole("button", { name: "Open SRU Buddy AI Assistant" }).click();
  const input = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await input.fill("When are hostel visiting hours?");
  await input.press("Enter");
  const form = page.getByRole("form", { name: "Counsellor follow-up" });
  await expect(form).toBeVisible();
  await expect(page.getByRole("region", { name: "Your name" })).toHaveCount(0);
  return { form, sent };
}

for (const missing of [["name", "phone"], ["name"], ["phone"], []]) {
  test("only missing details and one explicit request " + (missing.join("+") || "on file"), async ({ page }) => {
    const widget = missing.length !== 1;
    await page.setViewportSize({ width: widget ? 320 : 1150, height: 840 });
    const { form, sent } = await open(page, widget ? "/?mode=widget" : "/", missing);
    expect(await form.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
    await expect(form.getByRole("textbox")).toHaveCount(missing.length);
    if (missing.includes("name")) await form.getByLabel("Your name").fill("Test Student");
    if (missing.includes("phone")) {
      await form.getByLabel("Mobile number").fill("123");
      await form.getByRole("button", { name: "Request a call" }).click();
      await expect(form.getByRole("alert")).toBeVisible();
      await form.getByLabel("Mobile number").fill("9000012345");
    } else {
      await expect(form).toContainText("4321");
    }
    expect(sent).toHaveLength(1);
    await form.getByRole("button", { name: "Request a call" }).press("Enter");
    await expect(page.getByText("Your question is with SR University Admissions.")).toBeVisible();
    await expect(form).toHaveCount(0);
    expect(sent).toHaveLength(2);
    expect(sent[1].message).toBe("Request a counsellor update");
    expect(sent[1].source).toBe("button");
    expect(sent[1].counsellor_update).toEqual({
      consent: true, offer_id: "a".repeat(32), phone_last4: missing.includes("phone") ? null : "4321",
      ...(missing.includes("name") && { name: "Test Student" }),
      ...(missing.includes("phone") && { phone: "9000012345" }),
    });
    await expect(page.locator(".message-text-bubble.user").last()).not.toContainText("9000012345");
  });
}

test("dismissing the offer makes no follow-up request", async ({ page }) => {
  const { form, sent } = await open(page, "/?mode=widget", []);
  await form.getByRole("button", { name: "Not now" }).click();
  await expect(form).toHaveCount(0);
  expect(sent).toHaveLength(1);
});

test("a lost acknowledgement keeps the original offer available for a safe retry", async ({ page }) => {
  const { form, sent } = await open(page, "/?mode=widget", [], true);
  await form.getByRole("button", { name: "Request a call" }).click();
  await expect(page.getByText(/couldn’t confirm your request/)).toBeVisible();
  await expect(form).toBeVisible();
  await form.getByRole("button", { name: "Request a call" }).click();
  await expect(page.getByText("Your question is with SR University Admissions.")).toBeVisible();
  expect(sent[2].counsellor_update).toEqual(sent[1].counsellor_update);
});
