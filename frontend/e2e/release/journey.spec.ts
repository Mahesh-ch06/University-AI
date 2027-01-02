/*
 * Release journey (Dec 2026 audit): production-default chat settings, the real backend and fee engine, a fake model.
 *   Choose CSE, enter board and marks without an interruption, then save a mobile number. Verify the scholarship,
 *   concessions, day scholar summary, semester schedule and hostel update. Share locally and reopen the chat.
 * The exact rupee amounts are checked wherever the estimate appears: the answer, the fee card, the shared image and
 * the reopened chat. Expected amounts are the fee engine's own (e2e/fixtures/engine-btech-cse-92.json).
 */
import { expect, test, type Page } from "@playwright/test";
import engine from "../fixtures/engine-btech-cse-92.json" with { type: "json" };

// Keep synthetic contact details in the two local release servers, even if a
// developer has a deployed API URL configured in their frontend environment.
test.use({ serviceWorkers: "block" });
test.beforeEach(async ({ context, baseURL }) => {
  const api = "http://127.0.0.1:" + (process.env.E2E_API_PORT || 8099);
  const web = "http://localhost:" + (process.env.E2E_WEB_PORT || 4175);
  expect(baseURL).toBe(web);
  await context.route("**/*", route => {
    const { origin } = new URL(route.request().url());
    return origin === web || origin === api ? route.continue() : route.abort();
  });
});

const DAY = engine.by_hostel.none.first_year_total_payable as string;          // ₹2,63,000
const HOSTEL = engine.by_hostel.non_ac_4.first_year_total_payable as string;   // ₹3,98,000 (incl. one-time hostel charges)
// The summary and payment schedule use the same semester totals.
const SEM1 = engine.by_hostel.none.sem1_total_payable as string;                     // ₹1,41,500
const SEM2 = engine.by_hostel.none.sem2_total_payable as string;                     // ₹1,21,500

async function say(page: Page, text: string) {
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await expect(box).toBeEnabled();
  await box.fill(text);
  await box.press("Enter");
}

async function tap(page: Page, label: string | RegExp) {
  await page.getByRole("button", { name: label }).filter({ visible: true }).last().click();
}

/** Two answers in, the name is asked for and nothing else goes on without it (SRU, 23 Dec 2026). */
async function giveName(page: Page) {
  const intro = page.getByRole("region", { name: "Your name" });
  await intro.getByLabel("Your name").fill("Asha Verma");
  await intro.getByRole("button", { name: "Continue" }).click();
  await expect(intro).toHaveCount(0);
}

/** The fee form: the name alone, then the number alone, and nothing to skip it with (SRU, 2 Jan 2027). */
async function giveDetails(page: Page, number: string, button: RegExp, name: string | null = "Asha Verma") {
  const gate = page.getByRole("region", { name: "Student details" });
  for (const [label, value, go] of [["Your name", name, "Continue"], ["Mobile number", number, button]] as const) {
    if (!value) continue;
    await expect(gate.getByLabel(label)).toBeVisible();
    await expect(gate.getByRole("textbox")).toHaveCount(1);
    await expect(gate.getByRole("button")).toHaveCount(1);
    await gate.getByLabel(label).fill(value);
    await gate.getByRole("button", { name: go }).click();
  }
}

/** Anything about a counsellor call: the question whether the student wants one, or the details it needs. */
const callCard = (page: Page) => page.locator(".buddy-update");

/** The card asks first. No name or number is requested until the student says yes. */
async function agreeToCall(page: Page) {
  const offer = page.getByRole("region", {name: "Would you like a counsellor to check and call you?"});
  await expect(offer).toBeVisible();
  await expect(offer.getByRole("textbox")).toHaveCount(0);
  await offer.getByRole("button", {name: "Request a call"}).click();
  const review = page.getByRole("form", {name: "Check before you send"});
  await expect(review).toBeVisible();
  return review;
}

