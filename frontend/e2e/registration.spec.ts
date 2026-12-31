/**
 * Registering with SR University from the chat (docs/126), against a stand-in for our server. Made-up students only.
 * What our server sends to the university is tested in backend/tests/test_registration.py.
 */
import { expect, test, type Page } from "@playwright/test";
import { API, mockApi, sseAnswer } from "./mockApi";

const LINK = "https://applicant.sru.edu.in/auto-login/secret-of-this-student";
const OPTIONS = {
  open: true,
  courses: [
    { name: "B.Tech. (CSE)", level: "ug", programs: ["btech_cse"] },
    { name: "BBA", level: "ug", programs: ["bba", "bba_specialised"] },
    { name: "M.Sc. (Agriculture)", level: "pg", programs: ["msc"] },
    { name: "M.Sc. (Computer Science)", level: "pg", programs: ["msc"] },
  ],
  states: [{ code: "AP", name: "Andhra Pradesh" }, { code: "TG", name: "Telangana" }],
  consent: "I agree to share these details with SR University, which may contact me about my application.",
  sign_in_url: "https://applicant.sru.edu.in/",
  apply_url: "https://admission.sru.edu.in/",
};
const REGISTERED = { status: "registered", course: "B.Tech. (CSE)", system_id: "SRU27000001", url: LINK };
// The form registers a student. It says nothing about paying until the CRM team has set that up for SRU Buddy.
const ABOUT_PAYING = /₹|%|discount|offer|\bpay|\bfee/i;
const ended = (status: string) => ({ status, course: null, system_id: null, url: null });
const feeCard = (program_key: string, applicant?: string) => ({
  type: "fee_tuition",
  data: { program_key, program: program_key, applicant, snapshot_id: program_key, rows: [], academic_year: "2027-28" },
});

type Reply = object | { http: number; json: object };

/** The chat with a stand-in server. `replies` answers the registrations one after another; the last one stays. */
async function openChat(page: Page, replies: Reply[] = [REGISTERED], { open = true, widget = false, card = feeCard("btech_cse") as object | null, answer = "Here is your fee." } = {}) {
  const sent: any[] = [];
  const asked: string[] = [];
  await mockApi(page, {
    "/api/v1/agent/stream": (route) => route.fulfill({
      headers: { "Content-Type": "text/event-stream" }, body: sseAnswer(answer, { cards: card ? [card] : [] }),
    }),
    "/api/v1/registrations/options": (route) => route.fulfill({ json: { ...OPTIONS, open } }),
    "/api/v1/registrations/cities/TG": (route) => route.fulfill({ json: ["Hanamkonda", "Hyderabad", "Warangal"] }),
    "/api/v1/registrations": (route, body) => {
      sent.push(body);
      const reply: any = replies[Math.min(sent.length, replies.length) - 1];
      return route.fulfill(reply.http ? { status: reply.http, json: reply.json } : { json: reply });
    },
    "/api/v1/registrations/continue": (route) => {
      asked.push(route.request().headers()["x-session-id"]);
      return route.fulfill({ json: REGISTERED });
    },
  });
  await page.context().route("https://applicant.sru.edu.in/**", (route) =>
    route.fulfill({ contentType: "text/html", body: "<title>Application</title>" }));
  await page.goto(widget ? "/?mode=widget" : "/");
  return { sent, asked };
}

async function ask(page: Page, question = "fee for CSE") {
  const box = page.locator("textarea").first();
  await box.fill(question);
  await box.press("Enter");
}

const dialog = (page: Page) => page.getByRole("dialog");
const openForm = (page: Page) => page.getByRole("button", { name: /Register with SR University/ }).last().click();

async function fillIn(page: Page, patch: Record<string, string> = {}) {
  const d = { name: "Asha Rao", mobile: "9000012345", email: "asha.rao@example.com", city: "Warangal", ...patch };
  const form = dialog(page);
  await form.getByLabel("Student's full name").fill(d.name);
  await form.getByLabel("Mobile number").fill(d.mobile);
  await form.getByLabel("E-mail address").fill(d.email);
  await form.getByLabel("State").selectOption({ label: "Telangana" });
  await form.getByLabel(/City or town/).fill(d.city);
  await form.getByRole("checkbox").check();
  await form.getByRole("button", { name: "Continue" }).click();
}

