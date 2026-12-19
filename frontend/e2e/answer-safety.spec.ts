import { expect, test } from "@playwright/test";
import { mockApi, sseAnswer } from "./mockApi";

test("a previous answer with a copied fact header displays only the public wording", async ({ page }) => {
  const header = "[fact.placements.packages_and_averages | as stated by SRU - attribute it | source: Career policy (05).]";
  await mockApi(page, {
    "/api/v1/agent/stream": route => route.fulfill({
      headers: { "Content-Type": "text/event-stream" },
      body: sseAnswer("Offers differ from students placed " + header + ". See [SRU](https://sru.edu.in/placements/)."),
    }),
  });
  await page.goto("/?mode=widget");
  const input = page.getByRole("textbox", { name: /Ask anything|Ask SRU Buddy/ }).first();
  await input.fill("How many students were placed?");
  await input.press("Enter");
  await expect(page.getByText(/Offers differ from students placed\./)).toBeVisible();
  await expect(page.getByRole("link", { name: "SRU", exact: true })).toHaveAttribute("href", "https://sru.edu.in/placements/");
  await expect(page.getByText(/fact\.placements|attribute it/)).toHaveCount(0);
});
