import { useEffect, useState, type FormEvent } from "react";
import { API_BASE } from "../../services/api";
import type { Permissions } from "../../services/crm";
import { forgetBrowser, rememberBrowser, rememberedBrowser } from "../../utils/staffBrowser";
import AdminLogin from "./AdminLogin";
import "./Staff.css";

type Props = {
  onSuccess: (token: string, identity?: Permissions) => void;
  onBackToChat: () => void;
  initialError?: string | null;
};
type Link = { kind: "invite" | "reset"; secret: string | null };
type Session = {
  token: string;
  browser?: string | null;
  role: string;
  actor: string;
  owner: boolean;
  permissions: string[];
  expires: string;
};

class AuthError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}
const CODE_NEEDED = 428;

async function auth<T>(action: string, data?: unknown): Promise<T> {
  const result = await fetch(API_BASE + "/api/v1/crm-auth/" + action, {
    method: data ? "POST" : "GET",
    body: data ? JSON.stringify(data) : undefined,
    headers: { "Content-Type": "application/json" },
    credentials: "omit",
    cache: "no-store",
    referrerPolicy: "no-referrer",
    redirect: "error",
  });
  if (!result.ok) {
    const info = await result.json().catch(() => ({}));
    throw new AuthError(
      typeof info.detail === "string"
        ? info.detail
        : "Check the fields and try again.",
      result.status,
    );
  }
  return result.status === 204 ? (undefined as T) : result.json();
}