for (const [name, viewport, widget] of [
  ["phone", { width: 390, height: 844 }, true], ["laptop", { width: 1366, height: 768 }, false],
] as const) {
  test(`${name}: from the fee to the student's own application`, async ({ page, context }) => {
    await page.setViewportSize(viewport);
    const { sent } = await openChat(page, [REGISTERED], { widget });
    await expect(page.getByRole("button", { name: /Register with SR University/ })).toHaveCount(widget ? 0 : 1);  // the menu
    await ask(page);
    await openForm(page);
    const form = dialog(page);
    await expect(form.getByRole("heading", { name: "Register with SR University" })).toBeFocused();
    await expect(form.getByLabel("Programme")).toHaveValue("B.Tech. (CSE)");
    await expect(form.getByRole("checkbox")).not.toBeChecked();
    await expect(form).not.toContainText(ABOUT_PAYING);
    await fillIn(page);

    await expect(form.getByRole("heading", { name: "Check your details" })).toBeFocused();
    for (const fact of ["B.Tech. (CSE)", "Asha Rao", "+91 90000 12345", "asha.rao@example.com", "Warangal, Telangana"]) {
      await expect(form).toContainText(fact);
    }
    expect(sent).toHaveLength(0);
    await form.getByRole("button", { name: "Register", exact: true }).click();

    await expect(form.getByRole("heading", { name: "You're registered" })).toBeVisible();
    await expect(form).toContainText("SRU27000001");
    await expect(form).not.toContainText(ABOUT_PAYING);
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({
      name: "Asha Rao", mobile: "9000012345", email: "asha.rao@example.com", course: "B.Tech. (CSE)", state_code: "TG",
      city: "Warangal", consent: true,
    });

    // The sign-in link is in no address, attribute or storage, only behind the button.
    expect(await page.content()).not.toContain("secret-of-this-student");
    const stored = await page.evaluate(() => JSON.stringify({ ...localStorage }) + JSON.stringify({ ...sessionStorage }));
    expect(stored).not.toContain("secret-of-this-student");
    expect(stored).not.toContain("asha.rao@example.com");
    const [tab] = await Promise.all([
      context.waitForEvent("page"), form.getByRole("button", { name: "Open my application" }).click(),
    ]);
    await expect(tab).toHaveURL(LINK);
    expect(await tab.evaluate(() => window.opener)).toBeNull();

    await form.getByRole("button", { name: "Close" }).click();
    await expect(form).toHaveCount(0);
    await expect(page.getByRole("button", { name: /Continue my application/ }).last()).toBeVisible();
  });
}

test("the menu and the button are there only while registration is open", async ({ page }) => {
  await openChat(page, [], { open: false, answer: "Apply at https://admission.sru.edu.in/ any time." });
  await ask(page);
  await expect(page.getByText("any time.")).toBeVisible();
  await expect(page.getByRole("button", { name: /Register with SR University/ })).toHaveCount(0);
});

test("one button, under the newest answer that leads to admission", async ({ page }) => {
  await openChat(page, [], { widget: true });
  await ask(page);
  const button = page.getByRole("button", { name: /Register with SR University/ });
  await expect(button).toHaveCount(1);
  await ask(page, "fee for CSE again");
  await expect(page.getByText("Here is your fee.")).toHaveCount(2);
  await expect(button).toHaveCount(1);
  const answers = page.locator("[data-role=assistant]").filter({ hasText: "Here is your fee." });
  await expect(answers.last().getByRole("button", { name: /Register with SR University/ })).toHaveCount(1);
});

test("mistakes are shown at the field, and nothing is sent", async ({ page }) => {
  const { sent } = await openChat(page, [], { widget: true, card: null, answer: "Apply at https://admission.sru.edu.in/" });
  await ask(page, "how do I apply");
  await openForm(page);
  const form = dialog(page);
  await form.getByRole("button", { name: "Continue" }).click();
  await expect(form.getByLabel("Programme")).toBeFocused();
  for (const text of ["Choose your programme.", "Enter your full name in English letters.",
    "Enter a 10-digit Indian mobile number.", "Enter a valid e-mail address.", "Choose your state.",
    "Please tick this box to go on."]) await expect(form).toContainText(text);
  await form.getByLabel("Programme").selectOption("BBA");
  await expect(form).not.toContainText("Choose your programme.");
  await fillIn(page, { mobile: "12345" });
  await expect(form.getByLabel("Mobile number")).toBeFocused();
  await expect(form.getByLabel("Mobile number")).toHaveAccessibleDescription("Enter a 10-digit Indian mobile number.");
  expect(sent).toHaveLength(0);
});

