/*
 * docs/85: the name and number are asked with the contact form, never in text (the number only for a fee question). When this browser already holds
 * them but the server lost them (an earlier save failed), the chat saves them again and sends the question again
 * once: no form and no repeated "please share your name" message. If the server still asks after that, the
 * contact form opens (never a loop).
 */
import { expect, test, type Route } from "@playwright/test";
import { mockApi, settle, sseAnswer } from "./mockApi";

const QUESTION = "What is the B.Tech CSE tuition fee?";
const GATE = "Happy to help with the fees! Please add your 10-digit mobile number in the form below, and I'll share "
  + "the fee details right after.";
const ANSWER = "B.Tech CSE tuition for 2027-28 is ₹3,40,000 a year, before any scholarship.";
const CARD = { type: "contact_details_form", missing: ["phone"], reason: "fee" };

async function setUp(page: import("@playwright/test").Page, gateEveryTime: boolean) {
  const asked: string[] = [];
  let puts = 0;
  await page.addInitScript(() => {
    localStorage.setItem("sru_student_lead", JSON.stringify({ name: "Asha Verma", phone: "9000000001" }));
  });
  await mockApi(page, {
    "/api/v1/agent/profile": async (route: Route) => {
      if (route.request().method() !== "PUT") return settle(route, { json: { profile: {} } });
      puts += 1;
      // the page-load sync fails (the server lost the details); the chat's own save then works
      if (puts === 1) return settle(route, { status: 503, json: { detail: "busy" } });
      return settle(route, { json: { status: "ok", profile: { name: "Asha Verma", phone: "******0001" } } });
    },
    "/api/v1/agent/stream": async (route: Route, body: any) => {
      asked.push(body?.message);
      const gate = gateEveryTime || asked.length === 1;
      return settle(route, {
        headers: { "Content-Type": "text/event-stream" },
        body: gate ? sseAnswer(GATE, { cards: [CARD] }) : sseAnswer(ANSWER),
      });
    },
  });
  await page.goto("/?mode=widget");
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await box.fill(QUESTION);
  await box.press("Enter");
  return { asked, puts: () => puts };
}

test("details held in this browser are saved again and the question is answered, with no form", async ({ page }) => {
  const run = await setUp(page, false);
  await expect(page.getByText(ANSWER).first()).toBeVisible();
  expect(run.asked).toEqual([QUESTION, "View fee details"]);                 // resume action sent once
  expect(run.puts()).toBeGreaterThanOrEqual(2);                    // ...after the details were saved again
  await expect(page.getByText(GATE)).toHaveCount(0);               // the gate message is not left in the chat
  await expect(page.getByRole("region", { name: "Student details" })).toHaveCount(0);
  await expect(page.getByText(QUESTION)).toHaveCount(1);           // the question is shown once
});

test("if the server still asks after the re-save, the contact form opens instead of looping", async ({ page }) => {
  const run = await setUp(page, true);
  await expect(page.getByRole("region", { name: "Student details" })).toBeVisible();
  expect(run.asked).toEqual([QUESTION, "View fee details"]);                 // never a third time
});
