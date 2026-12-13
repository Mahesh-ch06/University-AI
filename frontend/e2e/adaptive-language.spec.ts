/*
 * Adaptive language (docs/75): the first-visit language form (searchable list, Auto-detect default, script choice
 * with per-language examples, Let's get started, Skip, shown once), the UI following the chosen language without a
 * reload, the in-chat language settings, localized chip labels that still send the original value, and the admin
 * Language & Regional Insights section. With LANG_SHOTS=<dir> it saves screenshots (light and dark, desktop and
 * mobile). The API is mocked (e2e/mockApi.ts): no backend, model or network.
 */
import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

const SHOTS = process.env.LANG_SHOTS || "";
// screenshots for people: sharp (2x) and without the entrance animation half-way through
if (SHOTS) test.use({ deviceScaleFactor: 2, reducedMotion: "reduce" });

type Prefs = Record<string, any>;

async function openChat(page: Page, opts: { prefs?: Prefs; dark?: boolean } = {}) {
  const puts: any[] = [];
  const sent: any[] = [];
  let prefs: Prefs = { preferred_language: null, preferred_script: "Latn", auto_language_switch: true,
    language_lock: false, onboarding: null, ...(opts.prefs || {}) };
  await mockApi(page, {
    "/api/v1/agent/profile": (route) =>
      route.fulfill({ json: { status: "ok", profile: { name: "Test Student", phone: "9876543210" } } }),
    "/api/v1/agent/language-preferences": (route, body) => {
      if (route.request().method() === "PUT") {
        puts.push(body);
        const next = { ...prefs };
        if ("preferred_language" in body) next.preferred_language = body.preferred_language === "auto" ? null : body.preferred_language;
        if ("preferred_script" in body) next.preferred_script = body.preferred_script === "default" ? "Latn" : body.preferred_script;
        if ("auto_language_switch" in body) next.auto_language_switch = body.auto_language_switch;
        if (body.onboarding) next.onboarding = body.onboarding;
        next.language_lock = Boolean(next.preferred_language) && next.auto_language_switch === false;
        prefs = next;
      }
      return route.fulfill({ json: { status: "ok", preferences: prefs } });
    },
    "/api/v1/agent/stream": (route, body) => {
      sent.push(body);
      return route.fulfill({
        headers: { "Content-Type": "text/event-stream" },
        body: sseAnswer("4-sharing AC room hostel fee **₹1,35,000** per year untundi.", {
          language: { language: "te", script: "Latn", source: "preferred", detected: "te", confidence: 0.75,
            mixed: false, status: "beta" },
          suggestions: ["Hostel facilities"],
          suggestion_labels: { "Hostel facilities": "Hostel facilities enti?" },
        }),
      });
    },
  });
  if (opts.dark) await page.addInitScript(() => { document.documentElement.dataset.theme = "dark"; });
  await page.goto("/?mode=widget");
  return { puts, sent };
}

for (const vp of [
  { name: "desktop", width: 1280, height: 860, dark: false },
  { name: "mobile", width: 390, height: 844, dark: false },
  { name: "desktop-dark", width: 1280, height: 860, dark: true },
  { name: "mobile-dark", width: 390, height: 844, dark: true },
]) {
  test(`first-visit language form (${vp.name})`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    const { puts } = await openChat(page, { dark: vp.dark });
    const form = page.locator("form.lf-onboarding").filter({ visible: true }).first();
    await expect(form.getByRole("heading", { name: "Let's speak your language" })).toBeVisible();
    await expect(form.getByText("Your Buddy. Your Language.")).toBeVisible();
    await expect(form.getByText("Feel comfortable asking me anything in the language you prefer.")).toBeVisible();
    await expect(form.getByText("You can change your language anytime.")).toBeVisible();
    const combo = form.getByRole("combobox", { name: "Preferred language" });
    await expect(combo).toHaveValue(/Auto-detect/);                         // the default
    await expect(form.locator(".lf-scripts")).toHaveCount(0);              // no script choice for Auto-detect
    if (SHOTS) await form.screenshot({ path: `${SHOTS}/language-form-${vp.name}.png` });

    // searchable: English names, native names and aliases
    await combo.click();
    await expect(form.getByRole("option").first()).toBeVisible();
    await combo.fill("తెలు");
    await expect(form.getByRole("option", { name: /Telugu/ })).toBeVisible();
    await combo.fill("tel");
    await form.getByRole("option", { name: /Telugu/ }).first().click();

    // script choice: Roman default, examples from the spec
    const scripts = form.locator(".lf-scripts");
    await expect(scripts.getByText("Meeru ela unnaru?")).toBeVisible();
    await expect(scripts.getByText("మీరు ఎలా ఉన్నారు?")).toBeVisible();
    await expect(scripts.getByRole("radio").first()).toBeChecked();
    if (SHOTS) await form.screenshot({ path: `${SHOTS}/language-form-telugu-${vp.name}.png` });

    // Marathi shows Marathi examples, never Telugu ones
    await combo.click();
    await combo.fill("marathi");
    await form.getByRole("option", { name: /Marathi/ }).first().click();
    await expect(scripts.getByText("Tumhi kase aahat?")).toBeVisible();
    await expect(scripts.getByText("Meeru ela unnaru?")).toHaveCount(0);

    await combo.click();
    await combo.fill("telugu");
    await form.getByRole("option", { name: /Telugu/ }).first().click();
    await form.getByRole("button", { name: "Let's get started" }).click();
    await expect.poll(() => puts.length).toBe(1);
    // a language picked on the first-visit form holds for the whole chat (owner's rule, 13 Dec 2026)
    expect(puts[0]).toMatchObject({ preferred_language: "te", preferred_script: "Latn", onboarding: "completed",
      source: "onboarding", auto_language_switch: false });
    await expect(page.locator("form.lf-onboarding")).toHaveCount(0);
    // the UI follows at once, without a reload or a new chat
    await expect(page.getByText(/Nenu SRU Buddy/).first()).toBeVisible();
    if (SHOTS) await page.screenshot({ path: `${SHOTS}/chat-after-choice-${vp.name}.png` });

    // returning student: never asked again
    await page.reload();
    await expect(page.getByText(/Nenu SRU Buddy/).first()).toBeVisible();
    await expect(page.locator("form.lf-onboarding")).toHaveCount(0);
  });
}

