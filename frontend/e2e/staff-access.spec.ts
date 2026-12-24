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

test("forgot password and first sign-in request a private link without a password", async ({
  page,
}) => {
  const requests: unknown[] = [];
  await mockApi(page, {
    [auth + "/mode"]: (r) => r.fulfill({ json: { email: true } }),
    [auth + "/request"]: (r, body) => {
      requests.push(body);
      return r.fulfill({ status: 202, json: { status: "requested" } });
    },
  });
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto(staff);
  for (const [label, submit] of [
    ["Forgot password?", "Email reset link"],
    ["First sign-in", "Email setup link"],
  ]) {
    await page.getByRole("button", { name: label, exact: true }).click();
    await expect(page.getByLabel("Password", { exact: true })).toHaveCount(0);
    await page.getByLabel("Email address").fill("person@example.org");
    await page.getByRole("button", { name: submit }).click();
    await expect(page.getByRole("status")).toContainText(
      "If your address has access",
    );
    await page.getByRole("button", { name: "Back to sign in" }).click();
  }
  expect(requests).toEqual([
    { email: "person@example.org" },
    { email: "person@example.org" },
  ]);
});

test("Super Admin previews are isolated, student drafts cannot be sent, and updates require confirmation", async ({
  page,
}) => {
  const identity = {
    actor: "owner",
    role: "Super Admin",
    owner: true,
    permissions: [],
    private: true,
    cleanup: false,
  };
  const user = {
    id: "staff-id",
    name: "Test user",
    email: "staff@example.org",
    handle: "staff",
    role: "Counsellor",
    status: "active",
    team: "",
    assigned: 0,
  };
  const content = {
    subject: "Sample",
    heading: "Update",
    message: "{{Update}}",
    note: "Check",
    button: "Open",
    enabled: true,
  };
  const common = {
    content,
    defaults: content,
    revision: 0,
    optional: false,
    preview: "<h1>Preview</h1>",
    fields: ["ActionURL", "Update"],
    file: "template.html",
    trigger: "Example trigger",
    subject: "Sample",
  };
  const sent: unknown[] = [];
  await mockApi(page, {
    [auth + "/mode"]: (r) => r.fulfill({ json: { email: true } }),
    [auth + "/login"]: (r) =>
      r.fulfill({
        json: {
          ...identity,
          token: "crm1_" + "x".repeat(43),
          expires: new Date(Date.now() + 600000).toISOString(),
        },
      }),
    [crm + "/permissions"]: (r) => r.fulfill({ json: identity }),
    [crm + "/session/log"]: (r) => r.fulfill({ json: [] }),
    [crm + "/access"]: (r, body) => {
      if (body) {
        sent.push(body);
        return r.fulfill({ json: { status: "accepted" } });
      }
      return r.fulfill({
        json: {
          users: [user],
          roles: [],
          permissions: [],
          invitations: [],
          events: [],
          sender: "accounts@example.org",
          configured: true,
        },
      });
    },
    [crm + "/mail/notice/history"]: (r) => r.fulfill({ json: [] }),
    [crm + "/mail/notice/preview"]: (r, body) => {
      expect(body.subject).toBe("New subject");
      return r.fulfill({ json: { preview: "<p>Edited preview</p>" } });
    },
    [crm + "/mail/notice"]: (r, body) => {
      expect(r.request().method()).toBe("PUT");
      expect(body).toEqual({
        revision: 0,
        content: { ...content, subject: "New subject" },
        code: "123456",
      });
      return r.fulfill({ json: { revision: 1 } });
    },
    [crm + "/mail"]: (r) =>
      r.fulfill({
        json: {
          images: {},
          editable: true,
          items: [
            {
              ...common,
              key: "notice",
              group: "Staff access",
              label: "Staff update",
              source: "staff",
            },
            {
              ...common,
              key: "admission-1",
              group: "Fees & funding",
              label: "Tuition estimate",
              source: "draft",
            },
          ],
        },
      }),
  });
  await page.goto(staff);
  await page.getByLabel("Email address").fill("owner@example.org");
  await page.getByLabel("Password", { exact: true }).fill("b".repeat(24));
  await page.getByLabel("Authenticator code").fill("123456");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page
    .locator("aside")
    .getByText("Staff access", { exact: true })
    .click();
  await page.getByRole("button", { name: "Email templates" }).click();
  await expect(page.locator('iframe[title="Email preview"]')).toHaveAttribute(
    "sandbox",
    "",
  );
  await page.getByLabel("Template category").selectOption("Fees & funding");
  await expect(page.getByText("ADMISSIONS · PREVIEW ONLY")).toBeVisible();
  await expect(page.getByLabel("Staff recipient")).toHaveCount(0);
  await page.getByLabel("Template category").selectOption("Staff access");
  await page.getByRole("button", { name: "Edit template" }).click();
  await page.getByLabel("Email subject").fill("New subject");
  await page.getByRole("button", { name: "Update preview" }).click();
  await expect(
    page
      .frameLocator('iframe[title="Draft preview"]')
      .getByText("Edited preview"),
  ).toBeVisible();
  await page.getByLabel("Fresh authenticator code").fill("123456");
  await page.getByRole("button", { name: "Save template" }).click();
  await expect(page.getByText("Saved version 1.")).toBeVisible();
  await page.getByLabel("Staff recipient").selectOption("staff-id");
  await page.getByRole("button", { name: "Write update" }).click();
  expect(sent).toEqual([]);
  await page.getByLabel("Team update").fill("Review the schedule");
  await page.getByLabel("Fresh authenticator code").fill("654321");
  await page.getByRole("button", { name: "Send staff update" }).click();
  await expect(page.getByText(/Resend accepted/)).toBeVisible();
  expect(sent).toEqual([
    {
      action: "notice",
      code: "654321",
      user_id: "staff-id",
      message: "Review the schedule",
    },
  ]);
});
