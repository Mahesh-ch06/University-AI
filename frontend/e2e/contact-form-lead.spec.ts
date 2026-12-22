/*
 * docs/114 (Dec 2026): a number becomes an admissions lead only on opt-in. The form shows the consent line, the
 * number goes to the server in ONE request with the lead and the page the student is on (in the widget: the website
 * page around it, without personal query values), and the form waits for the server to confirm it.
 */
import { expect, test, type Route } from "@playwright/test";
import { mockApi, settle, sseAnswer } from "./mockApi";

const QUESTION = "What is the B.Tech CSE tuition fee?";
const GATE = "Happy to help with the fees! Please add your 10-digit mobile number in the form below.";
const ANSWER = "B.Tech CSE tuition for 2027-28 is ₹3,40,000 a year, before any scholarship.";
const CARD = { type: "contact_details_form", missing: ["phone"], reason: "fee" };
const CONSENT = "SR University’s admissions team may contact you on this number about admissions.";
// the website page that embeds the widget, with a campaign tag and a personal value that must not be sent
const HOST_PAGE = "https://sru.edu.in/admissions/btech?utm_source=google&utm_campaign=ug2027&phone=9123456789";

async function setUp(page: import("@playwright/test").Page, profileStatus = 200) {
  const puts: any[] = [];
  const streams: any[] = [];
  let publicLeads = 0;
  await mockApi(page, {
    "/api/v1/agent/profile": async (route: Route, body: any) => {
      if (route.request().method() !== "PUT") return settle(route, { json: { profile: {} } });
      puts.push(body);
      if (profileStatus !== 200) return settle(route, { status: profileStatus, json: { detail: "busy" } });
      return settle(route, { json: { status: "ok", lead_saved: true, profile: { phone: "******3210" } } });
    },
    "/api/v1/leads": async (route: Route) => {
      publicLeads += 1;
      return settle(route, { status: 201, json: { id: "x", received: true } });
    },
    "/api/v1/agent/stream": async (route: Route, body: any) => {
      streams.push(body);
      return settle(route, {
        headers: { "Content-Type": "text/event-stream" },
        body: streams.length === 1 ? sseAnswer(GATE, { cards: [CARD] }) : sseAnswer(ANSWER),
      });
    },
  });
  await page.goto(`/?mode=widget&host_page=${encodeURIComponent(HOST_PAGE)}`);
  const box = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).filter({ visible: true }).first();
  await box.fill(QUESTION);
  await box.press("Enter");
  const form = page.getByRole("region", { name: "Student details" });
  await expect(form).toBeVisible();
  return { puts, streams, form, publicLeads: () => publicLeads };
}

test("the number is saved as a lead with the consent line and the website page", async ({ page }) => {
  const run = await setUp(page);
  await expect(run.form.getByText(CONSENT)).toBeVisible();
  await run.form.getByLabel("Mobile Number").fill("9876543210");
  const optIn = run.form.getByRole("checkbox", { name: /admissions team may contact/ });
  await expect(optIn).not.toBeChecked();
  await optIn.check();
  await run.form.getByRole("button", { name: "View Fee Details" }).click();
  await expect(page.getByText(ANSWER).first()).toBeVisible();

  const withLead = run.puts.filter((b) => b?.lead);
  expect(withLead).toHaveLength(1);                                   // one request carries the lead
  const lead = withLead[0].lead;
  expect(withLead[0].phone).toBe("9876543210");
  expect(lead.reason).toBe("fee");
  expect(lead.consent).toBe(true);
  expect(lead.attribution.channel).toBe("widget");
  expect(lead.attribution.page_url).toBe("https://sru.edu.in/admissions/btech?utm_source=google&utm_campaign=ug2027");
  expect(lead.attribution.utm_campaign).toBe("ug2027");
  expect(JSON.stringify(withLead[0])).not.toContain("9123456789"); // the page's personal value is never sent
  expect(run.publicLeads()).toBe(0);                                  // no second, fire-and-forget request
  // every chat message carries where the student is, so a callback saved later keeps the page too
  expect(run.streams[0].attribution.page_url).toBe(lead.attribution.page_url);
});

test("a number the server did not confirm is not reported as saved", async ({ page }) => {
  const run = await setUp(page, 503);
  await run.form.getByLabel("Mobile Number").fill("9876543210");
  await run.form.getByRole("button", { name: "View Fee Details" }).click();
  await expect(run.form.getByRole("alert")).toHaveText("Couldn’t save your number. Please try again.");
  await expect(run.form).toBeVisible();                               // the student can try again
  await expect(page.getByText(ANSWER)).toHaveCount(0);
});

test("fee access without opting into admissions contact saves only the profile", async ({ page }) => {
  const run = await setUp(page);
  await run.form.getByLabel("Mobile Number").fill("9876543210");
  await run.form.getByRole("button", { name: "View Fee Details" }).click();
  await expect(page.getByText(ANSWER).first()).toBeVisible();
  expect(run.puts.filter((p) => p.phone)).toHaveLength(1);
  expect(run.puts.some((p) => p.lead)).toBe(false);
  expect(run.publicLeads()).toBe(0);
});