export default function StaffLogin(props: Props) {
  const [first, setFirst] = useState(false);
  const [ticket, setTicket] = useState<string | null>(
    () =>
      new URLSearchParams(location.hash.split("?")[1] || "").get("ticket") ||
      "",
  );
  const [stage, setStage] = useState<
    "checking" | "legacy" | "login" | "request" | "activate" | "unavailable"
  >("checking");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [code, setCode] = useState("");
  // Days this server remembers a browser. 0 while the server does not offer it: the code is then always asked.
  const [days, setDays] = useState(0);
  const [known, setKnown] = useState(() => !!rememberedBrowser());
  const [remember, setRemember] = useState(true);
  const [link, setLink] = useState<Link>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    if (ticket === null) return;
    let active = true;
    if (ticket)
      history.replaceState(
        null,
        "",
        location.pathname + location.hash.split("?")[0],
      );
    if (window.top !== window.self) return;
    const start = async () => {
      try {
        if (ticket) {
          const result = await auth<Link>("link", { token: ticket });
          if (active) {
            setLink(result);
            setStage("activate");
          }
        } else {
          const mode = await auth<{ email: boolean; remember_days?: number }>(
            "mode",
          );
          if (active) {
            setDays(mode.remember_days || 0);
            setStage(mode.email ? "login" : "legacy");
          }
        }
      } catch (e) {
        if (active) {
          setError((e as Error).message);
          setStage(ticket ? "request" : "unavailable");
        }
      }
    };
    void start();
    return () => {
      active = false;
    };
  }, [ticket]);
  if (window.top !== window.self)
    return <main>Open the staff portal in its own tab to sign in.</main>;
  if (stage === "legacy") return <AdminLogin {...props} />;
  const request = stage === "request",
    setup = stage === "activate",
    checking = stage === "checking",
    unavailable = stage === "unavailable",
    skipCode = !setup && days > 0 && known;
  const switchMode = (setupRequest = false) => {
    setFirst(setupRequest);
    setStage(request ? "login" : "request");
    setTicket(null);
    setLink(undefined);
    setError("");
    setNotice("");
    setPassword("");
    setAgain("");
    setCode("");
  };
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (unavailable) {
      location.reload();
      return;
    }
    setError("");
    setNotice("");
    setBusy(true);
    try {
      if (request) {
        await auth("request", { email: email.trim() });
        setNotice(
          "If your address has access, a secure link will arrive by email. Check your spam folder too.",
        );
      } else if (setup) {
        if (password !== again) throw new Error("The passwords must match.");
        await auth("activate", { token: ticket, password, code });
        setTicket(null);
        setLink(undefined);
        setPassword("");
        setAgain("");
        setStage("login");
        setNotice(
          "Password saved. Wait for the next authenticator code, then sign in.",
        );
      } else {
        const info = await auth<Session>("login", {
          email: email.trim(),
          password,
          ...(skipCode ? {} : { code }),
          ...(days > 0 ? { browser: rememberedBrowser(), remember } : {}),
        });
        if (info.browser) rememberBrowser(info.browser, days);
        else if (!skipCode) forgetBrowser();
        props.onSuccess(info.token, {
          actor: info.actor,
          role: info.role,
          owner: info.owner,
          permissions: info.permissions,
          expires: info.expires,
          private: false,
          cleanup: false,
        });
      }
    } catch (e) {
      if (e instanceof AuthError && e.status === CODE_NEEDED) {
        setKnown(false);
        setNotice(e.message);
      } else setError((e as Error).message);
    } finally {
      setBusy(false);
      setCode("");
    }
  }
  return (
    <div className="al-page staff-login">
      <aside className="al-brand">
        <div className="al-brand-top">
          <img className="al-logo" src="/sru-logo.png" alt="" />
          <span className="al-brand-name">SRU Buddy</span>
        </div>
        <div className="al-brand-body">
          <div className="staff-eyebrow">ADMISSIONS CRM</div>
          <h1 className="al-brand-title">Staff workspace</h1>
          <p className="al-brand-text">
            Follow each student’s enquiry, coordinate callbacks and review
            today’s admissions activity.
          </p>
        </div>
        <p className="al-brand-foot">SR University · Staff access only</p>
      </aside>
      <main className="al-main">
        <button type="button" className="al-back" onClick={props.onBackToChat}>
          ← Student chat
        </button>
        <form className="al-card staff-form" onSubmit={submit}>
          <div className="staff-eyebrow">SRU BUDDY · SECURE ACCESS</div>
          <h2 className="al-title">
            {checking
              ? "Connecting…"
              : unavailable
                ? "Sign-in unavailable"
                : request
                  ? first
                    ? "First sign-in"
                    : "Forgot password?"
                  : setup
                    ? link?.secret
                      ? "Activate your account"
                      : "Reset your password"
                    : "Staff sign-in"}
          </h2>
          {request ? (
            <p>
              {first
                ? "Enter your invited staff email to get a personal setup link. It expires in 24 hours."
                : "Enter your staff email for a secure reset link. It expires in 15 minutes. Keep your authenticator app nearby."}
            </p>
          ) : setup ? (
            <p>
              Choose a password with at least 12 characters. If you already use
              Supabase Auth here, enter your existing password for your first
              activation.
            </p>
          ) : (
            !checking &&
            !unavailable && (
              <p>
                {skipCode
                  ? "Use your staff email and password. This browser is remembered, so no code is needed."
                  : "Use your staff email and authenticator app."}
              </p>
            )
          )}
          {!setup && !checking && !unavailable && (
            <label>
              Email address
              <input
                type="email"
                required
                maxLength={254}
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
          )}
          {setup && link?.secret && (
            <div className="staff-inset">
              <b>Set up your authenticator</b>
              <p>
                Add a time-based account in your authenticator app. Enter this
                private setup key and keep it secure.
              </p>
              <code>{link.secret}</code>
            </div>
          )}
          {!request && !checking && !unavailable && (
            <>
              <label>
                {setup ? "New password" : "Password"}
                <input
                  required
                  type="password"
                  autoComplete={setup ? "new-password" : "current-password"}
                  minLength={setup ? 12 : 1}
                  maxLength={128}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </label>
              {setup && (
                <label>
                  Confirm password
                  <input
                    required
                    type="password"
                    autoComplete="new-password"
                    value={again}
                    onChange={(e) => setAgain(e.target.value)}
                  />
                </label>
              )}
              {!skipCode && (
                <label>
                  Authenticator code
                  <input
                    required
                    pattern="[0-9]{6}"
                    inputMode="numeric"
                    maxLength={6}
                    autoComplete="one-time-code"
                    placeholder="6 digits"
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                  />
                </label>
              )}
              {!setup && !skipCode && days > 0 && (
                <label className="staff-check">
                  <input
                    type="checkbox"
                    checked={remember}
                    onChange={(e) => setRemember(e.target.checked)}
                  />
                  <span>
                    Don’t ask for a code on this browser for {days} days
                    <small>Untick this on a shared computer.</small>
                  </span>
                </label>
              )}
            </>
          )}
          {error && (
            <div className="al-error" role="alert">
              {error}
            </div>
          )}
          {notice && (
            <p className="staff-inset" role="status">
              {notice}
            </p>
          )}
          {!checking && (
            <button className="al-submit" disabled={busy}>
              {busy
                ? "Please wait…"
                : unavailable
                  ? "Try again"
                  : request
                    ? first
                      ? "Email setup link"
                      : "Email reset link"
                    : setup
                      ? "Save password"
                      : "Sign in"}
            </button>
          )}
          {!checking &&
            !unavailable &&
            (request || setup ? (
              <button
                type="button"
                className="staff-link"
                onClick={() => switchMode(!!link?.secret)}
                disabled={busy}
              >
                {request ? "Back to sign in" : "Request another link"}
              </button>
            ) : (
              <div className="staff-recovery">
                <button
                  type="button"
                  className="staff-link"
                  onClick={() => switchMode(true)}
                  disabled={busy}
                >
                  First sign-in
                </button>
                <button
                  type="button"
                  className="staff-link"
                  onClick={() => switchMode()}
                  disabled={busy}
                >
                  Forgot password?
                </button>
              </div>
            ))}
        </form>
      </main>
    </div>
  );
}