async function scholarshipSteps(page: Page, number: string, formOnly: boolean, marks = "960") {
  await tap(page, /Calculate My Scholarship/i);
  await tap(page, "Undergraduate (UG)");
  const programmes = page.locator(".counsellor-program-card").last();
  await expect(programmes).not.toContainText("₹");
  await programmes.getByRole("button", {name: /Computer Science.*CSE/}).first().click();
  const intro = page.getByRole("region", {name: "Your name"});
  const gate = page.getByRole("region", {name: "Student details"});
  // The next step follows at once: neither the name nor the number may interrupt it.
  await expect(page.getByRole("button", {name: /Telangana Intermediate \(TSBIE\)/})).toBeVisible();
  await expect(intro).toHaveCount(0);
  await expect(gate).toHaveCount(0);
  await tap(page, /Telangana Intermediate \(TSBIE\)/);
  await tap(page, /Completed Intermediate/);
  if (formOnly) {
    await page.locator(".cm-marks-fixed-input").last().fill(marks);
    await page.locator(".cm-marks-submit").last().click();
  } else {
    await say(page, "12th 92%");
  }
  await expect(gate).toHaveCount(0);
  await expect(intro).toHaveCount(0);
  await tap(page, /^MPC/);
  await expect(gate).toBeVisible();
  await expect(intro).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText("₹3,40,000");
  await giveDetails(page, number, /View My Scholarship/);
  await expect(page.locator(".fp-concessions").last()).toBeVisible();
  const assessment = page.locator(".message-bubble-row.assistant").last();
  await expect(assessment).toContainText("Semester 1 tuition");
  await expect(assessment).not.toContainText(/Annual tuition|₹3,40,000|₹2,38,000|₹2,55,000/);
  if (marks === "580") {
    await expect(assessment).toContainText("₹1,70,000");
    await expect(assessment.locator("del")).toHaveCount(0);
  } else {
    await expect(assessment).toContainText(marks === "850" ? "25%" : "30%");
    await expect(assessment.locator("del")).toHaveText("₹1,70,000");
    await expect(assessment).toContainText(marks === "850" ? "₹1,27,500" : engine.by_hostel.none.per_semester_after_scholarship);
  }
}

