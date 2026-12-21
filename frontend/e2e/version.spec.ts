/* The widget shows only a "Beta" chip; the version number appears when the chip is tapped (Dec 2026). Before that
 * the header, ribbon, sidebar and footer all printed "v4.x.y Beta". */
import { expect, test } from "@playwright/test";
import { APP_VERSION, APP_VERSION_BASE, IS_BETA } from "../src/version";
import { mockApi } from "./mockApi";

// The widget shows the chip in its header; the full-page chat (docs/112) in its sidebar.
for (const [path, chipSelector] of [
  ["/?mode=widget", ".sru-widget-header .beta-badge"],
  ["/", ".sru-page-nav .beta-badge"],
] as const) {
  test(`the version is hidden until the Beta chip is tapped on ${path}`, async ({ page }) => {
    expect(IS_BETA).toBe(true);
    expect(APP_VERSION).toMatch(/-beta/);
    await mockApi(page);
    await page.goto(path);

    const chip = page.locator(chipSelector).filter({ visible: true }).first();
    await expect(chip).toHaveText(/^beta$/i);
    await expect(chip).toHaveAttribute("aria-expanded", "false");
    // Nowhere else on the page prints the version number.
    await expect(page.getByText(`v${APP_VERSION_BASE}`).filter({ visible: true })).toHaveCount(0);

    await chip.click();
    await expect(chip).toHaveAttribute("aria-expanded", "true");
    await expect(chip.locator(".beta-badge-version")).toHaveText(`v${APP_VERSION_BASE}`);

    await chip.click();
    await expect(chip).toHaveAttribute("aria-expanded", "false");
    await expect(chip.locator(".beta-badge-version")).toHaveCount(0);
  });
}
