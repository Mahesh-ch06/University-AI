/*
 * Contact timing (docs/85, owner's rule, Dec 2026). The API is mocked; names and numbers are synthetic.
 *
 * - The first questions are answered at once: no form before them.
 * - After two answers the chat asks "What can I call you?" in its own small card. There is no skip: the input waits
 *   until a name is given, and only the name is saved.
 * - A fee question before the mobile number gets the contact form from the server. Its number step keeps "Not now",
 *   which closes the form and drops the held fee question; with the number, the question is sent again and answered.
 */
import { expect, test, type Page, type Route } from "@playwright/test";
import { mockApi, settle, sseAnswer } from "./mockApi";

const FEE_Q = "What is the B.Tech CSE fee?";
const FEE_ANSWER = "B.Tech CSE tuition for 2027-28 is shown in the card below.";
const GATE = "Happy to help with the fees! Please add your 10-digit mobile number in the form below, and I'll share "
  + "the fee details right after.";

async function open(page: Page, opts: { name?: string; phone?: string } = {}) {
  const sent: string[] = [];
  const puts: any[] = [];
  let phoneOnFile = Boolean(opts.phone);
  if (opts.name || opts.phone) {
    await page.addInitScript((d) => {
      localStorage.setItem("sru_student_lead", JSON.stringify(d));
    }, { name: opts.name || "", phone: opts.phone || "" });
  }
  await mockApi(page, {
    "/api/v1/agent/profile": async (route: Route, body: any) => {
      if (route.request().method() !== "PUT") return settle(route, { json: { profile: {} } });
      puts.push(body);
      if (body?.phone) phoneOnFile = true;
      return settle(route, { json: { status: "ok", profile: { name: body?.name || opts.name || "" } } });
    },
    "/api/v1/agent/stream": async (route: Route, body: any) => {
      const msg = String(body?.message || "");
      sent.push(msg);
      const fee = /fee/i.test(msg);
      const reply = fee && !phoneOnFile
        ? sseAnswer(GATE, { cards: [{ type: "contact_details_form", missing: opts.name ? ["phone"] : ["name", "phone"],
          reason: "fee" }] })
        : sseAnswer(fee ? FEE_ANSWER : `Here is what I found about ${msg.toLowerCase()}.`);
      return settle(route, { headers: { "Content-Type": "text/event-stream" }, body: reply });
    },
  });
  await page.goto("/?mode=widget");
  const box = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  await expect(box).toBeVisible();
  const ask = async (text: string) => {
    await box.fill(text);
    await box.press("Enter");
  };
  return { box, ask, sent, puts };
}

test("the first questions are answered at once, then the chat asks the name, with no skip", async ({ page }) => {
  const chat = await open(page);
  await chat.ask("Tell me about the library");
  await expect(page.getByText("Here is what I found about tell me about the library.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Your name" })).toHaveCount(0);       // nothing asked yet
  await expect(page.getByRole("region", { name: "Student details" })).toHaveCount(0);

  await chat.ask("What clubs are there?");
  await expect(page.getByText("Here is what I found about what clubs are there?.")).toBeVisible();
  const card = page.getByRole("region", { name: "Your name" });
  await expect(card.getByRole("heading", { name: "What can I call you?" })).toBeVisible();
  await expect(card.getByRole("button", { name: /not now|skip/i })).toHaveCount(0);   // no skip for the name
  await expect(chat.box).toBeDisabled();
  await expect(chat.box).toHaveAttribute("placeholder", "Tell me your name above to keep chatting");

  await card.getByLabel("Your Name").fill("Kiran Rao");
  await card.getByRole("button", { name: "Continue →" }).click();
  await expect(card).toHaveCount(0);
  expect(chat.puts).toEqual([expect.objectContaining({ name: "Kiran Rao", phone: null })]);   // the name only
  await expect(chat.box).toBeEnabled();
  expect(chat.sent).toEqual(["Tell me about the library", "What clubs are there?"]);     // nothing sent for it
});

test("the name card stays after a reload until a name is given", async ({ page }) => {
  const chat = await open(page);
  await chat.ask("Tell me about the library");
  await expect(page.getByText("Here is what I found about tell me about the library.")).toBeVisible();
  await chat.ask("What clubs are there?");
  await expect(page.getByRole("region", { name: "Your name" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("region", { name: "Your name" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toBeDisabled();
});

test("a fee question asks the mobile number first; Not now closes the form and no fee is shown", async ({ page }) => {
  const chat = await open(page, { name: "Kiran Rao" });
  await chat.ask(FEE_Q);
  await expect(page.getByText(GATE)).toBeVisible();
  const form = page.getByRole("region", { name: "Student details" });
  await expect(form.getByRole("heading", { name: "Thanks, Kiran! Your mobile number" })).toBeVisible();
  await expect(chat.box).toBeDisabled();
  await form.getByRole("button", { name: "Not now" }).click();
  await expect(form).toHaveCount(0);
  await expect(chat.box).toBeEnabled();
  await expect(page.getByText(FEE_ANSWER)).toHaveCount(0);
  expect(chat.sent).toEqual([FEE_Q]);                                            // the fee question is not re-sent
  expect(chat.puts.filter((p) => p?.phone)).toEqual([]);
});

test("with the mobile number the held fee question is sent again and answered", async ({ page }) => {
  const chat = await open(page, { name: "Kiran Rao" });
  await chat.ask(FEE_Q);
  const form = page.getByRole("region", { name: "Student details" });
  await form.getByLabel("Mobile Number").fill("9876511111");
  await form.getByRole("button", { name: "Continue →" }).click();
  await expect(page.getByText(FEE_ANSWER)).toBeVisible();
  expect(chat.sent).toEqual([FEE_Q, FEE_Q]);
  expect(chat.puts.some((p) => p?.phone === "9876511111")).toBe(true);
});
