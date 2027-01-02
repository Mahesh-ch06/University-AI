// Public chat stays open without registration. Explicit contact requests use synthetic, mocked details.
import { expect, test, type Page, type Route } from "@playwright/test";
import { mockApi, settle, sseAnswer } from "./mockApi";

const FEE_Q = "What is the B.Tech CSE fee?";
const FEE_ANSWER = "B.Tech CSE tuition for 2027-28 is shown in the card below.";
const GATE = "Happy to help with the fees! Please add your name and 10-digit mobile number in the form below, and I'll "
  + "share the fee details right after.";

async function open(page: Page, opts: { name?: string; phone?: string; full?: boolean; rejectSave?: boolean } = {}) {
  const sent: string[] = [];
  const puts: any[] = [];
  const leads: string[] = [];
  page.on("request", request => {
    if (request.method() === "POST" && request.url().includes("/api/v1/leads")) leads.push(request.url());
  });
  let phoneOnFile = Boolean(opts.phone);
  let named = Boolean(opts.name);
  if (opts.name || opts.phone) {
    await page.addInitScript((d) => {
      localStorage.setItem("sru_student_lead", JSON.stringify(d));
    }, { name: opts.name || "", phone: opts.phone || "" });
  }
  await mockApi(page, {
    "/api/v1/agent/profile": async (route: Route, body: any) => {
      if (route.request().method() !== "PUT") return settle(route, { json: { profile: {} } });
      puts.push(body);
      if (opts.rejectSave) return settle(route, { status: 503, json: {} });
      if (body?.phone) phoneOnFile = true;
      if (/^my name is|^where/i.test(body?.name || "")) {
        return settle(route, { status: 422, json: { detail: "Please enter a valid name." } });
      }
      if (body?.name) named = true;
      return settle(route, { json: { status: "ok", profile: { name: body?.name || opts.name || "" } } });
    },
    "/api/v1/agent/stream": async (route: Route, body: any) => {
      const msg = String(body?.message || "");
      sent.push(msg);
      if (msg === "take my number" || msg === "old reply") {
        const reply = msg === "old reply"
          ? sseAnswer("Fill in the form below. <script>window.parent.postMessage({type:'OPEN_FORM'}, '*');</script>")
          : sseAnswer("Enter your mobile number below.", {
              cards: [{ type: "contact_details_form", reason: "profile_phone", missing: ["phone"] }],
            });
        return settle(route, { headers: { "Content-Type": "text/event-stream" }, body: reply });
      }
      if (msg === "Courses before my name") {
        return settle(route, { headers: { "Content-Type": "text/event-stream" }, body: named
          ? sseAnswer("Here is what I found about courses.")
          : sseAnswer("I’ll answer that in a moment.", { cards: [{ type: "contact_details_form", reason: "introduction",
              missing: ["name"], prompt: "I can tell you more about campus life. What should I call you?", held: true }] }) });
      }
      if (body?.contact_action) {
        const answer = body.contact_action === "phone_saved" ? FEE_ANSWER : body.contact_action === "name_saved"
          ? "Nice to meet you, Kiran!" : "You can continue exploring.";
        return settle(route, { headers: { "Content-Type": "text/event-stream" }, body: sseAnswer(answer,
          body.contact_action === "phone_skipped" ? {suggestions: ["Continue my fee estimate",
            "Explore programmes", "Tell me about placements at SRU"]} : {}) });
      }
      const fee = /fee/i.test(msg);
      const missing = [...(named ? [] : ["name"]), ...(phoneOnFile ? [] : ["phone"])];      // SRU, 2 Jan 2027: both
      const reply = fee && missing.length
        ? sseAnswer(GATE, { cards: [{ type: "contact_details_form", missing, reason: "fee" }] })
        : sseAnswer(fee ? FEE_ANSWER : `Here is what I found about ${msg.toLowerCase()}.`, sent.length === 2 && !opts.name && !fee
          ? {name_invitation: {reason: "introduction", prompt: "I can tell you more about campus life. What should I call you?"}} : {});
      return settle(route, { headers: { "Content-Type": "text/event-stream" }, body: reply });
    },
  });
  await page.goto(opts.full ? "/" : "/?mode=widget");
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await expect(box).toBeVisible();
  const ask = async (text: string) => {
    await box.fill(text);
    await box.press("Enter");
  };
  return { box, ask, sent, puts, leads };
}

/** Two answers, then the name question (SRU, 23 Dec 2026: nothing else goes on until the student gives a name). */
async function untilTheName(page: Page, chat: Awaited<ReturnType<typeof open>>) {
  await chat.ask("Hostels");
  await expect(page.getByText("Here is what I found about hostels.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Your name" })).toHaveCount(0);
  await chat.ask("Top recruiters");
  await expect(page.getByText("Here is what I found about top recruiters.")).toBeVisible();
  const intro = page.getByRole("region", { name: "Your name" });
  await expect(intro).toBeVisible();
  return intro;
}

