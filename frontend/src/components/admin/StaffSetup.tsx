import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { encode } from "uqr";
import { onPhone } from "../../utils/staffCode";
import StaffCode from "./StaffCode";

const SHORTEST = 12;
const MOST_BYTES = 72; // the server's limit

/** Drawn in the page: the private key never goes to a QR code website. */
function QrCode({ value }: { value: string }) {
  const { size, path } = useMemo(() => {
    const code = encode(value, { ecc: "M", border: 4 });
    const path = code.data
      .flatMap((row, y) => row.map((dark, x) => (dark ? `M${x} ${y}h1v1h-1z` : "")))
      .join("");
    return { size: code.size, path };
  }, [value]);
  return (
    <svg
      className="staff-qr"
      role="img"
      aria-label="QR code for your authenticator app"
      viewBox={`0 0 ${size} ${size}`}
      shapeRendering="crispEdges"
    >
      <rect width={size} height={size} fill="#fff" />
      <path d={path} fill="#000" />
    </svg>
  );
}

/** The staff email in "otpauth://totp/SRU%20Buddy:name%40example.org?secret=…". */
function account(uri?: string | null) {
  try {
    const name = decodeURIComponent((uri || "").split("?")[0]).split(":").pop() || "";
    return name.includes("@") ? name : "";
  } catch {
    return "";
  }
}

const STORES = {
  Android: "https://play.google.com/store/apps/details?id=com.google.android.apps.authenticator2",
  iPhone: "https://apps.apple.com/app/google-authenticator/id388497605",
};
/** Only the store of the phone in the hand; both on a computer. */
const stores = () => {
  const phone = /android/i.test(navigator.userAgent)
    ? "Android"
    : /iphone|ipad|ipod/i.test(navigator.userAgent)
      ? "iPhone"
      : null;
  return Object.entries(STORES).filter(([name]) => !phone || name === phone);
};
type Props = {
  secret: string;
  uri?: string | null;
  /** Rejects with the server's message; `status` 409 means the password was refused. */
  onFinish: (password: string, code: string, email: string) => Promise<void>;
  onNewLink: () => void;
};

