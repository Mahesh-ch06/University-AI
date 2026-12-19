import { defineConfig, devices } from "@playwright/test";

/*
 * Browser tests (npm run test:e2e). The widget runs on the Vite dev server and talks to a fake API origin
 * (http://api.sru.test) that each test answers with page.route, so no backend, model or network is needed.
 * Fee amounts in the answers are the fee engine's own (e2e/fixtures/engine-btech-cse-92.json, checked against
 * the engine by backend/tests/test_e2e_fee_fixture.py).
 */
const PORT = Number(process.env.E2E_PORT || 4174);

export default defineConfig({
  testDir: "./e2e",
  testIgnore: ["**/release/**"],
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: "off",
    screenshot: "off",
  },
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] } },
    ...(process.env.CROSS_BROWSER ? [
      { name: "firefox", use: { ...devices["Desktop Firefox"] } },
      { name: "webkit", use: { ...devices["Desktop Safari"] } },
    ] : []),
  ],
  webServer: {
    command: `npx vite --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: { VITE_API_BASE_URL: "http://api.sru.test" },
  },
});
