import { expect, test } from "@playwright/test";
import { encode } from "uqr";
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
  await expect(page.getByRole("heading", { name: "Create your password" })).toBeVisible();
  expect(page.url()).not.toContain("ticket");
  await page.getByLabel("New password", { exact: true }).fill("a".repeat(24));
  await page.getByLabel("Confirm password").fill("a".repeat(24));
  await page.getByRole("button", { name: "Continue" }).click();
  // An older server sends no address for a QR code: the key alone is still enough.
  await expect(page.locator(".staff-key code")).toHaveText("EXAMPLE");
  await expect(page.locator(".staff-qr")).toHaveCount(0);
  expect(activations).toEqual([]);
  await page.getByLabel("Authenticator code").fill("123456");
  await page.getByRole("button", { name: "Finish setup" }).click();
  await expect(
    page.getByRole("button", { name: "Sign in", exact: true }),
  ).toBeVisible();
  expect(activations).toEqual([ticket]);
  await expect(page.locator(".staff-key")).toHaveCount(0);
});

const secret = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP";
const uri = `otpauth://totp/SRU%20Buddy:staff%40example.org?secret=${secret}&issuer=SRU%20Buddy`;

test("the first setup shows a QR code beside the code box, drawn in the page, with the key as a second way", async ({
  page,
}) => {
  const leaked: string[] = [];
  page.on("request", (r) => {
    if ((r.url() + (r.postData() || "")).includes(secret)) leaked.push(r.url());
  });
  await mockApi(page, {
    [auth + "/mode"]: (r) => r.fulfill({ json: { email: true } }),
    [auth + "/link"]: (r) => r.fulfill({ json: { kind: "invite", secret, uri } }),
  });
  await page.setViewportSize({ width: 1366, height: 680 });
  await page.goto(staff + "?ticket=" + "x".repeat(43));
  await expect(page.getByText("For staff@example.org")).toBeVisible();
  // The rules turn green while typing, and nothing goes on until both are met.
  const next = page.getByRole("button", { name: "Continue" });
  await page.getByLabel("New password", { exact: true }).fill("short");
  await next.click();
  await expect(page.locator(".staff-rules .is-missing")).toHaveCount(2);
  await page.getByLabel("New password", { exact: true }).fill("a long password");
  await page.getByLabel("Confirm password").fill("a long password");
  await expect(page.locator(".staff-rules .is-ok")).toHaveCount(2);
  await page.getByRole("button", { name: "Show passwords" }).click();
  await expect(page.getByLabel("Confirm password")).toHaveAttribute("type", "text");
  await next.click();
  const qr = page.getByRole("img", { name: "QR code for your authenticator app" });
  await expect(qr).toBeVisible();
  // The squares on the page are the QR code of exactly this address, with the white edge a camera needs.
  const expected = encode(uri, { ecc: "M", border: 4 });
  const drawn = (await qr.locator("path").getAttribute("d"))!.match(/M\d+ \d+/g);
  expect(drawn).toEqual(
    expected.data.flatMap((row, y) =>
      row.flatMap((dark, x) => (dark ? [`M${x} ${y}`] : [])),
    ),
  );
  // On a small laptop the QR code, the code box and the button are on screen together.
  const box = (await qr.boundingBox())!;
  expect(box.width).toBeGreaterThanOrEqual(190);
  expect(Math.abs(box.width - box.height)).toBeLessThan(1);
  const code = page.getByLabel("Authenticator code");
  await expect(code).toBeFocused();
  await expect(qr).toBeInViewport({ ratio: 1 });
  await expect(code).toBeInViewport({ ratio: 1 });
  await expect(page.getByRole("button", { name: "Finish setup" })).toBeInViewport({ ratio: 1 });
  await expect(page.locator(".staff-key")).toBeHidden();
  await page.getByText("Can’t scan? Type a key instead").click();
  await expect(page.locator(".staff-key code")).toHaveText(secret);
  await expect(page.locator(".staff-key code")).toBeVisible();
  for (const width of [360, 1024]) {
    await page.setViewportSize({ width, height: 780 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth - innerWidth),
    ).toBeLessThanOrEqual(0);
  }
  expect(leaked).toEqual([]);
});

