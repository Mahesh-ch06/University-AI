/*
 * Admin > Leads (docs/114, Dec 2026): Source shows what the student asked for, Captured shows the page the lead came
 * from as a link (http/https only) and what sent the student. With LEAD_SHOTS=<dir> it saves screenshots.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi } from "./mockApi";

const SHOTS = process.env.LEAD_SHOTS || "";

const BASE = {
  email: null, score: null, exam_type: null, conversation_id: null, status: "new", home_state: null,
  hostel_interested: false, hostel_interest_at: null, state_captured_at: null,
};
const LEADS = [
  { ...BASE, id: "11111111-1111-4111-8111-111111111111", name: "Asha Verma", phone: "9000000001",
    program_interest: "B.Tech CSE", source: "chat_inquiry", created_at: "2026-12-21T10:00:00Z",
    metadata: { request_type: "callback", request_types: ["fee_enquiry", "callback"], attribution: {
      page_url: "https://www.sru.edu.in/admissions/btech/?utm_source=google&utm_campaign=ug2027",
      landing_url: "https://www.sru.edu.in/", utm_source: "google", utm_campaign: "ug2027", channel: "widget" } } },
  { ...BASE, id: "22222222-2222-4222-8222-222222222222", name: "", phone: "9000000002",
    program_interest: null, source: "chat_inquiry", created_at: "2026-12-21T09:00:00Z",
    metadata: { request_type: "fee_enquiry", contact_form: "fee", attribution: {
      page_url: "https://srubuddy.in/", referrer: "https://www.instagram.com/", channel: "page" } } },
  { ...BASE, id: "33333333-3333-4333-8333-333333333333", name: "Ravi Teja", phone: "9000000003",
    program_interest: "MBA", source: "scholarship_calculator", created_at: "2026-12-10T09:00:00Z", metadata: {} },
  { ...BASE, id: "44444444-4444-4444-8444-444444444444", name: "Kiran Rao", phone: "9000000004",
    program_interest: null, source: "chat_inquiry", created_at: "2026-12-21T08:00:00Z",
    metadata: { request_type: "mobile_shared", attribution: { page_url: "javascript:alert(1)", channel: "widget" } } },
];

async function openLeads(page: Page, width: number) {
  await mockApi(page, {
    "/api/v1/admin/stats": (route) => route.fulfill({ json: { total_documents: 0, active_documents: 0,
      total_conversations: 0, total_messages: 0, positive_feedback: 0, negative_feedback: 0 } }),
    "/api/v1/admin/documents": (route) => route.fulfill({ json: { documents: [] } }),
    "/api/v1/admin/feedback": (route) => route.fulfill({ json: { items: [] } }),
    "/api/v1/admin/conversations": (route) => route.fulfill({ json: { conversations: [], total: 0 } }),
    "/api/v1/admin/leads/stats": (route) => route.fulfill({ json: { total_leads: 4, chat_leads: 3,
      calculator_leads: 1, today_leads: 3, enrolled_leads: 0 } }),
    "/api/v1/admin/leads": (route) => route.fulfill({ json: { total: LEADS.length, items: LEADS } }),
  });
  await page.setViewportSize({ width, height: 1000 });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/?tab=leads#sru-ops-9f4a7c2e");
  await expect(page.locator("tr.lead-row")).toHaveCount(LEADS.length);
  return page.locator("tr.lead-row");
}

test("Source and Captured show what the student asked for and where they came from", async ({ page }) => {
  const rows = await openLeads(page, 1360);

  const callback = rows.nth(0);
  await expect(callback.locator(".source-pill")).toHaveText("Callback request");
  const link = callback.getByRole("link", { name: "sru.edu.in/admissions/btech" });
  await expect(link).toHaveAttribute("href", LEADS[0].metadata.attribution!.page_url as string);
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");
  await expect(callback).toContainText("Landed on sru.edu.in");
  await expect(callback).toContainText("google / ug2027");

  const fee = rows.nth(1);
  await expect(fee.locator(".source-pill")).toHaveText("Fee details");
  await expect(fee).toContainText("Name not given");
  await expect(fee.getByRole("link", { name: "srubuddy.in" })).toHaveAttribute("href", "https://srubuddy.in/");
  await expect(fee).toContainText("Referred by instagram.com");

  const older = rows.nth(2);
  await expect(older.locator(".source-pill")).toHaveText("Fee calculator");
  await expect(older).toContainText("Source page not recorded");

  const odd = rows.nth(3);
  await expect(odd.locator(".source-pill")).toHaveText("Number saved");
  await expect(odd.locator(".lead-origin a")).toHaveCount(0);          // a javascript: page is never a link
  await expect(odd).toContainText("Website chat button");
  if (SHOTS) await page.locator(".admin-table-card").screenshot({ path: `${SHOTS}/admin-leads-source-laptop.png` });
});

test("on a phone each lead card shows its source link", async ({ page }) => {
  const rows = await openLeads(page, 390);
  await expect(rows.nth(0).getByRole("link", { name: "sru.edu.in/admissions/btech" })).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);                             // no sideways scrolling
  if (SHOTS) await rows.nth(0).screenshot({ path: `${SHOTS}/admin-leads-source-phone.png` });
});