test("a mistyped e-mail address can be corrected with one tap", async ({ page }) => {
  const { sent } = await openChat(page, [REGISTERED], { widget: true });
  await ask(page);
  await openForm(page);
  await fillIn(page, { email: "asha.rao@gamil.com" });
  await dialog(page).getByRole("button", { name: "Did you mean asha.rao@gmail.com?" }).click();
  await expect(dialog(page).getByText("Did you mean")).toHaveCount(0);
  await dialog(page).getByRole("button", { name: "Register", exact: true }).click();
  await expect(dialog(page)).toContainText("SRU27000001");
  expect(sent[0].email).toBe("asha.rao@gmail.com");
});

test("a number the university knows leads to the sign-in page", async ({ page }) => {
  const { sent } = await openChat(page, [ended("already_registered"), REGISTERED], { widget: true });
  await ask(page);
  await openForm(page);
  await fillIn(page);
  const form = dialog(page);
  await form.getByRole("button", { name: "Register", exact: true }).click();
  await expect(form.getByRole("heading", { name: "This mobile number is already registered" })).toBeVisible();
  await expect(form.getByRole("link", { name: "Go to the sign-in page" })).toHaveAttribute("href", OPTIONS.sign_in_url);
  await form.getByRole("button", { name: "Use another number" }).click();
  await expect(form.getByLabel("Mobile number")).toBeFocused();
  await form.getByLabel("Mobile number").fill("9000054321");
  await form.getByRole("button", { name: "Continue" }).click();
  await form.getByRole("button", { name: "Register", exact: true }).click();
  await expect(form).toContainText("SRU27000001");
  expect(sent.map((s) => s.mobile)).toEqual(["9000012345", "9000054321"]);
});

test("a lost answer, a refusal and a closed door each say what to do", async ({ page }) => {
  await openChat(page, [{ http: 503, json: { detail: "busy" } }, ended("refused"), ended("unavailable"), REGISTERED], { widget: true });
  await ask(page);
  await openForm(page);
  await fillIn(page);
  const form = dialog(page);
  await form.getByRole("button", { name: "Register", exact: true }).click();
  await expect(form.getByRole("heading", { name: "No answer yet" })).toBeVisible();
  await form.getByRole("button", { name: "Try again" }).click();
  await expect(form.getByRole("heading", { name: "The university didn't accept these details" })).toBeVisible();
  await expect(form.getByRole("link", { name: "Open the university's form" })).toHaveAttribute("href", OPTIONS.apply_url);
  await form.getByRole("button", { name: "Check my details" }).click();
  await expect(form.getByLabel("Student's full name")).toHaveValue("Asha Rao");
  await form.getByRole("button", { name: "Continue" }).click();
  await form.getByRole("button", { name: "Register", exact: true }).click();
  await expect(form.getByRole("heading", { name: "Registering here isn't possible now" })).toBeVisible();
  await form.getByRole("button", { name: "Try again here" }).click();
  await expect(form.getByRole("heading", { name: "You're registered" })).toBeVisible();
});

test("what the server refuses is shown where it belongs", async ({ page }) => {
  await openChat(page, [
    { http: 422, json: { detail: [{ type: "value_error", loc: ["body", "name"], msg: "no" }] } },
    { http: 429, json: { detail: "Too many attempts. Please try again later." } },
  ], { widget: true });
  await ask(page);
  await openForm(page);
  await fillIn(page, { name: "Test User" });
  const form = dialog(page);
  await form.getByRole("button", { name: "Register", exact: true }).click();
  await expect(form.getByLabel("Student's full name")).toBeFocused();
  await expect(form).toContainText("Enter your full name in English letters.");
  await form.getByLabel("Student's full name").fill("Asha Rao");
  await form.getByRole("button", { name: "Continue" }).click();
  await form.getByRole("button", { name: "Register", exact: true }).click();
  await expect(form.getByRole("alert")).toHaveText("Too many attempts. Please try again later.");
});