for (const full of [false, true]) {
  test("after two answers nothing can be asked until the name is given, full=" + full, async ({ page }) => {
    const chat = await open(page, { full });
    const intro = await untilTheName(page, chat);
    // No way past it: no message box, no voice, no skip, and the buttons of the earlier answers wait.
    await expect(chat.box).toHaveCount(0);
    await expect(page.getByRole("button", { name: /voice|Send message|Not now|Skip/i })).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^(Reply|Edit)/ })).toHaveCount(0);
    for (const chip of await page.locator(".suggestion-chips-list button").all()) await expect(chip).toBeDisabled();
    await expect(page.getByLabel("Mobile Number")).toHaveCount(0);
    await intro.getByRole("button", { name: "Continue" }).click();        // empty: the form says what it needs
    await expect(intro.getByLabel("Your Name")).toBeFocused();
    for (const wrong of ["A", "12345"]) {
      await intro.getByLabel("Your Name").fill(wrong);
      await intro.getByRole("button", { name: "Continue" }).click();
      await expect(intro.getByRole("alert")).toBeVisible();
    }
    expect(chat.puts).toEqual([]);
    expect(chat.sent).toEqual(["Hostels", "Top recruiters"]);
    await intro.getByLabel("Your Name").fill("Kiran");
    await intro.getByLabel("Your Name").press("Enter");
    await expect(page.getByText("Nice to meet you, Kiran!")).toBeVisible();
    await expect(intro).toHaveCount(0);
    await chat.ask("Courses");
    await expect(page.getByText("Here is what I found about courses.")).toBeVisible();
    expect(chat.sent).toEqual(["Hostels", "Top recruiters", "Name saved", "Courses"]);
  });

  test("a new chat is no way around the name question, full=" + full, async ({ page }) => {
    const chat = await open(page, { full });
    const intro = await untilTheName(page, chat);
    await page.getByRole("button", { name: /new chat|reset chat/i }).filter({ visible: true }).first().click();
    await expect(page.getByText("Here is what I found about top recruiters.")).toHaveCount(0);
    await expect(intro).toBeVisible();
    await expect(chat.box).toHaveCount(0);
    await page.getByRole("button", { name: /placements/i }).filter({ visible: true }).first().click();
    expect(chat.sent).toEqual(["Hostels", "Top recruiters"]);
    await intro.getByLabel("Your Name").fill("Kiran");
    await intro.getByRole("button", { name: "Continue" }).click();
    await expect(page.getByText("Nice to meet you, Kiran!")).toBeVisible();
    await expect(chat.box).toBeEnabled();
  });
}

test("a question sent before the name is answered once the name is given", async ({ page }) => {
  const chat = await open(page);
  await chat.ask("Courses before my name");
  const intro = page.getByRole("region", { name: "Your name" });
  await intro.getByLabel("Your Name").fill("Kiran");
  await intro.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("Here is what I found about courses.")).toBeVisible();
  await expect(page.getByText("Courses before my name", { exact: true })).toHaveCount(1);
  expect(chat.sent).toEqual(["Courses before my name", "Courses before my name"]);
});

test("a sentence in the name field goes to the chat, two wrong words do not", async ({ page }) => {
  const chat = await open(page);
  const intro = await untilTheName(page, chat);
  await intro.getByLabel("Your Name").fill("Where hostel");
  await intro.getByRole("button", { name: "Continue" }).click();
  await expect(intro.getByRole("alert")).toContainText("valid name");
  await intro.getByLabel("Your Name").fill("My name is Kiran");
  await intro.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByText("My name is Kiran", { exact: true })).toBeVisible();
  await expect.poll(() => chat.sent).toEqual(["Hostels", "Top recruiters", "My name is Kiran"]);
});

test("an old name prompt cannot lock the input after reload", async ({ page }) => {
  await open(page);
  await page.evaluate(() => sessionStorage.setItem("sru_name_asked", "1"));
  await page.reload();
  await expect(page.getByRole("region", { name: "Your name" })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "Ask SRU Buddy" })).toBeEnabled();
});

test("a fee-first visitor can close the form and continue anonymously, without any fee", async ({ page }) => {
  const chat = await open(page);
  await chat.ask(FEE_Q);
  const form = page.getByRole("region", { name: "Student details" });
  await expect(form.getByLabel("Your Name")).toBeVisible();
  await expect(form.getByLabel("Mobile Number")).toHaveCount(0);
  await form.getByRole("button", { name: "Not now" }).click();
  await expect(form).toHaveCount(0);
  await expect(chat.box).toBeEnabled();
  await chat.ask("What about eligibility?");
  await expect(page.getByText(/here is what I found about what about eligibility/i)).toBeVisible();
  await expect(page.getByText(FEE_ANSWER)).toHaveCount(0);
  expect(chat.sent).toEqual([FEE_Q, "Not now", "What about eligibility?"]);
  expect(chat.puts).toEqual([]);
});