test("skip hides the form for good and English stays", async ({ page }) => {
  const { puts } = await openChat(page);
  const form = page.locator("form.lf-onboarding").filter({ visible: true }).first();
  await form.getByRole("button", { name: "Skip" }).click();
  await expect(page.locator("form.lf-onboarding")).toHaveCount(0);
  await expect.poll(() => puts.at(-1)?.onboarding).toBe("skipped");
  await page.reload();
  await expect(page.getByText(/I'm SRU Buddy/).first()).toBeVisible();
  await expect(page.locator("form.lf-onboarding")).toHaveCount(0);
});

test("in-chat settings change language and script; chips show labels and send the original", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 860 });
  const { puts, sent } = await openChat(page, { prefs: { preferred_language: "te", preferred_script: "Latn",
    onboarding: "completed" } });
  await expect(page.locator("form.lf-onboarding")).toHaveCount(0);

  const box = page.locator("textarea, input[type=text]").filter({ visible: true }).last();
  await box.fill("hostel fee entha?");
  await box.press("Enter");
  const gate = page.getByRole("region", { name: "Student details" });
  if (await gate.isVisible().catch(() => false)) {
    await gate.getByRole("textbox", { name: "Your Name" }).fill("Test Student");
    await gate.getByRole("button", { name: /Continue/ }).click();
    await gate.getByRole("textbox", { name: "Mobile Number" }).fill("9876543210");
    await gate.getByRole("button", { name: /Continue/ }).click();
  }
  await expect(page.getByText("₹1,35,000").first()).toBeVisible();
  const chip = page.getByRole("button", { name: "Hostel facilities enti?" }).first();
  await expect(chip).toBeVisible();
  await chip.click();
  await expect.poll(() => sent.at(-1)?.message).toBe("Hostel facilities");   // the stable value, not the label

  await page.locator("button.lf-hdr-btn").filter({ visible: true }).first().click();
  const panel = page.locator(".lf-settings").filter({ visible: true }).first();
  await expect(panel).toBeVisible();
  if (SHOTS) await panel.screenshot({ path: `${SHOTS}/language-settings.png` });
  const combo = panel.getByRole("combobox");
  await combo.click();
  await combo.fill("hindi");
  await panel.getByRole("option", { name: /Hindi/ }).first().click();
  await panel.locator("label.lf-script").nth(1).click();                  // Devanagari
  await expect(panel.locator(".lf-modes")).toHaveCount(0);                // no adapt/keep toggle: a selection holds
  await panel.locator("button.lf-primary").click();
  await expect.poll(() => puts.length).toBe(1);
  expect(puts[0]).toMatchObject({ preferred_language: "hi", preferred_script: "Deva", auto_language_switch: false,
    source: "settings" });
  // the chat is still there: settings never clear it
  await expect(page.getByText("₹1,35,000").first()).toBeVisible();
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/chat-hindi-settings-saved.png` });
});

test("admin Language & Regional Insights shows the API's numbers and exports CSV", async ({ page }) => {
  const insightQueries: URLSearchParams[] = [];
  const DATA = {
    explicit_users: 9, users_without_explicit: 14, active_users: 21, total_changes: 4,
    by_language: [{ code: "te", name: "Telugu", count: 4 }, { code: "hi", name: "Hindi", count: 3 },
      { code: "ta", name: "Tamil", count: 1 }, { code: "en", name: "English", count: 1 }],
    detected_languages: [{ code: "en", name: "English", count: 12 }, { code: "te", name: "Telugu", count: 7 },
      { code: "hi", name: "Hindi", count: 4 }],
    reply_languages: [{ code: "en", name: "English", turns: 40 }, { code: "te", name: "Telugu", turns: 22 }],
    scripts: { roman: 6, native: 2 }, modes: { auto: 7, locked: 2 },
    by_state: [{ state: "Telangana", total: 4, languages: [{ code: "te", name: "Telugu", count: 4 }] },
      { state: "Bihar", total: 2, languages: [{ code: "hi", name: "Hindi", count: 2 }] }],
    trend: [{ date: "2026-12-07", languages: { en: 10, te: 6, hi: 2 } },
      { date: "2026-12-08", languages: { en: 14, te: 8, hi: 3, ta: 1 } },
      { date: "2026-12-09", languages: { en: 16, te: 8, hi: 4, mr: 2 } }],
    changes: [{ from: "auto", from_name: "Auto-detect", to: "te", to_name: "Telugu", count: 3 },
      { from: "te", from_name: "Telugu", to: "en", to_name: "English", count: 1 }],
    change_sources: { onboarding: 3, settings: 1 },
  };
  await mockApi(page, {
    "/api/v1/admin/stats": (route) => route.fulfill({ json: { total_documents: 0, active_documents: 0,
      total_conversations: 0, total_messages: 0, positive_feedback: 0, negative_feedback: 0 } }),
    "/api/v1/admin/documents": (route) => route.fulfill({ json: { documents: [] } }),
    "/api/v1/admin/feedback": (route) => route.fulfill({ json: { items: [] } }),
    "/api/v1/admin/conversations": (route) => route.fulfill({ json: { conversations: [], total: 0 } }),
    "/api/v1/admin/leads/stats": (route) => route.fulfill({ json: { total_leads: 1, chat_leads: 1,
      calculator_leads: 0, today_leads: 0, enrolled_leads: 0 } }),
    "/api/v1/admin/leads": (route) => route.fulfill({ json: { total: 1, items: [{
      id: "11111111-1111-4111-8111-111111111111", name: "Test Student", phone: "9000000001", email: null,
      program_interest: "B.Tech CSE", score: null, exam_type: null, source: "chat_inquiry", conversation_id: null,
      status: "new", created_at: "2026-12-09T10:00:00Z", metadata: null, home_state: "Telangana",
      hostel_interested: false, preferred_language: "te", preferred_script: "Latn", last_detected_language: "te",
      language_preference_updated_at: "2026-12-09T10:02:00Z" }] } }),
    "/api/v1/admin/leads/hostel-insights": (route) => route.fulfill({ json: { total_interested: 0, telangana: 0,
      other_states: 0, outside_india: 0, not_provided: 0, states_represented: 0, completion_rate: 0, by_state: [] } }),
    "/api/v1/admin/language-insights": (route) => {
      insightQueries.push(new URL(route.request().url()).searchParams);
      return route.fulfill({ json: DATA });
    },
    "/api/v1/admin/language-insights/export": (route) =>
      route.fulfill({ headers: { "Content-Type": "text/csv" }, body: "Student (masked)\n" }),
  });
  await page.setViewportSize({ width: 1360, height: 1100 });
  await page.addInitScript(() => sessionStorage.setItem("university_ai_admin_key", "test-admin-key"));
  await page.goto("/#sru-ops-9f4a7c2e");

  const panel = page.getByRole("region", { name: "Language & Regional Insights" });
  await expect(panel).toBeVisible();
  await expect(panel.locator(".li-kpi").filter({ hasText: "Students who chose a language" })).toContainText("9");
  await expect(panel.locator(".li-kpi").filter({ hasText: "without a choice" })).toContainText("14");
  await expect(panel.getByText("Chosen by students")).toBeVisible();
  await expect(panel.getByText("Automatic").first()).toBeVisible();
  await expect(panel.locator(".li-bar-row").first()).toContainText("Telugu");
  await expect(panel.getByText("Auto-detect → Telugu")).toBeVisible();
  await panel.getByRole("button", { name: "Show table" }).click();
  await expect(panel.locator(".li-table").first()).toContainText("2026-12-09");
  await panel.getByRole("button", { name: "Show chart" }).click();
  if (SHOTS) {
    // the section scrolls inside the admin body, under the top bar: show it whole at the top of that body
    await page.setViewportSize({ width: 1360, height: 2300 });
    await panel.evaluate((el) => el.scrollIntoView({ block: "start" }));
    await panel.screenshot({ path: `${SHOTS}/admin-language-insights.png` });
    await page.setViewportSize({ width: 1360, height: 1100 });
  }

  await panel.getByRole("combobox", { name: "Filter insights by language" }).selectOption("te");
  await expect.poll(() => insightQueries.at(-1)?.get("language")).toBe("te");
  const exported = page.waitForRequest((r) => r.url().includes("/api/v1/admin/language-insights/export"));
  await panel.getByRole("button", { name: "Export language insights as CSV" }).click();
  expect(new URL((await exported).url()).searchParams.get("language")).toBe("te");

  const row = page.locator("tr.lead-row").first();
  await expect(row).toContainText("Telugu");
  await expect(row).toContainText("Detected: Telugu");
  if (SHOTS) await page.locator(".admin-table-card").screenshot({ path: `${SHOTS}/admin-leads-language.png` });
});
