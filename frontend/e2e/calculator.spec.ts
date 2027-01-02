/*
 * Findings 3 and 4 (Dec 2026 audit): the Fee & Scholarship Calculator as a student uses it.
 *  - every way of typing 92% gives the same 30% scholarship and the engine's ₹2,63,000 first-year total;
 *    a negative score is refused; two different scores make it ask which one to use;
 *  - with a hostel room, the table, the total and the WhatsApp message come from ONE engine answer for that room,
 *    through a slow answer, a failed answer and Retry, and a room switch made before the earlier answer arrives.
 */
import { expect, test, type Page } from "@playwright/test";
import { ENGINE, engineAnswer, mockApi, settle } from "./mockApi";

const DAY = ENGINE.by_hostel.none.first_year_total_payable; // ₹2,63,000
const NON_AC_4 = ENGINE.by_hostel.non_ac_4.first_year_total_payable; // ₹3,98,000 (fee card 12 Dec 2026)
const NON_AC_3 = ENGINE.by_hostel.non_ac_3.first_year_total_payable; // ₹4,08,000

test.beforeAll(() => {
  // the audited regression figures, read from the engine's own answers
  expect(DAY).toBe("₹2,63,000");
  expect(NON_AC_4).toBe("₹3,98,000");   // + ₹1,20,000 room, ₹5,000 registration, ₹5,000 electricity, ₹5,000 caution
});

async function openCalculator(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Fee & scholarship calculator" }).click();
  await expect(page.getByRole("heading", { name: "Fee & Scholarship Calculator" })).toBeVisible();
}

const scoreInput = (page: Page) => page.getByLabel(/Enter Your Score/);
const total = (page: Page) => page.locator(".breakdown-total-row .total-val");
const whatsApp = (page: Page) => page.getByRole("button", { name: /Send Estimate to WhatsApp/ });

/** Click "Send Estimate to WhatsApp" and return the message text, without anything leaving the machine. */
async function shareText(page: Page): Promise<string> {
  const sent: string[] = [];
  await page.context().route("https://wa.me/**", (route) => {
    sent.push(route.request().url());
    return route.fulfill({ status: 200, contentType: "text/plain", body: "intercepted" });
  });
  const popup = page.waitForEvent("popup");
  await whatsApp(page).click();
  const p = await popup;
  await p.waitForLoadState().catch(() => undefined);
  await p.close();
  expect(sent).toHaveLength(1);
  const url = new URL(sent[0]);
  expect(url.hostname).toBe("wa.me");
  return url.searchParams.get("text") || "";
}

test("every way of typing 92% gives the same 30% scholarship and total", async ({ page }) => {
  const asked: any[] = [];
  await mockApi(page, {
    "/api/v1/agent/calculate": (route, body) => {
      asked.push(body);
      return route.fulfill({ json: engineAnswer(body) });
    },
  });
  await openCalculator(page);
  for (const typed of ["92%", "12th 92%", "10+2: 92%", "920/1000"]) {
    await scoreInput(page).fill(typed);
    await expect(page.locator(".calc-matched-badge")).toContainText("30% Scholarship Matched");
    await expect(page.locator(".calc-matched-badge")).toContainText("92");
    await expect(total(page)).toHaveText(DAY);
    await expect(page.getByText("Checked against the official fee table.")).toBeVisible();
  }
  expect(asked.every((b) => Number(b.percent) === 92 && b.hostel === "none")).toBe(true);
});

test("a negative score is refused", async ({ page }) => {
  await mockApi(page, { "/api/v1/agent/calculate": (route, body) => route.fulfill({ json: engineAnswer(body) }) });
  await openCalculator(page);
  await scoreInput(page).fill("-95%");
  await expect(page.locator(".calc-error-banner")).toContainText("cannot be negative");
  await expect(page.locator(".calc-matched-badge")).toHaveCount(0);
  await expect(total(page)).toHaveCount(0);
});

test("two different scores: it asks which one to use", async ({ page }) => {
  await mockApi(page, { "/api/v1/agent/calculate": (route, body) => route.fulfill({ json: engineAnswer(body) }) });
  await openCalculator(page);
  await scoreInput(page).fill("92% and 850/1000");
  const question = page.getByRole("group", { name: "Which score should I use?" });
  await expect(question).toContainText("Which one should I use?");
  await expect(total(page)).toHaveCount(0);
  await question.getByRole("button", { name: "Use 92%" }).click();
  await expect(scoreInput(page)).toHaveValue("92%");
  await expect(page.locator(".calc-matched-badge")).toContainText("30% Scholarship Matched");
  await expect(total(page)).toHaveText(DAY);
});