test("a fee question asks the mobile number first; Not now closes the form and no fee is shown", async ({ page }) => {
  const chat = await open(page, { name: "Kiran Rao" });
  await chat.ask(FEE_Q);
  await expect(page.getByText(GATE)).toBeVisible();
  const form = page.getByRole("region", { name: "Student details" });
  await expect(form.getByRole("heading", { name: "Mobile number" })).toBeVisible();
  await expect(chat.box).toBeEnabled();                                              // they may ask why it is needed first
  await form.getByRole("button", { name: "Not now" }).click();
  await expect(form).toHaveCount(0);
  await expect(chat.box).toBeEnabled();
  await expect(page.getByText(FEE_ANSWER)).toHaveCount(0);
  expect(chat.sent).toEqual([FEE_Q, "Not now"]);                                            // the fee question is not re-sent
  expect(chat.puts.filter((p) => p?.phone)).toEqual([]);
});

for (const full of [false, true]) {
  test("declining fees offers public topics without replay or a lead, full=" + full, async ({ page }) => {
    await page.setViewportSize({ width: full ? 1280 : 360, height: 800 });
    const chat = await open(page, { full });
    await chat.ask(FEE_Q);
    await page.getByRole("button", { name: "Not now" }).click();
    const options = page.locator(".suggestion-chips-list").last();
    await expect(options.getByRole("button")).toHaveCount(3);
    const action = options.getByRole("button", { name: "Tell me about placements at SRU" });
    await expect(action).toBeVisible();
    if (!full) {
      const rect = await action.boundingBox();
      expect(rect!.height).toBeGreaterThanOrEqual(44);
      expect(rect!.x + rect!.width).toBeLessThanOrEqual(360);
    }
    await action.focus();
    await page.keyboard.press("Enter");
    await expect(page.locator(".message-bubble-row.assistant").last().locator(".suggestion-chips-list")).toHaveCount(0);
    await expect(page.getByText("Here is what I found about tell me about placements at sru.")).toBeVisible();
    expect(chat.sent).toEqual([FEE_Q, "Not now", "Tell me about placements at SRU"]);
    expect(chat.puts).toEqual([]);
    expect(chat.leads).toEqual([]);
  });
}

test("a confirmed phone action resumes the held fee question", async ({ page }) => {
  const chat = await open(page, { name: "Kiran Rao" });
  await chat.ask(FEE_Q);
  const form = page.getByRole("region", { name: "Student details" });
  await form.getByLabel("Mobile Number").fill("9876511111");
  await form.getByRole("button", { name: "View Fee Details" }).click();
  await expect(page.getByText(FEE_ANSWER)).toBeVisible();
  expect(chat.sent).toEqual([FEE_Q, "View fee details"]);
  expect(chat.puts.some((p) => p?.phone === "9876511111")).toBe(true);
});

for (const full of [false, true]) {
  test('the name question saves only a name before the separate fee request, full=' + full, async ({page}) => {
    await page.setViewportSize({ width: full ? 1280 : 375, height: 825 });
    const chat = await open(page, {full});
    await chat.ask("Hostels");
    await expect(page.getByText("Here is what I found about hostels.")).toBeVisible();
    await chat.ask("Top recruiters");
    const intro = page.getByRole("region", {name: "Your name"});
    await expect(intro.getByRole("heading")).toHaveText("I can tell you more about campus life. What should I call you?");
    await expect(chat.box).toHaveCount(0);
    await expect(intro.getByLabel("Your Name")).toBeFocused();            // a mouse or trackpad: no keyboard to open
    await expect(page.getByLabel("Mobile Number")).toHaveCount(0);
    await intro.getByLabel("Your Name").fill("Kiran Rao");
    await intro.getByRole("button", {name: "Continue"}).click();
    await expect(intro).toHaveCount(0);
    await expect(page.getByText("Nice to meet you, Kiran!")).toBeVisible();
    expect(chat.sent).toEqual(["Hostels", "Top recruiters", "Name saved"]);
    expect(chat.puts).toHaveLength(1);
    expect(chat.puts[0]).toMatchObject({name: "Kiran Rao", phone: null});
    await expect(page.getByLabel("Mobile Number")).toHaveCount(0);
    await chat.ask(FEE_Q);
    await expect(page.getByLabel("Mobile Number")).toBeVisible();            // the name is known: only the number is asked
    await expect(page.getByLabel("Your Name")).toHaveCount(0);
    await page.getByLabel("Mobile Number").fill("9876511111");
    await page.getByRole("region", {name: "Student details"}).getByRole("button", {name: /View Fee Details/}).click();
    await expect(page.getByText(FEE_ANSWER)).toBeVisible();
    expect(chat.sent.slice(3)).toEqual([FEE_Q, "View fee details"]);
    expect(chat.puts.filter(p => p.phone)[0].name).toBeNull();
  });
}

