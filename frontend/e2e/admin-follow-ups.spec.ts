/*
 * Admin > Callback queue (docs/116, STAFF-01 to STAFF-10, UX-08): filters that survive a refresh, topic corrections
 * with a reason, private notes, history, reviewed answers, and a failed server. With FU_SHOTS=<dir> it saves screenshots.
 */
import { expect, test, type Page, type Route } from "@playwright/test";
import { mockApi } from "./mockApi";

const SHOTS = process.env.FU_SHOTS || "";
const NONE = { owner: null, assigned_at: null, waiting_at: null, replied_at: null, reached_at: null, resolved_at: null };
const event = (action: string, created_at: string, more = {}) =>
  ({ action, created_at, staff: "Asha", old_value: null, new_value: null, note: null, ...more });
const LONG = "హాస్టల్ మెస్ లో దీపావళి రోజు రాత్రి భోజనం ఎన్ని గంటలకు ఉంటుంది, మరియు ఆ రోజు ఇంటికి వెళ్ళని విద్యార్థులకు ప్రత్యేక భోజనం ఏర్పాటు చేస్తారా లేదా అని దయచేసి చెప్పండి?";

function seed() {
  return [
    { ...NONE, id: "a1", version: 1, name: "Test Student One", phone: "9000000001", language: "en", topic: "Hostel meals",
      question: "What about Sunday?", context: "Does the canteen have biryani?", detail: "whether the canteen serves biryani every Sunday",
      created_at: "2026-12-20T10:00:00Z", history: [] },
    { ...NONE, id: "a2", version: 4, name: "Test Student Two", phone: "9000000002", language: "te", topic: "Hostel meals", question: LONG,
      context: null, detail: null, owner: "Asha", created_at: "2026-12-10T10:00:00Z", assigned_at: "2026-12-10T11:00:00Z",
      waiting_at: "2026-12-10T12:00:00Z", replied_at: "2026-12-11T09:00:00Z",
      history: [event("assign", "2026-12-10T11:00:00Z", { new_value: "Asha" }), event("wait", "2026-12-10T12:00:00Z"),
        event("reply", "2026-12-11T09:00:00Z")] },
  ];
}

async function open(page: Page, width = 1280) {
  const items = seed() as Record<string, unknown>[];
  const sent: Record<string, unknown>[] = [];
  const queries: string[] = [];
  const answers: Record<string, unknown>[] = [];
  const server = { down: false, conflict: false };
  const failed = (route: Route) => route.fulfill({ status: 500, body: "Traceback: phone 9000000001" });
  await mockApi(page, {
    "/api/v1/admin/stats": r => r.fulfill({ json: { total_documents: 0, active_documents: 0, total_conversations: 0,
      total_messages: 0, positive_feedback: 0, negative_feedback: 0 } }),
    "/api/v1/admin/documents": r => r.fulfill({ json: { documents: [] } }),
    "/api/v1/admin/feedback": r => r.fulfill({ json: { items: [] } }),
    "/api/v1/admin/conversations": r => r.fulfill({ json: { conversations: [], total: 0 } }),
    "/api/v1/admin/leads/stats": r => r.fulfill({ json: { total_leads: 0, chat_leads: 0, calculator_leads: 0, today_leads: 0, enrolled_leads: 0 } }),
    "/api/v1/admin/leads": r => r.fulfill({ json: { total: 0, items: [] } }),
    "/api/v1/admin/follow-ups": r => {
      const q = new URL(r.request().url()).searchParams;
      queries.push(q.toString());
      if (server.down) return failed(r);
      const shown = items.filter(t => (!q.get("topic") || t.topic === q.get("topic")) && (!q.get("owner") || t.owner === q.get("owner"))
        && (!q.get("min_days") || String(t.created_at) < "2026-12-15"));
      return r.fulfill({ json: { items: shown, total: shown.length, as_of: "2026-12-23T10:00:00Z", owners: ["Asha"],
        counts: { open: shown.length, unassigned: 1, assigned: 0, waiting: 0, ready: 1, reached: 0, resolved: 0, all: shown.length },
        topics: [{ topic: "Campus food", gaps: 9, offers: 6, requests: 2, reached: 1 }],
        topic_names: ["Admissions", "Campus food", "Hostel meals"] } });
    },
    ...Object.fromEntries(items.map(t => ["/api/v1/admin/follow-ups/" + t.id, (r: Route) => {
      const change = r.request().postDataJSON();
      sent.push(change);
      if (server.down) return failed(r);
      if (server.conflict || change.version !== t.version) return r.fulfill({ status: 409, json: { detail: "stale" } });
      const history = t.history as object[];
      const now = "2026-12-23T10:01:00Z";
      if (change.action === "topic") {
        history.push(event("topic", now, { staff: change.staff, old_value: t.topic, new_value: change.topic, note: change.note }));
        t.topic = change.topic;
      } else if (change.action === "note") history.push(event("note", now, { staff: change.staff, note: change.note }));
      else if (change.action === "assign") {
        history.push(event("assign", now, { staff: change.staff, old_value: t.owner, new_value: change.owner }));
        t.owner = change.owner; t.assigned_at = now;
      }
      t.version = Number(t.version) + 1;
      return r.fulfill({ json: t });
    }])),
    "/api/v1/admin/reviewed-answers": r => {
      if (server.down) return failed(r);
      if (r.request().method() === "GET") return r.fulfill({ json: answers });
      const draft = r.request().postDataJSON();
      sent.push(draft);
      const { staff, ...rest } = draft;
      answers.unshift({ task_id: null, ...rest, id: "r1", version: 1, status: "draft", live: false, created_by: staff,
        created_at: "2026-12-23T10:00:00Z", approved_by: null, approved_at: null, withdrawn_by: null, withdrawn_at: null });
      return r.fulfill({ status: 201, json: answers[0] });
    },
    "/api/v1/admin/reviewed-answers/r1": r => {
      const change = r.request().postDataJSON();
      sent.push(change);
      Object.assign(answers[0], change.action === "approve" ? { status: "approved", live: true, approved_by: change.staff, version: 2 }
        : { status: "withdrawn", live: false, withdrawn_by: change.staff, version: 3 });
      return r.fulfill({ json: answers[0] });
    },
  });
  await page.setViewportSize({ width, height: 900 });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/#sru-ops-9f4a7c2e");
  await openQueue(page);
  return { items, sent, queries, answers, server, rows: page.locator(".fu-panel article") };
}

