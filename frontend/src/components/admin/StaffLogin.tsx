import { useEffect, useState, type FormEvent } from "react";
import { API_BASE } from "../../services/api";
import type { Permissions } from "../../services/crm";
import { forgetBrowser, rememberBrowser, rememberedBrowser } from "../../utils/staffBrowser";
import { dropTicket, keepTicket, pendingTicket, type Pending } from "../../utils/staffTicket";
import AdminLogin from "./AdminLogin";
import StaffBrand from "./StaffBrand";
import StaffSetup from "./StaffSetup";
import StaffCode from "./StaffCode";
import StaffCodeStep from "./StaffCodeStep";
import "./Staff.css";

type Props = {
  onSuccess: (token: string, identity?: Permissions) => void;
  onBackToChat: () => void;
  initialError?: string | null;
};
type Link = {
  kind: "invite" | "reset";
  secret: string | null;
  uri?: string | null;
};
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
  /** The password was right and only the code is missing. */
  ticket?: string;
  constructor(message: string, status: number, ticket?: string) {
    super(message);
    this.status = status;
    this.ticket = ticket;
  }
}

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
      info.ticket,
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
  const [shown, setShown] = useState(false);
  const [again, setAgain] = useState("");
  const [code, setCode] = useState("");
  const [days, setDays] = useState(0);
  // Set between the password and the code, also after a refresh.
  const [pending, setPending] = useState<Pending | null>(() => (ticket ? null : pendingTicket()));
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
    unavailable = stage === "unavailable";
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
  async function activate(newPassword: string, newCode: string) {
    await auth("activate", {
      token: ticket,
      password: newPassword,
      code: newCode,
    });
    setTicket(null);
    setLink(undefined);
    setPassword("");
    setAgain("");
    setStage("login");
  }
  function backToPassword(message = "") {
    dropTicket();
    setPending(null);
    setError(message);
  }
  function signedIn(info: Session) {
    dropTicket();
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
  async function sendCode({ email, ticket }: Pending, digits: string, remember: boolean) {
    try {
      const info = await auth<Session>("code", {
        ticket,
        code: digits,
        remember,
        browser: await rememberedBrowser(email),
      });
      if (info.browser) await rememberBrowser(email, info.browser, days);
      else await forgetBrowser(email);
      signedIn(info);
    } catch (e) {
      if ((e as AuthError).status !== 401) throw e;
      setEmail(email);
      backToPassword((e as Error).message);
    }
  }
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
        await activate(password, code);
        setNotice(
          "Password saved. Wait for the next authenticator code, then sign in.",
        );
      } else {
        const account = email.trim();
        signedIn(
          await auth<Session>("login", { email: account, password, browser: await rememberedBrowser(account) }),
        );
      }
    } catch (e) {
      const { message, ticket: next } = e as AuthError;
      if (next) {
        const step = { email: email.trim(), ticket: next };
        keepTicket(step);
        setPending(step);
        setPassword("");
      } else setError(message);
    } finally {
      setBusy(false);
      setCode("");
    }
  }
  return (
    <div className="al-page staff-login">
      <StaffBrand setup={setup && !!link?.secret} />
      <main className="al-main">
        <button type="button" className="al-back" onClick={props.onBackToChat}>
          ← Student chat
        </button>
        {setup && link?.secret ? (
          <StaffSetup
            secret={link.secret}
            uri={link.uri}
            onNewLink={() => switchMode(true)}
            onFinish={async (newPassword, newCode, account) => {
              await activate(newPassword, newCode);
              setEmail(account);
              setNotice(
                "Your account is ready. Wait until the app shows a new code, then sign in.",
              );
            }}
          />
        ) : pending && stage === "login" ? (
          <StaffCodeStep
            email={pending.email}
            days={days}
            onCode={(digits, remember) => sendCode(pending, digits, remember)}
            onBack={() => backToPassword()}
          />
        ) : (
        <form className="al-card staff-form" onSubmit={submit}>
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
                    ? "Reset your password"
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
              Choose a new password with at least 12 characters, then enter a
              code from your authenticator app.
            </p>
          ) : (
            !checking &&
            !unavailable && (
              <p>Use your staff email and password.</p>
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
                autoCapitalize="none"
                spellCheck={false}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </label>
          )}
          {!request && !checking && !unavailable && (
            <>
              <div className="staff-field">
                <label htmlFor="staff-password">{setup ? "New password" : "Password"}</label>
                <span className="staff-reveal">
                  <input
                    id="staff-password"
                    required
                    type={shown ? "text" : "password"}
                    autoComplete={setup ? "new-password" : "current-password"}
                    autoCapitalize="none"
                    spellCheck={false}
                    minLength={setup ? 12 : 1}
                    maxLength={128}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                  <button type="button" onClick={() => setShown(!shown)}>
                    {shown ? "Hide" : "Show"}
                    <span className="staff-sr"> what I typed</span>
                  </button>
                </span>
              </div>
              {setup && (
                <label>
                  Confirm password
                  <input
                    required
                    type={shown ? "text" : "password"}
                    autoComplete="new-password"
                    value={again}
                    onChange={(e) => setAgain(e.target.value)}
                  />
                </label>
              )}
              {setup && (
                <StaffCode value={code} onChange={setCode} onProblem={setError} />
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
                onClick={() => switchMode()}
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
        )}
      </main>
    </div>
  );
}