test("a first-turn fee request takes the name, then the mobile, and only then shows the fee", async ({page}) => {
  const chat = await open(page);
  await chat.ask(FEE_Q);
  const form = page.getByRole("region", {name: "Student details"});
  await form.getByLabel("Your Name").fill("1");
  await form.getByRole("button", {name: "Continue"}).click();
  await expect(form.getByRole("alert")).toBeVisible();
  expect(chat.puts).toHaveLength(0);
  await form.getByLabel("Your Name").fill("Kiran Rao");
  await form.getByRole("button", {name: "Continue"}).click();
  await expect(form.getByLabel("Mobile Number")).toBeVisible();
  await expect(page.getByText(FEE_ANSWER)).toHaveCount(0);
  expect(chat.puts).toHaveLength(1);
  await form.getByLabel("Mobile Number").fill("123");
  await form.getByRole("button", {name: /View Fee Details/}).click();
  await expect(form.getByRole("alert")).toBeVisible();
  expect(chat.puts).toHaveLength(1);
  await form.getByLabel("Mobile Number").fill("9876511111");
  await form.getByRole("button", {name: /View Fee Details/}).click();
  await expect(page.getByText(FEE_ANSWER)).toBeVisible();
  expect(chat.sent).toEqual([FEE_Q, "View fee details"]);
  await expect(page.getByText(FEE_Q, {exact:true})).toHaveCount(1);
  expect(chat.puts.at(-1)).toMatchObject({name: "Kiran Rao", phone: "9876511111"});
  await expect(form).toHaveCount(0);
  expect(chat.leads).toEqual([]);
});

for (const full of [false, true]) {
  test("take my number opens the mobile form without replay or a lead, full=" + full, async ({page}) => {
    const chat = await open(page, {full});
    await chat.ask("take my number");
    const form = page.getByRole("region", {name: "Student details"});
    await expect(form.getByLabel("Your Name")).toHaveCount(0);
    await form.getByLabel("Mobile Number").fill("9000012345");
    await form.getByRole("button", {name: "Save number"}).click();
    await expect(page.getByText("Mobile number saved.")).toBeVisible();
    await expect(form).toHaveCount(0);
    expect(chat.puts).toHaveLength(1);
    expect(chat.puts[0]).toMatchObject({name: null, phone: "9000012345"});
    await chat.ask(FEE_Q);                                                        // the number alone shows no fee
    await expect(form.getByLabel("Mobile Number")).toHaveCount(0);
    await expect(page.getByText(FEE_ANSWER)).toHaveCount(0);
    await form.getByLabel("Your Name").fill("Kiran Rao");
    await form.getByRole("button", {name: "Continue"}).click();
    await expect(page.getByText(FEE_ANSWER)).toBeVisible();
    await expect(form).toHaveCount(0);
    expect(chat.sent).toEqual(["take my number", FEE_Q, "View fee details"]);
    expect(chat.puts.at(-1)).toMatchObject({name: "Kiran Rao", phone: null});
    expect(chat.leads).toEqual([]);
    await expect(page.getByText("Mobile number saved.")).toHaveCount(0);
  });
}

test("a failed profile save stays editable and can be dismissed", async ({page}) => {
  const chat = await open(page, {rejectSave: true});
  await chat.ask("take my number");
  const form = page.getByRole("region", {name: "Student details"});
  await form.getByLabel("Mobile Number").fill("9000012345");
  await form.getByRole("button", {name: "Save number"}).click();
  await expect(form.getByRole("alert")).toContainText("Couldn’t save");
  await form.getByRole("button", {name: "Not now"}).click();
  await chat.ask("Hostels");
  await expect(page.getByText("Here is what I found about hostels.")).toBeVisible();
  expect(chat.sent).toEqual(["take my number", "Hostels"]);
  expect(chat.leads).toEqual([]);
});

test("an old assistant form command stays out of the conversation", async ({page}) => {
  const chat = await open(page);
  await chat.ask("old reply");
  await expect(page.getByText(/To save a mobile number/)).toBeVisible();
  await expect(page.getByText(/postMessage|OPEN_FORM|<script>/)).toHaveCount(0);
  await expect(page.getByLabel("Mobile Number")).toHaveCount(0);
});