async function expectTuitionOnly(page: Page, amount: string) {
  const tuition = page.locator(".fp-stage--tuition").last();
  await expect(tuition.locator(".fp-stage-amount")).toHaveText(amount);
  await expect(tuition).toContainText("Semester 1 · Tuition only");
  const strike = tuition.locator("s");
  if (amount === "₹1,70,000") await expect(strike).toHaveCount(0);
  else await expect(strike).toHaveText("₹1,70,000");
  const answer = page.locator(".message-bubble-row.assistant").last();
  await expect(answer).not.toContainText(/first.year|Semester 2|Examination fee|Enrolment fee|₹50,000|₹2,\d\d,000/i);
  await expect(page.locator(".fp-stage--schedule, .fp-table")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Share this fee card as an image" })).toHaveCount(0);
  return tuition;
}

test("12th 92% -> scholarship -> hostel -> share -> reopen: the engine's amounts everywhere", async ({ page }) => {
  expect(DAY).toBe("₹2,63,000");
  expect(HOSTEL).toBe("₹3,98,000");
  // what the shared image draws, and what is handed to the share sheet (nothing leaves the browser)
  await page.addInitScript(() => {
    const w = window as unknown as { __drawn: string[]; __shared: unknown[] };
    w.__drawn = [];
    w.__shared = [];
    const fill = CanvasRenderingContext2D.prototype.fillText;
    CanvasRenderingContext2D.prototype.fillText = function (text: string, x: number, y: number, max?: number) {
      w.__drawn.push(String(text));
      return max === undefined ? fill.call(this, text, x, y) : fill.call(this, text, x, y, max);
    };
    Object.defineProperty(navigator, "canShare", { configurable: true, value: () => true });
    Object.defineProperty(navigator, "share", {
      configurable: true,
      value: async (data: { title?: string; text?: string; files?: File[] }) => {
        w.__shared.push({ title: data.title, text: data.text, files: (data.files || []).map((f) => f.name) });
      },
    });
  });

  await page.goto("/");
  await scholarshipSteps(page, "9000012345", false);
  await tap(page, /None of these apply/);
  await tap(page, /day scholar/i);
  await tap(page, /manage|arrange my own/i);
  await expectTuitionOnly(page, engine.by_hostel.none.per_semester_after_scholarship);
  await tap(page, "View payment schedule");
  // stage 2 (same estimate): Semester 1 + Semester 2 = the day scholar's first-year total, answer and card
  await expect(page.getByText(SEM1).last()).toBeVisible();
  await expect(page.getByText(SEM2).last()).toBeVisible();
  await expect(page.getByText(DAY).last()).toBeVisible();
  await expect(page.getByText(/Outdated estimate/)).toHaveCount(0);      // stage 1 of the same estimate is not outdated
  await tap(page, "View complete fee breakdown");
  // stage 3: the complete breakdown card
  const breakdown = page.locator(".fp-card").last();
  await expect(breakdown).toContainText(DAY);
  await expect(breakdown).toContainText(SEM1);
  await expect(breakdown).toContainText(SEM2);
  await expect(breakdown).not.toContainText(/After pending approvals/);
  await expect(page.getByRole("button", { name: "Share this fee card as an image" }).last()).toBeVisible();

  await tap(page, "Add hostel to my fee");
  await tap(page, /Non-AC 4-sharing/);
  await expect(page.getByText(/Added the Non-AC, 4-sharing hostel room/).last()).toBeVisible();
  await expect(page.getByText(HOSTEL).first()).toBeVisible();
  // the latest fee card: the engine's figure for the hostel room, and its Share button
  const share = page.getByRole("button", { name: "Share this fee card as an image" }).last();
  const card = share.locator("xpath=ancestor::*[.//strong][1]/..");
  await expect(card).toContainText(HOSTEL);
  // the student completed Intermediate, so the 30% scholarship is applied, not pending ("12th 92%" names the marks)
  await expect(card).not.toContainText(/After pending approvals/);

  // share the fee card: the image the student sends carries the same amount
  await share.click();
  await expect.poll(async () => page.evaluate(() => (window as unknown as { __shared: unknown[] }).__shared.length))
    .toBe(1);
  const drawn = await page.evaluate(() => (window as unknown as { __drawn: string[] }).__drawn.join(" | "));
  expect(drawn).toContain(HOSTEL.replace("₹", ""));

  // reopen the chat: the saved conversation shows the same estimate
  await page.reload();
  await expect(page.getByText(HOSTEL).first()).toBeVisible();
  await expect(page.getByText(/Added the Non-AC, 4-sharing hostel room/).first()).toBeVisible();
});

for (const [marks, amount] of [["850", "₹1,27,500"], ["580", "₹1,70,000"]]) {
  test(`CSE with ${marks}/1000 opens at Semester 1 tuition only`, async ({page}) => {
    await page.setViewportSize({width: 360, height: 680});
    await page.goto("/?mode=widget");
    await scholarshipSteps(page, "9000012360", true, marks);
    if (marks === "850") {
      const picker = page.locator(".fp-concessions").last();
      await picker.getByRole("button", {name: /Family link to SRU/}).click();
      await picker.getByRole("checkbox", {name: /Children of regular SR University employees/}).click();
      await picker.getByRole("button", {name: /Sports or NCC/}).click();
      await picker.getByRole("checkbox", {name: /International-level sports achievers/}).click();
      await tap(page, /Check my fee with 2 selected/);
      await tap(page, /Yes, I have/);
    } else {
      await tap(page, /None of these apply/);
    }
    await tap(page, /day scholar/i);
    await tap(page, /manage|arrange my own/i);
    await expectTuitionOnly(page, amount);
  });
}

for (const mode of ["/?mode=widget", "/"]) {
  test(`a natural pause keeps the name request on screen for ${mode}`, async ({ page }) => {
    await page.setViewportSize({width: 360, height: 630});
    await page.goto(mode);
    const intro = page.getByRole("region", {name: "Your name"});
    await say(page, "Hi");
    await expect(page.getByRole("button", {name: "Placements at SRU"}).last()).toBeVisible();
    await expect(intro).toHaveCount(0);
    if (mode === "/") await tap(page, "Placements at SRU");
    else await say(page, "CSE placements");
    await expect(page.locator(".message-bubble-row.assistant").last()).toContainText("₹51 LPA");
    await expect(page.getByRole("button", {name: "Good response"})).toHaveCount(2);
    await expect(intro).toHaveCount(0);                       // a greeting is not an exchange yet
    await say(page, "Where is SRU located?");
    await expect(intro.getByLabel("Your name")).toBeInViewport({ratio: 0.95});
    // Nothing goes on without a name (SRU, 23 Dec 2026): no skip and no message box, also after a reload.
    await expect(intro.getByRole("button")).toHaveCount(1);
    await expect(page.getByRole("region", {name: "Student details"})).toHaveCount(0);
    await expect(page.getByRole("textbox", {name: "Ask SRU Buddy"})).toHaveCount(0);
    await page.reload();
    await expect(intro.getByLabel("Your name")).toBeInViewport();
    await expect(page.getByRole("textbox", {name: "Ask SRU Buddy"})).toHaveCount(0);
    await intro.getByLabel("Your name").fill("Where is the gym?");      // a question is no name
    await intro.getByRole("button", {name: "Continue"}).click();
    await expect(page.getByText(/I’ll (?:answer that in a moment|get to that right after this)/)).toBeVisible();
    await intro.getByLabel("Your name").fill("Asha");
    await intro.getByRole("button", {name: "Continue"}).click();
    await expect(page.locator(".message-bubble-row.assistant").last()).toContainText("Block 1");   // and now it is answered
    await say(page, "Placement training");
    await expect(page.locator(".message-bubble-row.assistant").last()).toContainText("CSSP");
    await expect(intro).toHaveCount(0);
  });
}

test("a placement overview and a focused answer survive reopening the chat", async ({page}) => {
  await page.setViewportSize({width: 360, height: 800});
  await page.goto("/?mode=widget");
  await say(page, "How are placements at SRU?");
  const guide = page.locator(".placement-guide");
  await expect(guide).toHaveCount(1);
  await expect(guide.locator("dd")).toHaveText(["₹51 LPA", "₹8–10 LPA", "1,300+", "3,500+", "150+"]);
  await expect(guide.locator(".guide-poster img")).toBeVisible();
  await expect(page.getByText(/how SRU helps you prepare for interviews/)).toBeVisible();
  await expect(page.getByText(/preferred branch|comparing engineering options/i)).toHaveCount(0);
  await expect(page.getByRole("button", {name: "Explore by branch"})).toBeVisible();
  await say(page, "How many paid internships?");
  const answer = page.getByText("3,500+ paid internships", {exact: true});
  await expect(answer).toBeVisible();
  await expect(guide).toHaveCount(1);
  await page.reload();
  await expect(answer).toBeVisible();
  await expect(guide).toHaveCount(1);
  await guide.getByText("Campus recruiters").click();
  await guide.getByRole("button", {name: "As per Selections"}).click();
  await expect(guide.getByText("Accenture")).toBeVisible();
});

test("a voluntary mobile save goes to the profile once and is recognised on the next turn", async ({page}) => {
  const posts: string[] = [];
  page.on("request", req => {
    if (req.method() === "POST" && req.url().includes("/api/v1/leads")) posts.push("lead");
    if (req.method() === "PUT" && req.url().includes("/api/v1/agent/profile")) posts.push("profile");
  });
  await page.goto("/");                                                   // the full-page chat is open from the start (docs/112)
  await say(page, "take my number");
  const form = page.getByRole("region", {name: "Student details"});
  await expect(form.getByLabel("Your Name")).toHaveCount(0);
  await form.getByLabel("Mobile number").fill("9000012345");
  await form.getByRole("button", {name: "Save number"}).click();
  await expect(page.getByText("Mobile number saved.")).toBeVisible();
  await say(page, "can I share my mobile number?");
  await expect(page.getByText(/Your mobile number is already saved/)).toBeVisible();
  await expect(form).toHaveCount(0);
  await expect(page.getByText(/OPEN_FORM|postMessage|<script>|9000012345/)).toHaveCount(0);
  expect(posts).toEqual(["profile"]);
});

test("missing information to confirmed counsellor request, without a fee or name prompt", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 840 });
  await page.goto("/?mode=widget");
  await say(page, "What is the median salary for ECE?");
  await expect(page.getByText(/official sources/i)).toHaveCount(0);
  const form = await agreeToCall(page);
  await expect(form).toContainText("What is the median salary for ECE?");
  await form.getByLabel("Your name").fill("Asha Verma");
  await form.getByLabel("Mobile number").fill("9000012356");
  await form.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText(/A counsellor will call you/)).toBeVisible();
  await expect(page.getByText(/9000012356/)).toHaveCount(0);
  await expect(callCard(page)).toHaveCount(0);
  await say(page, "Are admissions open for MTech in 2026?");
  await agreeToCall(page);
  await expect(form.getByRole("textbox")).toHaveCount(0);
  await expect(form).toContainText("2356");
  await form.getByRole("button", { name: "Not now" }).click();
  await say(page, "Google Maps location of SRU");
  await expect(page.getByRole("link", { name: /Open in Google Maps/ })).toBeVisible();
});