test("hostel: the total and the WhatsApp message are the engine's answer for that room", async ({ page }) => {
  await mockApi(page, { "/api/v1/agent/calculate": (route, body) => route.fulfill({ json: engineAnswer(body) }) });
  await openCalculator(page);
  await scoreInput(page).fill("12th 92%");
  await expect(total(page)).toHaveText(DAY);
  await expect(page.locator(".calc-breakdown-card")).not.toContainText(/\bbus\b|transportation/i);
  let text = await shareText(page);
  expect(text).not.toMatch(/\bbus\b|transportation/i);
  expect(text).toContain("Merit scholarship: 30%");
  expect(text).toContain("Hostel: none (day scholar)");
  expect(text).toContain(`Total 1st year: ${DAY}`);

  await page.getByLabel("Add hostel").check();
  await expect(page.getByRole("radio", { name: /Non-AC, 4-sharing/ })).toBeChecked();
  await expect(total(page)).toHaveText(NON_AC_4);
  text = await shareText(page);
  expect(text).toContain("Hostel: Non-AC, 4-sharing");
  expect(text).not.toMatch(/\bbus\b|transportation/i);
  expect(text).toContain(`Total 1st year: ${NON_AC_4}`);
  expect(text).not.toContain(DAY);
});

test("slow answer: nothing stale is shown or shared while the room's fee is worked out", async ({ page }) => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  await mockApi(page, {
    "/api/v1/agent/calculate": async (route, body) => {
      if (body.hostel !== "none") await gate;
      await settle(route, { json: engineAnswer(body) });
    },
  });
  await openCalculator(page);
  await scoreInput(page).fill("92%");
  await expect(total(page)).toHaveText(DAY);
  await page.getByLabel("Add hostel").check();
  await expect(page.getByRole("status").filter({ hasText: "Working out your semester fees" })).toBeVisible();
  await expect(total(page)).toHaveCount(0); // the day-scholar total is not shown next to a hostel choice
  await expect(whatsApp(page)).toBeDisabled();
  release();
  await expect(total(page)).toHaveText(NON_AC_4);
  await expect(whatsApp(page)).toBeEnabled();
  expect(await shareText(page)).toContain(`Total 1st year: ${NON_AC_4}`);
});

test("failed answer: says so, nothing is shared, Retry gets the engine's total", async ({ page }) => {
  let failNext = true;
  const calls: string[] = [];
  await mockApi(page, {
    "/api/v1/agent/calculate": (route, body) => {
      calls.push(body.hostel);
      if (body.hostel !== "none" && failNext) {
        failNext = false;
        return route.fulfill({ status: 503, json: { detail: "busy" } });
      }
      return route.fulfill({ json: engineAnswer(body) });
    },
  });
  await openCalculator(page);
  await scoreInput(page).fill("92%");
  await expect(total(page)).toHaveText(DAY);
  await page.getByLabel("Add hostel").check();
  const alert = page.getByRole("alert").filter({ hasText: "could not work out the fee" });
  await expect(alert).toBeVisible();
  await expect(total(page)).toHaveCount(0);
  await expect(whatsApp(page)).toBeDisabled();
  await alert.getByRole("button", { name: "Retry" }).click();
  await expect(total(page)).toHaveText(NON_AC_4);
  expect(calls.filter((h) => h === "non_ac_4")).toHaveLength(2);
  const text = await shareText(page);
  expect(text).toContain("Hostel: Non-AC, 4-sharing");
  expect(text).not.toMatch(/\bbus\b|transportation/i);
  expect(text).toContain(`Total 1st year: ${NON_AC_4}`);
});

test("room switched before the earlier answer arrives: the later room wins everywhere", async ({ page }) => {
  let firstArrived!: () => void;
  const firstAsked = new Promise<void>((r) => (firstArrived = r));
  let releaseFirst!: () => void;
  const firstGate = new Promise<void>((r) => (releaseFirst = r));
  await mockApi(page, {
    "/api/v1/agent/calculate": async (route, body) => {
      if (body.hostel === "non_ac_4") {
        firstArrived();
        await firstGate; // the 4-sharing answer is late
      }
      await settle(route, { json: engineAnswer(body) });
    },
  });
  await openCalculator(page);
  await scoreInput(page).fill("92%");
  await expect(total(page)).toHaveText(DAY);
  await page.getByLabel("Add hostel").check();
  await firstAsked; // the 4-sharing request is on its way
  await page.getByRole("radio", { name: /Non-AC, 3-sharing/ }).check();
  await expect(total(page)).toHaveText(NON_AC_3);
  releaseFirst(); // now the old 4-sharing answer arrives
  await page.waitForTimeout(600);
  await expect(total(page)).toHaveText(NON_AC_3);
  await expect(page.getByRole("radio", { name: /Non-AC, 3-sharing/ })).toBeChecked();
  const text = await shareText(page);
  expect(text).toContain("Hostel: Non-AC, 3-sharing");
  expect(text).toContain(`Total 1st year: ${NON_AC_3}`);
  expect(text).not.toContain(NON_AC_4);
});

