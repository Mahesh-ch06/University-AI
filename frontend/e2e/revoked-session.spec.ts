/*
 * Dec 2026: session IDs from the conversation exports in the git history are public, so the API refuses them with
 * HTTP 410 {"code": "session_revoked"} (backend/app/revoked_ids.py). A browser that still holds such an ID must move
 * to a new session on its own (one reload), and must not keep calling the API with the old ID.
 */
import { expect, test } from "@playwright/test";
import { mockApi } from "./mockApi";

const OLD = "revokedbrowsersession-0001";
const SESSION_KEY = "university_ai_session_id";

test("a revoked session ID is replaced by a new session after one reload", async ({ page }) => {
  await page.addInitScript(([key, old]) => {
    // Only the first page load starts with the old ID (as a returning browser would).
    if (!sessionStorage.getItem("e2e_seeded")) {
      sessionStorage.setItem("e2e_seeded", "1");
      localStorage.setItem(key, old);
    }
  }, [SESSION_KEY, OLD]);

  const sessionsSeen: string[] = [];
  const revokedOrOk = (route: any) => {
    const sid = route.request().headers()["x-session-id"] || new URL(route.request().url()).searchParams.get("session_id") || "";
    sessionsSeen.push(sid);
    if (sid === OLD) {
      return route.fulfill({ status: 410, json: { detail: "This chat has expired. Please start a new chat.", code: "session_revoked" } });
    }
    return route.fulfill({ json: { has_resumable_conversation: false, assessment_status: "none" } });
  };
  await mockApi(page, {
    "/api/v1/agent/recovery-context": revokedOrOk,
    "/api/v1/agent/profile": (route) => route.fulfill({ json: { status: "ok", profile: {} } }),
  });

  let loads = 0;
  page.on("load", () => loads++);
  await page.goto("/?mode=widget");

  // The old execution context disappears during reload. Wait on the observed requests first.
  await expect.poll(() => loads).toBe(2);
  await expect.poll(() => sessionsSeen.some(sid => sid && sid !== OLD)).toBe(true);
  const fresh = await page.evaluate((k) => localStorage.getItem(k), SESSION_KEY);
  expect(fresh).not.toBe(OLD);
  expect(fresh).toMatch(/^[0-9a-f-]{36}$/);
  await expect(page.getByRole("textbox").filter({ visible: true }).first()).toBeVisible();
  await page.waitForTimeout(1500);
  expect(loads).toBe(2);                                         // the first load and exactly one reload
  const afterReload = sessionsSeen.slice(sessionsSeen.lastIndexOf(OLD) + 1);
  expect(afterReload.length).toBeGreaterThan(0);
  expect(afterReload.every((sid) => sid === fresh)).toBe(true);  // only the new session is used afterwards
});