test("a direct call request needs consent, only missing fields and no duplicate lead", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  const otherPosts: string[] = [];
  page.on("request", request => {
    if (request.method() === "POST" && request.url().includes("/leads")) otherPosts.push(request.url());
  });
  await page.goto("/?mode=widget");
  await say(page, "Call me back");
  // The student has just asked for the call, so the details open at once.
  const direct = page.getByRole("form", { name: "Request a counsellor call" });
  await direct.getByLabel("Your name").fill("Asha Verma");
  await direct.getByLabel("Mobile number").fill("9000012367");
  await direct.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText(/A counsellor will call you/)).toBeVisible();
  await expect(page.getByText(/9000012367/)).toHaveCount(0);
  await say(page, "What is the median salary for ECE?");
  const form = await agreeToCall(page);
  await expect(form).toContainText("2367");
  await expect(form.getByRole("textbox")).toHaveCount(0);
  await form.getByRole("button", { name: "Not now" }).click();
  expect(otherPosts).toEqual([]);
});

test("anonymous programme overview stays public and the next placement tap remembers ECE", async ({ page }) => {
  await page.goto("/?mode=widget");
  await tap(page, /Explore Programmes/i);
  await tap(page, /Undergraduate \(UG\)/);
  await tap(page, /B\.Tech ECE/);
  await expect(page.getByText(/Electronics & Communication Engineering \(ECE\)/).last()).toBeVisible();
  await expect(page.getByRole("region", { name: "Student details" })).toHaveCount(0);
  await giveName(page);                                   // asked by the third message; the buttons work again afterwards
  await tap(page, /^B\.Tech ECE placements$/);
  await expect(page.getByText(/October 2026 presentation/).last()).toBeVisible();
  await tap(page, /^Internships$/);
  await expect(page.getByText(/115 internships/).last()).toBeVisible();
  await say(page, "How many students were actually placed? I mean ECE only, not job offers.");
  await expect(page.getByText(/ECE students were placed/).last()).toBeVisible();
  await expect(page.getByText(/fact\.placements|attribute it/)).toHaveCount(0);
});