/** First setup of a staff account: a password, then the authenticator app with the code right beside the QR code. */
export default function StaffSetup({ secret, uri, onFinish, onNewLink }: Props) {
  const [step, setStep] = useState<1 | 2>(1);
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [show, setShow] = useState(false);
  const [tried, setTried] = useState(false);
  const [code, setCode] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const title = useRef<HTMLHeadingElement>(null);
  const passwordBox = useRef<HTMLInputElement>(null);
  const codeBox = useRef<HTMLInputElement>(null);
  const opened = useRef(false);
  const email = account(uri);
  // A phone cannot scan its own screen: there the page opens the app, and the QR code is only for another device.
  const [phone] = useState(onPhone);
  const rules = [
    { text: `At least ${SHORTEST} characters`, ok: password.length >= SHORTEST },
    { text: "Both passwords are the same", ok: !!password && password === again },
    ...(new TextEncoder().encode(password).length > MOST_BYTES
      ? [{ text: `Shorter than ${MOST_BYTES + 1} characters`, ok: false }]
      : []),
  ];

  useEffect(() => {
    if (!opened.current) {
      opened.current = true;
      return;
    }
    // At a computer the next thing is typing. On a phone the keyboard would cover the button for the app.
    const box = step === 2 ? codeBox.current : passwordBox.current;
    if (matchMedia("(pointer: fine)").matches) box?.focus();
    else title.current?.focus();
    title.current?.scrollIntoView({ block: "nearest" });
  }, [step]);

  const go = (next: 1 | 2) => {
    setError("");
    setCode("");
    setStep(next);
  };
  const copy = () =>
    navigator.clipboard
      ?.writeText(secret)
      .then(() => setCopied(true))
      .catch(() => undefined);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (step === 1) {
      setTried(true);
      if (rules.every((rule) => rule.ok)) go(2);
      else passwordBox.current?.focus();
      return;
    }
    if (code.length !== 6) {
      setError("Type the 6 digits that the app shows now.");
      codeBox.current?.focus();
      return;
    }
    setBusy(true);
    setError("");
    try {
      await onFinish(password, code, email);
    } catch (e) {
      setBusy(false);
      setCode("");
      if ((e as { status?: number }).status === 409) setStep(1);
      setError((e as Error).message);
      codeBox.current?.focus();
    }
  }

  const problem = error && (
    <div className="al-error" role="alert">
      {error}
    </div>
  );
  const getApp = (
    <p>
      No app yet? Get Google Authenticator for{" "}
      {stores().map(([name, href], i) => (
        <span key={name}>
          {i > 0 && " or "}
          <a href={href} target="_blank" rel="noreferrer">
            {name}
          </a>
        </span>
      ))}
      .
    </p>
  );
  return (
    <form
      className={`al-card staff-form staff-setup${step === 2 && !phone ? " is-wide" : ""}`}
      onSubmit={submit}
      noValidate
    >
      <ol className="staff-progress" aria-label="Setup steps">
        {["Password", "Authenticator app"].map((name, i) => (
          <li
            key={name}
            className={step > i + 1 ? "is-done" : undefined}
            aria-current={step === i + 1 ? "step" : undefined}
          >
            <span aria-hidden="true">{step > i + 1 ? "✓" : i + 1}</span>
            {name}
          </li>
        ))}
      </ol>
      <div className="staff-heading">
        <h2 className="al-title" ref={title} tabIndex={-1}>
          {step === 1 ? "Create your password" : "Connect your authenticator"}
        </h2>
        {email && (
          <p>
            For <b>{email}</b>
          </p>
        )}
      </div>
      {step === 1 ? (
        <>
          <input type="text" autoComplete="username" value={email} readOnly hidden />
          <div className="staff-field">
            <label htmlFor="staff-new-password">New password</label>
            <span className="staff-reveal">
              <input
                id="staff-new-password"
                ref={passwordBox}
                type={show ? "text" : "password"}
                autoComplete="new-password"
                maxLength={128}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button
                type="button"
                aria-label={show ? "Hide passwords" : "Show passwords"}
                onClick={() => setShow(!show)}
              >
                {show ? "Hide" : "Show"}
              </button>
            </span>
          </div>
          <label>
            Confirm password
            <input
              type={show ? "text" : "password"}
              autoComplete="new-password"
              maxLength={128}
              value={again}
              onChange={(e) => setAgain(e.target.value)}
            />
          </label>
          <ul className="staff-rules">
            {rules.map(({ text, ok }) => (
              <li key={text} className={ok ? "is-ok" : tried ? "is-missing" : undefined}>
                <span aria-hidden="true">{ok ? "✓" : "•"}</span>
                {text}
                <span className="staff-sr">{ok ? " (done)" : " (not yet)"}</span>
              </li>
            ))}
          </ul>
          <p>Did this email have a staff password before? Use that same password.</p>
          {problem}
          <button className="al-submit">Continue</button>
        </>
      ) : (
        <div className={uri && !phone ? "staff-connect" : "staff-form"}>
          {uri && !phone && (
            <div className="staff-scan">
              <QrCode value={uri} />
              <small>Keep this QR code private</small>
            </div>
          )}
          <div className="staff-form">
            {uri && phone ? (
              <ol className="staff-steps">
                <li>
                  Add SRU Buddy to your app.
                  <a className="al-submit staff-otp" href={uri}>
                    Open authenticator app
                  </a>
                  {getApp}
                </li>
                <li>Copy the 6 digits, then come back here.</li>
              </ol>
            ) : uri ? (
              <ol className="staff-steps">
                <li>Open Google Authenticator or Microsoft Authenticator on your phone.</li>
                <li>
                  Tap <b>+</b> and scan the QR code.
                </li>
                <li>Type the 6 digits that the app shows.</li>
              </ol>
            ) : (
              <p>Add this key in your authenticator app, then type the 6 digits that it shows.</p>
            )}
            <StaffCode box={codeBox} value={code} onChange={setCode} onProblem={setError} />
            {problem}
            <button className="al-submit" disabled={busy}>
              {busy ? "Please wait…" : "Finish setup"}
            </button>
            <div>
              {uri && phone && (
                <details>
                  <summary>Use the app on another phone</summary>
                  <div className="staff-scan">
                    <QrCode value={uri} />
                    <small>Scan it with that phone. Keep it private.</small>
                  </div>
                </details>
              )}
              <details open={!uri}>
                <summary>{!uri ? "Setup key" : phone ? "Type a key instead" : "Can’t scan? Type a key instead"}</summary>
                <p>
                  In the app, choose <b>Enter a setup key</b> and keep it time-based.
                </p>
                <div className="staff-key">
                  <code>
                    {(secret.match(/.{1,4}/g) || []).map((part, i) => (
                      <span key={i}>{part}</span>
                    ))}
                  </code>
                  <button type="button" className="staff-link" onClick={copy}>
                    {copied ? "Copied" : "Copy key"}
                  </button>
                </div>
              </details>
            </div>
            {!(uri && phone) && getApp}
          </div>
        </div>
      )}
      <div className="staff-recovery">
        {step === 2 && (
          <button type="button" className="staff-link" onClick={() => go(1)} disabled={busy}>
            ← Change password
          </button>
        )}
        <button type="button" className="staff-link" onClick={onNewLink} disabled={busy}>
          Request another link
        </button>
      </div>
    </form>
  );
}
