/*
 * Admin: Hostel Interest & Regional Insights (docs/74). The section shows what the API returns (no numbers made up
 * in the page), the leads table shows the new columns, and the filters reach the leads and CSV requests.
 * With HOSTEL_SHOTS=<dir> it saves a screenshot of the section.
 */
import { expect, test } from "@playwright/test";
import { mockApi } from "./mockApi";

const SHOTS = process.env.HOSTEL_SHOTS || "";

const INSIGHTS = {
  total_interested: 12, telangana: 5, other_states: 5, outside_india: 1, not_provided: 1, states_represented: 5,
  completion_rate: 91.7,
  by_state: [
    { state: "Telangana", code: "TG", count: 5 }, { state: "Andhra Pradesh", code: "AP", count: 2 },
    { state: "Karnataka", code: "KA", count: 1 }, { state: "Kerala", code: "KL", count: 1 },
    { state: "Bihar", code: "BR", count: 1 }, { state: "Outside India", code: "OUTSIDE_INDIA", count: 1 },
  ],
};

const LEAD = {
  id: "11111111-1111-4111-8111-111111111111", name: "Test Student", phone: "9000000001", email: null,
  program_interest: "B.Tech CSE", score: null, exam_type: null, source: "chat_inquiry", conversation_id: null,
  status: "new", created_at: "2026-12-09T10:00:00Z", metadata: { update_questions: ["Can I taste the hostel food?"] }, home_state: "Karnataka",
  hostel_interested: true, hostel_interest_at: "2026-12-09T10:05:00Z", state_captured_at: "2026-12-09T10:06:00Z",
};

test("hostel insights section, lead columns and filters", async ({ page }) => {
  const leadQueries: URLSearchParams[] = [];
  const insightQueries: URLSearchParams[] = [];
  await mockApi(page, {
    "/api/v1/admin/stats": (route) => route.fulfill({ json: { total_documents: 0, active_documents: 0,
      total_conversations: 0, total_messages: 0, positive_feedback: 0, negative_feedback: 0 } }),
    "/api/v1/admin/documents": (route) => route.fulfill({ json: { documents: [] } }),
    "/api/v1/admin/feedback": (route) => route.fulfill({ json: { items: [] } }),
    "/api/v1/admin/conversations": (route) => route.fulfill({ json: { conversations: [], total: 0 } }),
    "/api/v1/admin/leads/stats": (route) => route.fulfill({ json: { total_leads: 1, chat_leads: 1,
      calculator_leads: 0, today_leads: 0, enrolled_leads: 0 } }),
    "/api/v1/admin/leads": (route) => {
      leadQueries.push(new URL(route.request().url()).searchParams);
      return route.fulfill({ json: { total: 1, items: [LEAD] } });
    },
    "/api/v1/admin/leads/hostel-insights": (route) => {
      insightQueries.push(new URL(route.request().url()).searchParams);
      return route.fulfill({ json: INSIGHTS });
    },
  });
  await page.setViewportSize({ width: 1360, height: 1000 });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/?tab=leads#sru-ops-9f4a7c2e");

  // the tab opens on the leads list; the insights are one tap away
  const views = page.getByRole("tablist", { name: "Leads views" });
  await expect(views.getByRole("tab", { name: /Leads/ })).toHaveAttribute("aria-selected", "true");
  const row = page.locator("tr.lead-row").first();
  await expect(row).toContainText("Karnataka");
  await expect(row).toContainText("Hostel interested");
  await row.getByText("University follow-up").click();
  await expect(row.getByText("Can I taste the hostel food?")).toBeVisible();
  if (SHOTS) await page.locator(".admin-table-card").screenshot({ path: `${SHOTS}/admin-leads.png` });

  await page.getByRole("button", { name: "Filters", exact: true }).click();
  await page.getByRole("combobox", { name: "Home state" }).selectOption("Kerala");
  await page.getByRole("combobox", { name: "Hostel interest" }).selectOption("yes");
  // each choice is asked at once; the last question carries both
  await expect.poll(() => leadQueries.at(-1)?.get("hostel_interested")).toBe("true");
  expect(leadQueries.at(-1)?.get("home_state")).toBe("Kerala");

  await views.getByRole("tab", { name: "Hostel & regions" }).click();
  const panel = page.getByRole("region", { name: "Hostel Interest & Regional Insights" });
  await expect(panel).toBeVisible();
  await expect(panel.locator(".metric-box").filter({ hasText: "Hostel-interested students" })).toContainText("12");
  await expect(panel.locator(".metric-box").filter({ hasText: "State completion rate" })).toContainText("91.7%");
  await expect(panel.getByRole("listitem", { name: "Telangana: 5 students" })).toBeVisible();
  await expect(panel.getByRole("listitem", { name: "Goa: 0 students" })).toBeVisible();
  await expect(panel.locator(".hi-bar-row").first()).toContainText("Telangana");
  if (SHOTS) await panel.screenshot({ path: `${SHOTS}/admin-insights.png` });

  await panel.getByRole("button", { name: "7 days" }).click();
  await expect.poll(() => insightQueries.at(-1)?.get("date_from") || "").not.toBe("");

  // a map tile filters the leads to that state's hostel-interested students and shows the list
  await panel.getByRole("listitem", { name: "Bihar: 1 student" }).click();
  await expect.poll(() => leadQueries.at(-1)?.get("home_state")).toBe("Bihar");
  await expect(views.getByRole("tab", { name: /Leads/ })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("combobox", { name: "Home state" })).toHaveValue("Bihar");

  // the CSV uses the same filters
  const exportUrl = page.waitForRequest((r) => r.url().includes("/api/v1/admin/leads/export"));
  await page.getByRole("button", { name: "Export CSV" }).click();
  await page.getByRole("button", { name: "Download CSV" }).click();
  const url = new URL((await exportUrl).url());
  expect(url.searchParams.get("home_state")).toBe("Bihar");
  expect(url.searchParams.get("hostel_interested")).toBe("true");
});
