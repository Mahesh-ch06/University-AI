import { expect, test } from "@playwright/test";
import { mockApi } from "./mockApi";

const staff = "/#sru-ops-9f4a7c2e";
const auth = "/api/v1/crm-auth";
const crm = "/api/v1/admin/crm";

test("an invite is scrubbed on open and only consumed on explicit submission", async ({
  page,
}) => {
  const ticket = "x".repeat(43);
  const activations: string[] = [];
  await mockApi(page, {
    [auth + "/mode"]: (r) => r.fulfill({ json: { email: true } }),
    [auth + "/link"]: (r, body) => {
      expect(body).toEqual({ token: ticket });
      return r.fulfill({ json: { kind: "invite", secret: "EXAMPLE" } });
    },
    [auth + "/activate"]: (r, body) => {
      activations.push(body.token);
      return r.fulfill({ status: 204 });
    },
  });
  await page.setViewportSize({ width: 360, height: 780 });
  await page.goto(staff + "?ticket=" + ticket);
  await expect(page.getByText("EXAMPLE", { exact: true })).toBeVisible();
  expect(page.url()).not.toContain("ticket");
  expect(activations).toEqual([]);
  await page.getByLabel("New password", { exact: true }).fill("a".repeat(24));
  await page.getByLabel("Confirm password").fill("a".repeat(24));
  await page.getByLabel("Authenticator code").fill("123456");
  await page.getByRole("button", { name: "Save password" }).click();
  await expect(
    page.getByRole("button", { name: "Sign in", exact: true }),
  ).toBeVisible();
  expect(activations).toEqual([ticket]);
  await expect(page.getByText("EXAMPLE", { exact: true })).toHaveCount(0);
});

test("assigned accounts only see their roster and keep the session in memory", async ({
  page,
}) => {
  const session = "crm1_" + "y".repeat(43);
  const identity = {
    actor: "staff",
    role: "Counsellor",
    owner: false,
    permissions: ["assigned"],
    private: false,
    cleanup: false,
  };
  let signedOut = false;
  const calls: string[] = [];
  await mockApi(page, {
    [auth + "/mode"]: (r) => r.fulfill({ json: { email: true } }),
    [auth + "/login"]: (r) =>
      r.fulfill({
        json: {
          ...identity,
          token: session,
          expires: new Date(Date.now() + 600_000).toISOString(),
        },
      }),
    [crm + "/permissions"]: (r) => r.fulfill({ json: identity }),
    [crm + "/assigned"]: (r) => {
      expect(r.request().headers()["x-admin-key"]).toBe(session);
      return r.fulfill({ json: [] });
    },
    [crm + "/access"]: (r) => {
      calls.push("forbidden");
      return r.fulfill({ status: 403 });
    },
    [crm + "/session/logout"]: (r) => {
      signedOut = true;
      return r.fulfill({ status: 204 });
    },
  });
  await page.goto(staff.replace("/#", "/?tab=access#"));
  await page.getByLabel("Email address").fill("staff@example.org");
  await page.getByLabel("Password", { exact: true }).fill("b".repeat(24));
  await page.getByLabel("Authenticator code").fill("123456");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  const nav = page.locator("aside");
  await expect(nav.getByText("My students", { exact: true })).toBeVisible();
  await expect(
    nav.getByText(/Staff access|Data controls|Student chats/),
  ).toHaveCount(0);
  expect(
    await page.evaluate(() => JSON.stringify([sessionStorage, localStorage])),
  ).not.toContain(session);
  await page.setViewportSize({ width: 390, height: 800 });
  const mobile = page.getByRole("navigation", { name: "Mobile navigation" });
  await expect(mobile.getByText("My students")).toBeVisible();
  await expect(mobile.getByText(/More/)).toBeHidden();
  await page.setViewportSize({ width: 1280, height: 800 });
  await nav.getByRole("button", { name: "Sign out" }).click();
  await expect.poll(() => signedOut).toBeTruthy();
  await expect(page.getByLabel("Email address")).toBeVisible();
  expect(calls).toEqual([]);
});