test("setup problems are explained at the step where they can be fixed", async ({ page }) => {
  const sent: { password: string; code: string }[] = [];
  const answers = [
    { status: 403, json: { detail: "Enter a fresh authenticator code." } },
    { status: 409, json: { detail: "Could not link this account." } },
    { status: 204 },
  ];
  await mockApi(page, {
    [auth + "/mode"]: (r) => r.fulfill({ json: { email: true, remember_days: 3 } }),
    [auth + "/link"]: (r) => r.fulfill({ json: { kind: "invite", secret, uri } }),
    [auth + "/activate"]: (r, body) => {
      sent.push({ password: body.password, code: body.code });
      return r.fulfill(answers[sent.length - 1]);
    },
  });
  await page.goto(staff + "?ticket=" + "x".repeat(43));
  await page.getByLabel("New password", { exact: true }).fill("a long password");
  await page.getByLabel("Confirm password").fill("a long password");
  await page.keyboard.press("Enter");
  const code = page.getByLabel("Authenticator code");
  const finish = page.getByRole("button", { name: "Finish setup" });
  await code.fill("123");
  await finish.click();
  await expect(page.getByRole("alert")).toHaveText("Type the 6 digits that the app shows now.");
  expect(sent).toEqual([]);
  await code.fill("123 456"); // as some apps copy it
  await expect(code).toHaveValue("123456");
  await finish.click();
  await expect(page.getByRole("alert")).toHaveText("Enter a fresh authenticator code.");
  await expect(code).toHaveValue("");
  await code.fill("654321");
  await finish.click();
  // The password was refused, so the page goes back to it.
  await expect(page.getByRole("heading", { name: "Create your password" })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveText("Could not link this account.");
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await code.fill("222333");
  await finish.click();
  await expect(page.getByRole("status")).toContainText("Your account is ready");
  await expect(page.getByLabel("Email address")).toHaveValue("staff@example.org");
  expect(sent.map((s) => s.code)).toEqual(["123456", "654321", "222333"]);
});

test.describe("on a phone", () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 664 } });
  test("setup opens the authenticator app and pastes the code from it", async ({ page, context, browserName }) => {
    test.skip(browserName !== "chromium", "Only Chromium lets a test fill the clipboard");
    await context.grantPermissions(["clipboard-read", "clipboard-write"]);
    const codes: string[] = [];
    await mockApi(page, {
      [auth + "/mode"]: (r) => r.fulfill({ json: { email: true, remember_days: 3 } }),
      [auth + "/link"]: (r) => r.fulfill({ json: { kind: "invite", secret, uri } }),
      [auth + "/activate"]: (r, body) => {
        codes.push(body.code);
        return r.fulfill({ status: 204 });
      },
    });
    await page.goto(staff + "?ticket=" + "x".repeat(43));
    // The blue side is only the top of the page here, with the way back to the chat in it.
    expect((await page.locator(".al-brand").boundingBox())!.height).toBeLessThan(110);
    await expect(page.getByRole("button", { name: "Student chat" })).toBeInViewport({ ratio: 1 });
    // An iPhone zooms the page when a box has smaller text.
    const password = page.getByLabel("New password", { exact: true });
    expect(await password.evaluate((box) => parseFloat(getComputedStyle(box).fontSize))).toBeGreaterThanOrEqual(16);
    await password.fill("a long password");
    await page.getByLabel("Confirm password").fill("a long password");
    await page.getByRole("button", { name: "Continue" }).click();
    // Open the app, enter the code, finish: all on the first screen, and no keyboard over it.
    const open = page.getByRole("link", { name: "Open authenticator app" });
    const code = page.getByLabel("Authenticator code");
    const finish = page.getByRole("button", { name: "Finish setup" });
    await expect(open).toHaveAttribute("href", uri);
    for (const part of [open, code, finish]) await expect(part).toBeInViewport({ ratio: 1 });
    await expect(code).not.toBeFocused();
    // The QR code is for an app on another phone.
    await expect(page.locator(".staff-qr")).toBeHidden();
    await page.getByText("Use the app on another phone").click();
    await expect(page.locator(".staff-qr")).toBeVisible();
    const paste = page.getByRole("button", { name: "Paste code" });
    await page.evaluate(() => navigator.clipboard.writeText("hello"));
    await paste.click();
    await expect(page.getByRole("alert")).toContainText("No code to paste yet");
    await page.evaluate(() => navigator.clipboard.writeText("123 456"));
    await paste.click();
    await expect(code).toHaveValue("123456");
    await expect(page.getByRole("alert")).toHaveCount(0);
    await finish.click();
    await expect(page.getByRole("status")).toContainText("Your account is ready");
    expect(codes).toEqual(["123456"]);
    // The everyday sign-in has the same button.
    await expect(paste).toBeVisible();
    const typed = page.getByLabel("Password", { exact: true });
    await typed.fill("a long password");
    await expect(typed).toHaveAttribute("type", "password");
    await page.getByRole("button", { name: "Show what I typed" }).click();
    await expect(typed).toHaveAttribute("type", "text");
    for (const box of [page.getByLabel("Email address"), typed])
      expect(await box.evaluate((b) => parseFloat(getComputedStyle(b).fontSize))).toBeGreaterThanOrEqual(16);
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth - innerWidth),
    ).toBeLessThanOrEqual(0);
  });
});