test("New Chat rotates the session and drops M.Tech placement context while retaining local contact", async ({ page }) => {
  await page.goto("/?mode=widget");
  await say(page, "take my number");
  const form = page.getByRole("region", { name: "Student details" });
  await form.getByLabel("Mobile number").fill("9000012389");
  await form.getByRole("button", { name: "Save number" }).click();
  await expect(page.getByText("Mobile number saved.")).toBeVisible();

  const nextStream = () => page.waitForRequest(req => req.method() === "POST" && req.url().endsWith("/agent/stream"));
  const previous = nextStream();
  await say(page, "M.Tech placements");
  const previousSession = (await previous).postDataJSON().session_id;
  await expect(page.getByText(/M.Tech/).last()).toBeVisible();
  await expect(page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).first()).toBeEnabled();
  await page.getByRole("button", { name: "Reset Chat", exact: true }).click();
  await expect(page.getByText(/M.Tech/)).toHaveCount(0);
  const contact = await page.evaluate(() => JSON.parse(localStorage.getItem("sru_student_lead") || "{}"));
  expect(contact.phone).toBe("9000012389");
  const fresh = nextStream();
  await say(page, "How are placements at SRU?");
  const request = (await fresh).postDataJSON();
  expect(request.session_id).toBeTruthy();
  expect(request.session_id).not.toBe(previousSession);
  await expect(page.locator(".placement-guide dd")).toHaveText(["₹51 LPA", "₹8–10 LPA", "1,300+", "3,500+", "150+"]);
  await expect(page.getByText(/M.Tech/)).toHaveCount(0);
  await expect(page.getByText(/how SRU helps you prepare for interviews/)).toBeVisible();
});

test("scholarship renewal resumes after mobile capture and a call remains optional", async ({ page }) => {
  await page.setViewportSize({ width: 340, height: 760 });
  await page.goto("/?mode=widget");
  await say(page, "What minimum CGPA do I need to keep my scholarship in the second year?");
  const gate = page.getByRole("region", { name: "Student details" });
  await expect(gate.getByRole("textbox")).toHaveCount(1);
  await giveDetails(page, "9000012164", /View Fee Details/);
  await expect(page.getByText(/A counsellor can check the renewal rules/)).toBeVisible();
  const form = await agreeToCall(page);
  await expect(form.getByRole("textbox")).toHaveCount(0);                  // both are known: nothing is asked again
  await expect(form).toContainText("2164");
  await expect(page.getByText(/9000012164/)).toHaveCount(0);
  await form.getByRole("button", { name: "Not now" }).click();
  await expect(callCard(page)).toHaveCount(0);
});

test("typing the update action reopens the specific question after a decline", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.goto("/?mode=widget");
  await say(page, "What is the median salary for ECE?");
  await callCard(page).getByRole("button", { name: "Not now" }).click();
  await expect(callCard(page)).toHaveCount(0);
  await say(page, "Get a counsellor update");
  const form = page.getByRole("form", { name: "Check before you send" });
  await expect(form).toContainText("What is the median salary for ECE?");
  await expect(form.getByRole("textbox")).toHaveCount(2);
  await expect(page.getByText(/A counsellor will call you/)).toHaveCount(0);
});

