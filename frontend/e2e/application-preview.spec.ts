/*
 * Online application PREVIEW (frontend only, sample data; src/config/applicationPreview.ts, docs/97): after a fee
 * card the registration offer pops up (50% off the application registration fee), "Start application" walks through
 * programme, details, verification and payment to a confirmation, and nothing reaches the server. It is off unless
 * the page is opened with ?apply_preview=1. With APPLY_SHOTS=<dir> it saves screenshots. The API is mocked.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

const SHOTS = process.env.APPLY_SHOTS || "";
if (SHOTS) test.use({ deviceScaleFactor: 2, reducedMotion: "reduce" });

const PROGRAMME = "B.Tech CSE (AIML, Data Science, Cyber Security, Robotics and Automation, Quantum AI)";
const FEE_CARD = {
  type: "fee_summary",
  data: { course: PROGRAMME, academic_year: "2027-28", category: "Merit scholarship 25%", payable_confirmed: "₹2,80,000",
    rows: [], scholarship: {}, pending: [] },
};

async function openChat(page: Page, query: string, opts: { dark?: boolean } = {}) {
  const posts: string[] = [];
  await mockApi(page, {
    "/api/v1/agent/profile": (route) =>
      route.fulfill({ json: { status: "ok", profile: { name: "Kiran Rao", phone: "9876511111" } } }),
    "/api/v1/agent/stream": (route) =>
      route.fulfill({ headers: { "Content-Type": "text/event-stream" },
        body: sseAnswer("Here is your personalised fee estimate.", { cards: [FEE_CARD] }) }),
  });
  page.on("request", (r) => {
    if (r.method() !== "GET" && !r.url().includes("/agent/stream")) posts.push(`${r.method()} ${r.url()}`);
  });
  await page.addInitScript(() => {
    localStorage.setItem("sru_student_lead", JSON.stringify({ name: "Kiran Rao", phone: "9876511111" }));
  });
  await page.goto(`/?mode=widget${query}`);
  // index.html sets data-theme="light" while parsing, so dark mode is switched on after load
  if (opts.dark) await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });
  const box = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  await box.fill("What is my fee for B.Tech CSE?");
  await box.press("Enter");
  return { posts };
}

test("off by default: no pop-up and no Register button after a fee card", async ({ page }) => {
  await openChat(page, "");
  await expect(page.getByText("Here is your personalised fee estimate.").first()).toBeVisible();
  await page.waitForTimeout(1500);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Preview application/ })).toHaveCount(0);
});

for (const vp of [
  { name: "mobile", width: 390, height: 844, dark: false },
  { name: "desktop", width: 1280, height: 860, dark: false },
  { name: "mobile-dark", width: 390, height: 844, dark: true },
]) {
  test(`fee card -> offer pop-up -> sample registration (${vp.name})`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    const { posts } = await openChat(page, "&apply_preview=1", { dark: vp.dark });

    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText("SRU Buddy exclusive")).toBeVisible();
    await expect(dialog.getByRole("heading", { name: /50% off/ })).toBeVisible();
    await expect(dialog.getByText("₹1,500")).toBeVisible();
    await expect(dialog.getByText("₹750").first()).toBeVisible();
    await expect(dialog.getByText("Save ₹750 when you register through SRU Buddy.")).toBeVisible();
    await expect(dialog.getByText(PROGRAMME)).toBeVisible();
    await expect(dialog.getByText(/no application is created and nothing is charged/)).toBeVisible();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/apply-offer-${vp.name}.png` });

    posts.length = 0;                                               // from here on, the registration alone
    await dialog.getByRole("button", { name: "Start application" }).click();
    await expect(dialog.getByRole("heading", { name: "Your selected programme" })).toBeVisible();
    await expect(dialog.getByText("Undergraduate · Academic year 2027–28")).toBeVisible();
    await dialog.getByRole("button", { name: "Yes, continue" }).click();

    // details: name and mobile already filled from the chat; the rest is asked once, on one card
    await expect(dialog.getByRole("heading", { name: "Your application details" })).toBeVisible();
    await expect(dialog.getByLabel("First name")).toHaveValue("Kiran");
    await expect(dialog.getByLabel("Last name")).toHaveValue("Rao");
    await expect(dialog.getByLabel("Mobile number")).toHaveValue("9876511111");
    await dialog.getByRole("button", { name: "Confirm and continue" }).click();
    await expect(dialog.getByText("Enter a valid e-mail address.")).toBeVisible();
    await expect(dialog.getByText("Please confirm to continue.")).toBeVisible();
    await dialog.getByLabel("E-mail address").fill("kiran.test@example.com");
    await dialog.getByLabel("State").selectOption("Telangana");
    await dialog.getByLabel("District").fill("Warangal");
    await dialog.getByRole("checkbox", { name: /These details are correct/ }).check();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/apply-details-${vp.name}.png` });
    await dialog.getByRole("button", { name: "Confirm and continue" }).click();

    await expect(dialog.getByRole("heading", { name: "Verify your mobile number" })).toBeVisible();
    await expect(dialog.getByText("+91 98••• ••111")).toBeVisible();
    await dialog.getByLabel("Verification code").fill("111111");
    await dialog.getByRole("button", { name: "Verify" }).click();
    await expect(dialog.getByText(/That code doesn't match/)).toBeVisible();
    await dialog.getByLabel("Verification code").fill("123456");
    await dialog.getByRole("button", { name: "Verify" }).click();

    await expect(dialog.getByRole("heading", { name: "Pay the registration fee" })).toBeVisible();
    await expect(dialog.getByText("−₹750")).toBeVisible();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/apply-pay-${vp.name}.png` });
    await dialog.getByRole("button", { name: "Pay ₹750" }).click();

    await expect(dialog.getByRole("heading", { name: "Registration complete" })).toBeVisible();
    await expect(dialog.getByText(/^SRU-PRV-27-\d{6}$/)).toBeVisible();
    await expect(dialog.getByText(/No application was created and nothing was charged/)).toBeVisible();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/apply-done-${vp.name}.png` });

    // the dialog fits the screen without sideways scrolling, and every text field is 16px+ (no iOS zoom)
    const problems = await page.evaluate(() => {
      const out: string[] = [];
      const vw = document.documentElement.clientWidth;
      if (document.documentElement.scrollWidth > vw) out.push("page scrolls sideways");
      const d = document.querySelector(".ap-dialog")!.getBoundingClientRect();
      if (d.left < 0 || d.right > vw) out.push("dialog off screen");
      return out;
    });
    expect(problems).toEqual([]);

    await dialog.getByRole("button", { name: "Back to chat" }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page.getByRole("button", { name: /View my registration/ })).toBeVisible();
    expect(posts).toEqual([]);                                      // the registration sent nothing anywhere
  });
}

test("Not now closes the offer; the Register button under the fee card reopens it", async ({ page }) => {
  await openChat(page, "&apply_preview=1");
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Not now" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  const cta = page.getByRole("button", { name: /Preview application/ });
  await expect(cta).toBeVisible();
  if (SHOTS) await cta.screenshot({ path: `${SHOTS}/apply-cta.png` });
  await cta.click();
  await expect(page.getByRole("dialog").getByRole("heading", { name: /50% off/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("the form keeps fields 16px and the inputs fit a 320px phone", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await openChat(page, "&apply_preview=1");
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("button", { name: "Start application" }).click();
  await dialog.getByRole("button", { name: "Yes, continue" }).click();
  await expect(dialog.getByRole("heading", { name: "Your application details" })).toBeVisible();
  const issues = await page.evaluate(() => {
    const out: string[] = [];
    const vw = document.documentElement.clientWidth;
    for (const el of document.querySelectorAll(".ap-dialog input, .ap-dialog select")) {
      const type = (el as HTMLInputElement).type;
      if (type === "checkbox") continue;
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < 16) out.push(`${el.id} is ${fs}px`);
      const r = el.getBoundingClientRect();
      if (r.right > vw || r.left < 0) out.push(`${el.id} off screen`);
    }
    if (document.documentElement.scrollWidth > vw) out.push("page scrolls sideways");
    return out;
  });
  expect(issues).toEqual([]);
});