test("assigned accounts only see their roster, and a refresh keeps them signed in", async ({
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
  let signedOut = false,
    server: "up" | "down" | "refuses" = "up";
  const calls: string[] = [];
  await mockApi(page, {
    [auth + "/mode"]: (r) => r.fulfill({ json: { email: true } }),
    [auth + "/login"]: (r) =>
      r.fulfill({
        json: {
          ...identity,
          token: session,
          expires: new Date(Date.now() + 4 * 3_600_000).toISOString(),
        },
      }),
    [crm + "/permissions"]: (r) =>
      server === "down"
        ? r.abort()
        : server === "refuses"
          ? r.fulfill({ status: 401, json: { detail: "Session expired." } })
          : r.fulfill({ json: identity }),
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
  // Kept for this tab only, never for the whole browser.
  const kept = () =>
    page.evaluate(() => [
      JSON.stringify({ ...sessionStorage }),
      JSON.stringify({ ...localStorage }),
    ]);
  expect((await kept())[0]).toContain(session);
  expect((await kept())[1]).not.toContain(session);
  // A refresh goes on where it was, also while the connection is lost for a moment.
  for (server of ["up", "down", "up"] as const) {
    await page.reload();
    await expect(nav.getByText("My students", { exact: true })).toBeVisible();
    await expect(page.getByLabel("Email address")).toHaveCount(0);
  }
  await page.setViewportSize({ width: 390, height: 800 });
  const mobile = page.getByRole("navigation", { name: "Mobile navigation" });
  await expect(mobile.getByText("My students")).toBeVisible();
  await expect(mobile.getByText(/More/)).toBeHidden();
  await page.setViewportSize({ width: 1280, height: 800 });
  await nav.getByRole("button", { name: "Sign out" }).click();
  await expect.poll(() => signedOut).toBeTruthy();
  await expect(page.getByLabel("Email address")).toBeVisible();
  expect((await kept())[0]).not.toContain(session);
  await page.reload();
  await expect(page.getByLabel("Email address")).toBeVisible();

  // Signed in again: the server's refusal ends it, and so does a page that was away for more than ten minutes.
  const signIn = async () => {
    await page.getByLabel("Email address").fill("staff@example.org");
    await page.getByLabel("Password", { exact: true }).fill("b".repeat(24));
    await page.getByLabel("Authenticator code").fill("123456");
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await expect(nav.getByText("My students", { exact: true })).toBeVisible();
  };
  await signIn();
  server = "refuses";
  await page.reload();
  await expect(page.getByLabel("Email address")).toBeVisible();
  expect((await kept())[0]).not.toContain(session);
  server = "up";
  await signIn();
  await page.goto("about:blank");
  await page.clock.setFixedTime(Date.now() + 11 * 60_000);
  await page.goto(staff);
  await expect(page.getByLabel("Email address")).toBeVisible();
  expect(calls).toEqual([]);
});

test("the authenticator code is asked once, then this browser is remembered for three days", async ({
  page,
}) => {
  const browser = "crmb_" + "z".repeat(43);
  const identity = {
    actor: "staff",
    role: "Counsellor",
    owner: false,
    permissions: ["assigned"],
  };
  const logins: Record<string, unknown>[] = [];
  let forgotten = false;
  await mockApi(page, {
    [auth + "/mode"]: (r) =>
      r.fulfill({ json: { email: true, remember_days: 3 } }),
    [auth + "/login"]: (r, body) => {
      logins.push(body);
      if (!body.code && (forgotten || body.browser !== browser))
        return r.fulfill({
          status: 428,
          json: { detail: "Enter the 6-digit code from your authenticator app." },
        });
      return r.fulfill({
        json: {
          ...identity,
          token: "crm1_" + "y".repeat(43),
          browser: body.code && body.remember ? browser : null,
          expires: new Date(Date.now() + 4 * 3_600_000).toISOString(),
        },
      });
    },
    [crm + "/permissions"]: (r) =>
      r.fulfill({ json: { ...identity, private: false, cleanup: false } }),
    [crm + "/assigned"]: (r) => r.fulfill({ json: [] }),
    [crm + "/session/logout"]: (r) => r.fulfill({ status: 204 }),
  });
  const code = page.getByLabel("Authenticator code");
  const remember = page.getByRole("checkbox", {
    name: /ask for a code on this browser for 3 days/,
  });
  const submit = async (digits?: string) => {
    await page.getByLabel("Email address").fill("staff@example.org");
    await page.getByLabel("Password", { exact: true }).fill("b".repeat(24));
    if (digits) await code.fill(digits);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
  };
  const aside = page.locator("aside");
  const roster = aside.getByText("My students", { exact: true });
  const signOut = async () => {
    await aside.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByLabel("Email address")).toBeVisible();
  };

  await page.goto(staff);
  await expect(remember).toBeChecked();
  await submit("123456");
  await expect(roster).toBeVisible();
  expect(logins[0]).toMatchObject({ code: "123456", remember: true });

  // The next sign-in needs the password only. The password itself is kept nowhere.
  await signOut();
  await expect(page.getByText(/This browser is remembered/)).toBeVisible();
  await expect(code).toHaveCount(0);
  await submit();
  await expect(roster).toBeVisible();
  expect(logins[1]).toMatchObject({ browser });
  expect(logins[1]).not.toHaveProperty("code");
  expect(
    await page.evaluate(() =>
      JSON.stringify([{ ...localStorage }, { ...sessionStorage }]),
    ),
  ).not.toContain("b".repeat(24));

  // When the server has forgotten this browser, the code field comes back with a plain line.
  await signOut();
  forgotten = true;
  await submit();
  await expect(code).toBeVisible();
  await expect(
    page.getByText("Enter the 6-digit code from your authenticator app."),
  ).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await remember.uncheck();
  await submit("654321");
  await expect(roster).toBeVisible();
  expect(logins.at(-1)).toMatchObject({ code: "654321", remember: false });

  // Unticked: nothing is remembered. After three days the code is asked again as well.
  await signOut();
  await expect(code).toBeVisible();
  forgotten = false;
  await submit("123456");
  await expect(roster).toBeVisible();
  await signOut();
  await expect(page.getByText(/This browser is remembered/)).toBeVisible();
  await expect(code).toHaveCount(0);
  await page.clock.setFixedTime(Date.now() + 3 * 86_400_000 + 1_000);
  await page.reload();
  await expect(code).toBeVisible();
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
  await expect(page).toHaveURL(/tab=access/);
  await page.reload(); // the same tab opens again, still signed in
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