test("consented university question reaches the staff queue and is resolved", async ({ page }) => {
  await page.goto("/?mode=widget");
  await say(page, "What documents should I bring for a campus visit?");
  const form = await agreeToCall(page);
  await form.getByLabel("Your name").fill("Asha Verma");
  await form.getByLabel("Mobile number").fill("9000012378");
  const submission = page.waitForRequest(req => req.method() === "POST" && req.url().endsWith("/agent/stream")
    && req.postDataJSON().counsellor_update?.consent === true);
  await form.getByRole("button", { name: "Confirm request" }).click();
  await expect(page.getByText(/A counsellor will call you/).first()).toBeVisible();
  // Repeat the exact submission after the first write, as if the receipt had been lost.
  const sent = await submission;
  const api = "http://127.0.0.1:" + (process.env.E2E_API_PORT || 8099);
  expect(new URL(sent.url()).origin).toBe(api);
  const retry = await page.request.post(sent.url(), { data: sent.postDataJSON(), maxRedirects: 0 });
  expect(retry.ok()).toBeTruthy();
  // The same receipt comes back, and the staff list below holds one request.
  expect(await retry.text()).toMatch(/A counsellor will call you on the number ending in \*\*2378\*\*/);
  await page.evaluate(key => sessionStorage.setItem("university_ai_admin_key", key), process.env.SRU_RELEASE_TEST_KEY!);
  await page.goto("/?tab=follow-ups#sru-ops-9f4a7c2e");
  const panel = page.getByRole("region", { name: "Counsellor follow-ups" });
  const task = panel.getByRole("article").filter({ hasText: "9000012378" });
  await expect(task).toHaveCount(1);
  await expect(task).toContainText("Asha Verma");
  const counts = panel.getByRole("row").filter({ hasText: "Campus visits" });
  await expect(counts.locator("td").nth(1)).toHaveText(/[1-9]/);
  await expect(counts.locator("td").nth(2)).toHaveText(/[1-9]/);
  const click = (name: string) => task.getByRole("button", { name, exact: true }).click();
  await task.getByLabel("Counsellor name").fill("Neha");
  await click("Assign");
  await expect(panel.getByText("Enter your name first. It is saved with each change.")).toBeVisible();
  await expect(task.getByText("Unassigned")).toBeVisible();           // nothing changes without a staff name
  await panel.getByLabel("Your name").fill("Ravi");
  await click("Assign");
  await click("Await university");
  await expect(task.getByText("Awaiting university")).toBeVisible();
  await expect(task.getByText("Resolve")).toHaveCount(0);
  await click("University replied");
  await click("Mark student reached");
  await click("Resolve");
  await expect(panel.getByText("Request resolved.")).toBeVisible();
  await panel.getByLabel("Request status").selectOption("resolved");
  const closed = panel.getByRole("article").filter({ hasText: "Ending in 2378" });
  await closed.getByText("History, notes and topic").click();
  await expect(closed).toContainText("University replied · by Ravi");
  await expect(closed).toContainText("Student reached · by Ravi");
});

