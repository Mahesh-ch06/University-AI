import { expect, test, type Page } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

async function ask(page: Page, events: string) {
  await mockApi(page, {
    "/api/v1/agent/profile": route => route.fulfill({ json: { status: "ok", profile: { name: "Test", phone: "9876511111" } } }),
    "/api/v1/agent/stream": route => route.fulfill({ headers: { "Content-Type": "text/event-stream" }, body: events }),
  });
  await page.goto("/?mode=widget");
  const box = page.getByRole("textbox", { name: "Ask SRU Buddy" });
  await box.fill("Show the estimate again");
  await box.press("Enter");
}

const card = { type: "fee_tuition", data: {
  applicant: "son", scenario: true, academic_year: "2027-28", program: "B.Tech CSE",
  merit_percent: 30, scholarship: { status: "applied", amount: "₹1,02,000" },
  semester_tuition: { standard: "₹1,70,000", confirmed: ["₹1,19,000", "₹1,19,000"] },
} };

test("compact scenario card states savings and semester amount separately", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  await ask(page, sseAnswer("An alternative estimate.", { cards: [card] }));
  const tuition = page.locator(".fp-stage--tuition");
  await expect(tuition).toContainText("What-if estimate");
  await expect(tuition).toContainText("30% merit scholarship · ₹1,02,000 off first-year tuition");
  await expect(tuition.locator(".fp-stage-amount")).toHaveText("₹1,19,000");
  expect(await tuition.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true);
});

test("an empty final list removes intermediate cards", async ({ page }) => {
  const intermediate = [ {type: "tool", name: card.type, result: card.data, status: "done"}, {type:"card", card} ];
  const stream = intermediate.map(e => "data: " + JSON.stringify(e) + "\n\n").join("");
  await ask(page, stream + sseAnswer("The building is still unconfirmed.", { cards: [] }));
  await expect(page.getByText("The building is still unconfirmed.")).toBeVisible();
  await expect(page.locator(".fp-stage--tuition")).toHaveCount(0);
});

for (const mode of ["table", "grouped"]) {
  test("programme-specific concession band in " + mode, async ({ page }) => {
    const items = [{ category: "Group A", per_year: "₹15,000" }, { category: "Group B", per_year: "₹25,000" }];
    const data = { max_concessions: 2, band_limit: 60000, scholarship_amount: 37500, mode, all_categories: items,
      groups: mode === "grouped" ? [{key: "one", title: "Categories", items}] : undefined };
    await ask(page, sseAnswer("Check the amounts.", { cards: [{type: "get_special_concessions", data}] }));
    await expect(page.locator(".fp-concessions")).toContainText("₹60,000 a year");
    await expect(page.locator(".fp-concessions")).not.toContainText("₹1,44,000");
  });
}