async function openQueue(page: Page) {
  const more = page.getByRole("button", { name: "More +", exact: true });
  if ((page.viewportSize()?.width || 1280) <= 1024) await more.click();
  await page.getByRole("button", { name: "Follow-ups" }).filter({ visible: true }).first().click();
  await expect(page.getByRole("heading", { name: "Callback queue" })).toBeVisible();
}

test("STAFF-03: a short question shows what came before it and what is not confirmed", async ({ page }) => {
  const { rows } = await open(page);
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText("What about Sunday?");
  await expect(rows.nth(0)).toContainText("Does the canteen have biryani?");
  await expect(rows.nth(0)).toContainText("whether the canteen serves biryani every Sunday");
  await expect(rows.nth(1)).toContainText("Telugu");
});

test("STAFF-09: filters by topic, age and counsellor are sent, and survive a refresh of the page", async ({ page }) => {
  const { rows, queries } = await open(page);
  await page.getByLabel("Filter by age").selectOption("7");
  await expect(rows).toHaveCount(1);
  await page.getByLabel("Filter by topic").selectOption("Hostel meals");
  await page.getByLabel("Filter by counsellor").selectOption("Asha");
  await expect.poll(() => queries.at(-1)).toBe("status=open&owner=Asha&page=1&size=10&topic=Hostel+meals&min_days=7");
  await page.reload();
  await openQueue(page);
  await expect(page.getByLabel("Filter by age")).toHaveValue("7");
  await expect(page.getByLabel("Filter by topic")).toHaveValue("Hostel meals");
  await expect(page.getByLabel("Filter by counsellor")).toHaveValue("Asha");
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(rows).toHaveCount(2);
});

test("STAFF-09: a wrong topic is corrected with a reason and a name, and the student's words stay", async ({ page }) => {
  const { rows, sent } = await open(page);
  const row = rows.nth(0);
  await row.getByText("History, notes and topic").click();
  await row.getByRole("combobox", { name: "Topic", exact: true }).selectOption("Campus food");
  await expect(row.getByRole("button", { name: "Change topic" })).toBeDisabled();
  await row.getByLabel("Why is it changing?").fill("It is about the canteen");
  await row.getByRole("button", { name: "Change topic" }).click();
  await expect(page.getByRole("status").first()).toContainText("Enter your name first");
  await expect(page.getByLabel("Your name")).toBeFocused();
  expect(sent).toEqual([]);
  await page.getByLabel("Your name").fill("Ravi");
  await row.getByRole("button", { name: "Change topic" }).click();
  await expect(row).toContainText("Topic changed from Hostel meals to Campus food · by Ravi");
  await expect(row).toContainText("It is about the canteen");
  await expect(row).toContainText("What about Sunday?");
  expect(sent).toEqual([{ action: "topic", topic: "Campus food", note: "It is about the canteen", staff: "Ravi", version: 1 }]);
});

test("STAFF-06: an outdated screen saves nothing and shows the latest state", async ({ page }) => {
  const { rows, items, server } = await open(page);
  await page.getByLabel("Your name").fill("Ravi");
  Object.assign(items[0], { owner: "Asha", assigned_at: "2026-12-23T10:00:30Z", version: 2 });
  await rows.nth(0).getByLabel("Counsellor name").fill("Kiran");
  await rows.nth(0).getByRole("button", { name: "Assign" }).click();
  await expect(page.getByRole("status").first()).toContainText("The request changed. Check its latest status.");
  await expect(rows.nth(0)).toContainText("Assigned to Asha");
  expect(server.conflict).toBe(false);
});