test("the details stay when the form is closed, and it cannot be closed while they are sent", async ({ page }) => {
  await openChat(page, [REGISTERED], { widget: true });
  let answer: () => void = () => {};
  const waiting = new Promise<void>((resolve) => { answer = resolve; });
  await page.route(`${API}/api/v1/registrations`, async (route) => {
    await waiting;
    await route.fulfill({ json: REGISTERED });
  });
  await ask(page);
  await openForm(page);
  const form = dialog(page);
  await form.getByLabel("Student's full name").fill("Asha R");
  await page.keyboard.press("Escape");
  await expect(form).toHaveCount(0);
  const opener = page.getByRole("button", { name: /Register with SR University/ });
  await expect(opener).toBeFocused();
  await opener.click();
  await expect(form.getByLabel("Student's full name")).toHaveValue("Asha R");
  await fillIn(page);
  await form.getByRole("button", { name: "Register", exact: true }).click();
  await expect(form.getByRole("button", { name: "Registering…" })).toBeDisabled();
  await expect(form.getByRole("button", { name: "Close" })).toBeDisabled();
  for (let i = 0; i < 3; i++) await page.keyboard.press("Escape");
  await expect(form.getByRole("button", { name: "Registering…" })).toBeVisible();
  answer();
  await expect(form.getByRole("heading", { name: "You're registered" })).toBeVisible();
});

test("the browser that registered can go on later; a new chat and another person cannot", async ({ page }) => {
  await page.addInitScript(() => {
    if (sessionStorage.getItem("seeded")) return;
    sessionStorage.setItem("seeded", "1");
    localStorage.setItem("sru_registration", JSON.stringify({ course: "B.Tech. (CSE)", system_id: "SRU27000001" }));
  });
  const { asked } = await openChat(page);
  await page.getByRole("button", { name: "Continue my application" }).click();
  const form = dialog(page);
  await expect(form).toContainText("SRU27000001");
  await expect(form.getByRole("button", { name: "Open my application" })).toBeEnabled();
  await form.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "Continue my application" }).click();
  await expect(form.getByRole("button", { name: "Open my application" })).toBeEnabled();
  expect(asked).toHaveLength(1);                    // the university counts these requests
  await form.getByRole("button", { name: "Register another student" }).click();
  await expect(form.getByLabel("Student's full name")).toHaveValue("");
  await form.getByRole("button", { name: "Close" }).click();

  await page.getByRole("button", { name: "New chat" }).first().click();
  await page.route(`${API}/api/v1/registrations/continue`, (route) => route.fulfill({ status: 404, json: { detail: "none" } }));
  await page.getByRole("button", { name: "Continue my application" }).click();
  await expect(form.getByRole("link", { name: "Sign in to your application" })).toHaveAttribute("href", OPTIONS.sign_in_url);
});

test("a fee for somebody else does not start with the name in the chat", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("sru_student_lead", JSON.stringify({ name: "Ravi Rao", phone: "9000012345" })));
  await openChat(page, [], { widget: true, card: feeCard("msc", "daughter") });
  await ask(page);
  await openForm(page);
  await expect(dialog(page).getByLabel("Student's full name")).toHaveValue("");
  await expect(dialog(page).getByLabel("Mobile number")).toHaveValue("9000012345");
  await expect(dialog(page).getByLabel("Programme")).toHaveValue("");        // two courses: the student chooses
});

for (const [name, viewport] of [["320 px phone", { width: 320, height: 568 }], ["phone on its side", { width: 740, height: 360 }]] as const) {
  test(`${name}: everything fits, and the field stays above the keyboard`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await openChat(page, [REGISTERED], { widget: true });
    await ask(page);
    await openForm(page);
    const form = dialog(page);
    expect(await form.evaluate((d) => d.scrollWidth <= d.clientWidth)).toBe(true);
    await form.getByLabel(/City or town/).focus();
    await page.setViewportSize({ width: viewport.width, height: Math.round(viewport.height * 0.55) });     // the keyboard
    await expect(form.getByLabel(/City or town/)).toBeInViewport({ ratio: 1 });
    await page.setViewportSize(viewport);
    await fillIn(page, { email: "a.very.long.address.of.a.student@a-very-long-domain-name.example.com" });
    expect(await form.evaluate((d) => d.scrollWidth <= d.clientWidth)).toBe(true);
    await form.getByRole("button", { name: "Register", exact: true }).click();
    await expect(form).toContainText("SRU27000001");
    expect(await form.evaluate((d) => d.scrollWidth <= d.clientWidth)).toBe(true);
  });
}
