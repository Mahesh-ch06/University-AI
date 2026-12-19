import { randomUUID } from "node:crypto";
import { defineConfig, devices } from "@playwright/test";

/*
 * Release journey (npm run test:release): the widget against the REAL backend (backend/tests/e2e/release_server.py)
 * with production-default chat settings and the language model replaced by a fixed fake. The caller provides
 * DISPOSABLE services: DATABASE_URL (a fresh, migrated test database) and REDIS_URL (a throwaway Redis database).
 */
const staffKey = process.env.SRU_RELEASE_TEST_KEY ??= randomUUID();
const WEB = Number(process.env.E2E_WEB_PORT || 4175);
const API = Number(process.env.E2E_API_PORT || 8099);
const python = process.env.E2E_PYTHON || "python";

export default defineConfig({
  testDir: "./e2e/release",
  timeout: 120_000,
  expect: { timeout: 20_000 },
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  use: { baseURL: `http://localhost:${WEB}`, trace: "off", screenshot: "off" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `${python} tests/e2e/release_server.py`,
      cwd: "../backend",
      url: `http://127.0.0.1:${API}/ping`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { ADMIN_API_KEY: staffKey, E2E_API_PORT: String(API), E2E_WEB_ORIGIN: `http://localhost:${WEB}` },
    },
    {
      command: `npx vite --port ${WEB} --strictPort`,
      url: `http://localhost:${WEB}`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: { VITE_API_BASE_URL: `http://127.0.0.1:${API}` },
    },
  ],
});