for (const publicPrice of [false, true]) {
  test(`calculator respects the server contact rule (public tuition ${publicPrice})`, async ({ page }) => {
    let unlocked = false;
    let leads = 0;
    await mockApi(page, {
      "/api/v1/agent/fee-config": async (route) => {
        expect(route.request().headers()["x-session-id"]).toBeTruthy();
        if (unlocked) {
          const { default: config } = await import("../src/data/feeConfig.json", { with: { type: "json" } });
          return route.fulfill({ json: config });
        }
        return route.fulfill({ json: { status: "needs_mobile_number", programs: [
          { key: "btech_cse", name: "B.Tech CSE", tuition_per_year: publicPrice ? "₹3,40,000" : undefined },
        ] } });
      },
      "/api/v1/agent/profile": (route, body) => {
        if (route.request().method() === "PUT") {
          unlocked = body.phone === "9876543210";
          if (publicPrice) expect(body.lead).toMatchObject({ reason: "fee_calculator", consent: true });
          else expect(body.lead).toBeUndefined();
        }
        return route.fulfill({ json: { profile: {} } });
      },
      "/api/v1/leads": (route) => { leads++; return route.fulfill({ json: {} }); },
    });
    await openCalculator(page);
    const phone = page.locator("#fee-phone");
    await expect(phone).toBeVisible();
    await expect(scoreInput(page)).toHaveCount(0);
    await expect(page.getByText("₹3,40,000")).toHaveCount(0);
    await phone.fill("123");
    await page.getByRole("button", { name: "View calculator" }).click();
    await expect(page.getByRole("alert")).toContainText("10-digit");
    await phone.fill("9876543210");
    const optIn = page.getByRole("checkbox", { name: /admissions team may contact/ });
    await expect(optIn).not.toBeChecked();
    if (publicPrice) await optIn.check();
    await page.getByRole("button", { name: "View calculator" }).click();
    await expect(scoreInput(page)).toBeVisible();
    expect(leads).toBe(0);
  });
}

for (const first of [["name", "phone"], ["name"]]) {
  test(`the calculator asks for what is still missing (${first.join(", then ")}) before any fee`, async ({ page }) => {
    const puts: any[] = [];
    await mockApi(page, {
      "/api/v1/agent/fee-config": async (route) => {
        const missing = first.filter(k => !puts.some(p => p[k]));
        if (missing.length) return route.fulfill({ json: { status: "needs_mobile_number", missing,
          programs: [{ key: "btech_cse", name: "B.Tech CSE" }] } });
        const { default: config } = await import("../src/data/feeConfig.json", { with: { type: "json" } });
        return route.fulfill({ json: config });
      },
      "/api/v1/agent/profile": (route, body) => {
        if (route.request().method() === "PUT") puts.push(body);
        return route.fulfill({ json: { profile: {} } });
      },
    });
    await openCalculator(page);
    const more = first.includes("phone"), number = page.locator("#fee-phone");
    const go = (label: string) => page.getByRole("button", { name: label });
    await expect(number).toHaveCount(0);                                   // the name on its own first
    await expect(page.getByRole("button", { name: /Not now|Skip/i })).toHaveCount(0);
    await go(more ? "Continue" : "View calculator").click();
    await expect(page.getByRole("alert")).toHaveText("Please enter your name.");
    await page.getByLabel("Your name").fill("Asha Verma");
    expect(puts).toHaveLength(0);
    await go(more ? "Continue" : "View calculator").click();
    if (more) {
      await expect(number).toBeVisible();
      await expect(page.getByLabel("Your name")).toHaveCount(0);
      await expect(page.getByRole("button", { name: /Not now|Skip/i })).toHaveCount(0);
      await expect(scoreInput(page)).toHaveCount(0);
      for (const wrong of ["", "9999999999"]) {
        await number.fill(wrong);
        await go("View calculator").click();
        await expect(page.getByRole("alert")).toContainText("10-digit");
      }
      await number.fill("9876543210");
      await go("View calculator").click();
    }
    await expect(scoreInput(page)).toBeVisible();
    expect(puts.map(p => [p.name, p.phone])).toEqual([["Asha Verma", null], ...(more ? [[null, "9876543210"]] : [])]);
  });
}

test("calculating with saved details is private and only a confirmed callback posts once", async ({ page }) => {
  const posts: any[] = [];
  await page.addInitScript(() => localStorage.setItem("sru_student_lead", JSON.stringify({
    name: "Asha Verma", phone: "9876543210",
  })));
  await mockApi(page, {
    "/api/v1/agent/calculate": (route, body) => settle(route, { json: engineAnswer(body) }),
    "/api/v1/agent/profile": (route) => settle(route, { json: { status: "ok", profile: {} } }),
    "/api/v1/leads": async (route, body) => {
      posts.push(body);
      await new Promise(resolve => setTimeout(resolve, 150));
      return settle(route, { status: 201, json: { id: "synthetic", received: true } });
    },
  });
  await openCalculator(page);
  await scoreInput(page).fill("92%");
  await expect(total(page)).toHaveText(DAY);
  await page.getByRole("button", { name: "Calculate", exact: true }).click();
  const button = page.getByRole("button", { name: "Request Admissions Callback" });
  await button.click();
  await expect(page.getByText(/Please agree that SR University/)).toBeVisible();
  expect(posts).toHaveLength(0);
  await page.getByRole("checkbox", { name: /I agree that SR University/ }).check();
  await button.evaluate((el: HTMLButtonElement) => { el.click(); el.click(); });
  await expect(page.getByText(/Callback requested\./)).toBeVisible();
  expect(posts).toHaveLength(1);
  expect(posts[0].metadata.consent_given).toBe(true);
});