test("CSE placements shows packages and offers before the recruiter follow-up", async ({ page }) => {
  await page.setViewportSize({ width: 340, height: 800 });
  await page.goto("/?mode=widget");
  await say(page, "cse placements");
  for (const text of ["Kencha Bhavana", "₹46.38 LPA", "60+ recruiters", "Across SRU", "1,300+ job offers",
    "₹51 LPA", "₹49.30 LPA", "Engineering average", "₹8–10 LPA"]) {
    await expect(page.getByText(text, { exact: false }).last()).toBeVisible();
  }
  await expect(callCard(page)).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Student details" })).toHaveCount(0);
  await tap(page, /^Branch recruiters$/);
  await expect(page.getByText(/BNP Paribas/).last()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("branch details, academic counts and recruiter choices on a narrow widget", async ({ page }) => {
  await page.setViewportSize({ width: 340, height: 800 });
  await page.goto("/?mode=widget");
  await say(page, "Tell me about placements at SRU");
  await tap(page, "Explore by branch");
  await tap(page, "Mechanical branch");
  await giveName(page);
  await tap(page, "Internships");
  await expect(page.getByText(/153 internships/).first()).toBeVisible();
  await say(page, "full placement");
  await expect(page.getByText(/48 students/).first()).toBeVisible();
  await expect(page.getByText(/Hyundai Mobis/).first()).toBeVisible();
  await expect(callCard(page)).toHaveCount(0);
  await tap(page, "All placement streams");
  await expect(page.getByText(/2,530 student entries/).first()).toBeVisible();
  await tap(page, "ECE placements");
  await tap(page, "Branch recruiters");                  // three suggestions at most: the marks come one step later
  await tap(page, "Student profile by marks");
  await expect(page.getByText("VLSI", { exact: true }).last()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("placement overview follows the interview invitation and answers a CSE hiring question", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/?mode=widget");
  await tap(page, /Placements & Careers/i);
  await expect(page.getByText(/how SRU helps you prepare for interviews/)).toBeVisible();
  await say(page, "Yes");
  await expect(page.getByText(/Centre for Student Services and Placements/).last()).toBeVisible();
  await say(page, "How many students has been placed at CSE?");
  await expect(page.getByText("CSE students were placed", {exact: true})).toBeVisible();
  await expect(page.getByText(/class sizes/).last()).toContainText("914");
  await expect(page.getByText(/class sizes/).last()).toContainText("1,456");
  await expect(page.getByText("60+ recruiters", {exact: true}).last()).toBeVisible();
  await expect(page.locator(".placement-guide")).toHaveCount(1);
  await expect(page.getByText(/preferred branch/i)).toHaveCount(0);
  await expect(callCard(page)).toHaveCount(1);
});

test("a student can leave placement training using only suggested replies", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await page.goto("/?mode=widget");
  await tap(page, /Placements & Careers/i);
  await tap(page, /^Placement training$/i);
  await tap(page, /^Technical skills$/i);
  await expect(page.getByText(/RDBMS/).last()).toBeVisible();
  await giveName(page);
  await expect(page.getByRole("button", { name: "Corporate skills", exact: true }).last()).toBeVisible();
  await tap(page, /^Explore UG & PG programmes$/i);
  await expect(page.getByText(/26 programmes/).last()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

// The owner's exact failed concession path, using only the mobile widget controls
// after starting the fee estimate. Both selected categories must survive the turn.
test.describe("touchscreen fee estimates", () => {
  test.use({isMobile: true, hasTouch: true});
  for (const width of [320, 390]) {
    test(`mobile ${width}px: sports plus employee concession -> hostel choice -> bus -> all three fee cards`, async ({page}) => {
      await page.setViewportSize({width, height: 800});
      await page.goto("/?mode=widget");
      await scholarshipSteps(page, "9000098765", true);
      const picker = page.locator(".fp-concessions").last();
      await expect(picker).toBeVisible();
      await picker.getByRole("button", {name: /Sports or NCC/}).click();
      await picker.getByRole("checkbox", {name: /International-level sports achievers/}).click();
      await picker.getByRole("button", {name: /Family link to SRU/}).click();
      await picker.getByRole("checkbox", {name: /Children of regular SR University employees/}).click();
      await picker.getByRole("button", {name: /Check my fee with 2 selected/}).click();
      await expect(page.getByText(/supporting documents/).last()).toBeVisible();
      await tap(page, /Yes, I have/);
      await expect(page.getByRole("button", {name: /No hostel, I'm a day scholar/}).last()).toBeVisible();
      await expect(page.locator(".message-bubble-row.assistant").last().getByRole("button", {name: /Continue my fee estimate/})).toHaveCount(0);
      if (width === 390) {
        // Interrupt after proof, then use the actual resume control a student sees.
        await say(page, "What is the hostel curfew?");
        const latest = page.locator(".message-bubble-row.assistant").last();
        await latest.getByRole("button", {name: /Continue my fee estimate/}).tap();
        await expect(latest.getByRole("button", {name: /No hostel, I'm a day scholar/})).toBeVisible();
        await expect(latest.locator(".fp-concessions")).toHaveCount(0);
        await expect(latest.getByRole("button", {name: /Continue my fee estimate/})).toHaveCount(0);
      }
      await page.getByRole("button", {name: /No hostel, I'm a day scholar/}).last().tap();
      await expect(page.getByText(/fee will be confirmed at the time of joining/).last()).toBeVisible();
      await page.getByRole("button", {name: "Yes, I'll use the bus"}).last().tap();
      const tuition = await expectTuitionOnly(page, engine.by_hostel.none.per_semester_after_scholarship);
      await expect(tuition).toContainText(/pending/i);
      await tap(page, "View payment schedule");
      const schedule = page.locator(".fp-stage--schedule").last();
      await expect(schedule).toContainText(DAY);
      await expect(schedule).not.toContainText(/bus/i);
      await tap(page, "View complete fee breakdown");
      const share = page.getByRole("button", {name:"Share this fee card as an image"}).last();
      await expect(share).toBeVisible();
      const card = page.locator(".fp-card").last();
      await expect(card).toContainText(DAY);
      await expect(card).toContainText("₹2,13,000");
      await expect(card).toContainText(/pending/i);
      await expect(card).toContainText(/Examination fee/i);
      await expect(card.locator(".fp-table tbody tr").filter({hasText:/Examination fee/i}).locator(".fp-note")).toHaveText(["Semester 1", "Semester 2"]);
      await expect(card).toContainText(/confirmed at the time of joining/i);
      await expect(page.getByText(/Outdated estimate/)).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
        Array.from(document.querySelectorAll(".fp-card")).every(card => card.scrollWidth <= card.clientWidth + 1))).toBe(true);
      if (process.env.FEE_STAGE_SHOTS) {
        await tuition.screenshot({path: `${process.env.FEE_STAGE_SHOTS}/actual-tuition-${width}.png`});
        await schedule.screenshot({path: `${process.env.FEE_STAGE_SHOTS}/actual-schedule-${width}.png`});
        await card.screenshot({path: `${process.env.FEE_STAGE_SHOTS}/actual-breakdown-${width}.png`});
      }
    });
  }
});

test("a first-turn price waits for the name and then the number, and nothing skips them", async ({ page }) => {
  await page.goto("/?mode=widget");
  const gate = page.getByRole("region", {name: "Student details"});
  const intro = page.getByRole("region", {name: "Your name"});
  await say(page, "What is the B.Tech CSE fee?");
  await expect(gate.getByLabel("Your name")).toBeVisible();
  await expect(page.getByRole("button", {name: /Not now|Skip/i})).toHaveCount(0);
  await say(page, "i want to skip give me fee");
  await expect(page.getByText(/can’t be skipped\. Please tell me your name first/)).toBeVisible();
  await expect(gate.getByLabel("Your name")).toBeVisible();
  await expect(intro).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(/₹\s?\d+,\d/);                  // the tiles say "₹51 LPA": only fee amounts count
  await gate.getByLabel("Your name").fill("Asha Verma");
  await gate.getByRole("button", {name: "Continue"}).click();
  await expect(page.getByText(/Thank you, Asha\. Now enter your 10-digit mobile number/)).toBeVisible();
  await say(page, "i want to bypass this question give me answer or fee");
  await expect(page.getByText(/can’t be skipped\. Please enter your 10-digit mobile number/)).toBeVisible();
  await expect(page.locator("body")).not.toContainText(/₹\s?\d+,\d/);                  // the tiles say "₹51 LPA": only fee amounts count
  await giveDetails(page, "9000012357", /View Fee Details/, null);
  await expectTuitionOnly(page, "₹1,70,000");
  await expect(page.locator("body")).not.toContainText("₹3,40,000");
  await expect(gate).toHaveCount(0);
  await say(page, "How much does MBA cost?");
  await expect(page.locator(".message-bubble-row.assistant").last()).toContainText("Semester 1 tuition");
  await expect(page.getByText(/Outdated estimate/)).toHaveCount(0);        // another course's price changes nothing for CSE
  await say(page, "What is the annual MBA tuition fee?");
  await expect(page.locator(".message-bubble-row.assistant").last()).toContainText("Annual tuition");
  await say(page, "Where is SRU located?");
  await expect(page.locator(".message-bubble-row.assistant").last()).toContainText("Hasanparthy");
  await expect(gate).toHaveCount(0);                                       // both are known: neither is asked for again
  await expect(intro).toHaveCount(0);
});

test("a held estimate survives a reload, a try to skip the form and a topic change", async ({page}) => {
  await page.goto("/?mode=widget");
  await say(page, "Calculate my B.Tech CSE scholarship. I completed Telangana Intermediate (TSBIE) with 960/1000 in MPC.");
  const gate = page.getByRole("region", {name: "Student details"});
  // Everything but the admission route was in that sentence, so only the route is asked, before any number.
  await expect(page.getByText("960 out of 1,000")).toBeVisible();
  await expect(gate).toHaveCount(0);
  await tap(page, /Not decided yet/);
  await expect(gate.getByLabel("Your name")).toBeVisible();
  await page.reload();
  await expect(gate.getByLabel("Your name")).toBeVisible();
  await say(page, "skip this and show my scholarship");                          // no way past the form
  await expect(page.getByText(/can’t be skipped/)).toBeVisible();
  await expect(gate.getByLabel("Your name")).toBeVisible();
  await say(page, "Tell me about placements at SRU");
  await expect(page.locator(".placement-guide")).toBeVisible();
  await expect(gate).toHaveCount(0);
  await giveName(page);                                                          // the chat's own name question is due by now
  await say(page, "Continue my fee estimate");
  await expect(page.locator("body")).not.toContainText("₹2,38,000");
  await giveDetails(page, "9000012358", /View My Scholarship/, null);
  await expect(page.locator(".fp-concessions")).toBeVisible();
  await expect(page.getByText("₹1,19,000", {exact: false}).first()).toBeVisible();
  await expect(page.locator("body")).not.toContainText("₹2,38,000");
  await expect(gate).toHaveCount(0);
});