test("STAFF-10: a private note is not an answer; a reviewed answer needs a source, dates and an approval", async ({ page }) => {
  const { rows, sent, answers } = await open(page);
  await page.getByLabel("Your name").fill("Ravi");
  const row = rows.nth(1);
  await row.getByText("History, notes and topic").click();
  await row.getByLabel("Private note").fill("The mess in-charge said 8 PM");
  await row.getByRole("button", { name: "Save note" }).click();
  await expect(row).toContainText("The mess in-charge said 8 PM");
  expect(answers).toEqual([]);
  await row.getByRole("button", { name: "Write a reviewed answer" }).click();
  const form = page.locator(".fu-write");
  await expect(form.getByLabel("Answer students will read")).toBeFocused();
  await expect(form.getByLabel("Answer students will read")).toHaveValue("");
  await form.getByLabel("Question").fill("What time is dinner on Diwali?");
  await form.getByLabel("Answer students will read").fill("On Diwali, dinner in the hostel mess is from 7 PM to 8 PM.");
  await form.getByLabel("What it covers").fill("Hostel mess, Diwali");
  await form.getByLabel("Confirmed by").fill("Hostel office");
  await form.getByRole("button", { name: "Save draft" }).click();
  expect(answers).toEqual([]);                             // no source and no last day yet
  await form.getByLabel("Source").fill("Hostel notice, 1 November");
  await form.getByLabel("Last day").fill("2099-11-09");
  await form.getByRole("button", { name: "Save draft" }).click();
  const panel = page.getByRole("region", { name: "Reviewed answers" });
  await expect(panel).toContainText("Draft saved. Students see it only after it is approved.");
  await expect(panel).toContainText("Draft, not shown to students");
  expect(answers[0]).toMatchObject({ task_id: "a2", source: "Hostel notice, 1 November", created_by: "Ravi" });
  if (SHOTS) await panel.screenshot({ path: `${SHOTS}/admin-reviewed-answer.png` });
  await panel.getByRole("button", { name: "Approve for students" }).click();
  await expect(panel).toContainText("Shown to students");
  page.once("dialog", d => d.accept());
  await panel.getByRole("button", { name: "Withdraw" }).click();
  await expect(panel).toContainText("Withdrawn");
  await expect(panel.getByRole("button", { name: "Approve for students" })).toHaveCount(0);
  expect(sent.filter(s => s.action === "note")).toHaveLength(1);
});

test("STAFF-08: questions, offers, requests and students reached are four separate numbers", async ({ page }) => {
  await open(page);
  await expect(page.locator(".fu aside tbody tr td")).toHaveText(["Campus food", "9", "6", "2", "1"]);
});

for (const width of [360, 1280]) {
  test(`UX-08: long questions fit and a failed server keeps the list, filters and typed note at ${width}px`, async ({ page }) => {
    const { rows, server, sent } = await open(page, width);
    await page.getByLabel("Your name").fill("Ravi");
    await expect(rows.nth(1)).toContainText(LONG);
    const row = rows.nth(1);
    await row.getByText("History, notes and topic").click();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/admin-follow-ups-${width}.png`, fullPage: true });
    const wide = await page.locator(".fu").evaluate(el => [...el.querySelectorAll("*"), el].filter(n =>
      n.getBoundingClientRect().right > innerWidth + 1 || n.scrollWidth > n.clientWidth + 1 && getComputedStyle(n).overflowX === "hidden").map(n => n.className || n.tagName));
    expect(wide).toEqual([]);
    await page.getByLabel("Filter by topic").selectOption("Hostel meals");
    await expect(rows).toHaveCount(2);
    await rows.nth(1).getByText("History, notes and topic").click();
    await rows.nth(1).getByLabel("Private note").fill("Call after 5 PM");
    server.down = true;
    await rows.nth(1).getByRole("button", { name: "Save note" }).click();
    await expect(page.getByRole("status").first()).toContainText("Couldn’t save this.");
    await expect(page.getByRole("status").first()).toBeInViewport();       // the note is far down the page on a phone
    await expect(page.locator(".fu-alert").first()).toContainText("This list may be out of date.");
    await expect(page.locator("body")).not.toContainText("Traceback");
    await expect(rows.nth(1).getByLabel("Private note")).toHaveValue("Call after 5 PM");
    server.down = false;
    await page.getByRole("button", { name: "Refresh queue" }).click();
    await expect(page.locator(".fu-alert").first()).toHaveCount(0);
    await expect(page.getByLabel("Filter by topic")).toHaveValue("Hostel meals");
    await rows.nth(1).getByRole("button", { name: "Save note" }).click();
    await expect(rows.nth(1)).toContainText("Call after 5 PM");
    expect(sent.filter(s => s.action === "note")).toHaveLength(2);      // the failed try and the one that was saved
  });
}
