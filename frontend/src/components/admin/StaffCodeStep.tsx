import { useEffect, useRef, useState, type FormEvent } from "react";
import StaffCode from "./StaffCode";

type Props = {
  email: string;
  /** Days this browser can be remembered. */
  days: number;
  /** Rejects with the line to show. */
  onCode: (code: string, remember: boolean) => Promise<void>;
  onBack: () => void;
};

/** Second step of the sign-in: the code. The password was right, so a problem here is always about the code. */
export default function StaffCodeStep({ email, days, onCode, onBack }: Props) {
  const [code, setCode] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => box.current?.focus(), []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    if (code.length !== 6) {
      setError("Type the 6 digits that the app shows now.");
      box.current?.focus();
      return;
    }
    setBusy(true);
    setError("");
    try {
      await onCode(code, remember);
    } catch (e) {
      setBusy(false);
      setCode("");
      setError((e as Error).message);
      box.current?.focus();
    }
  }

  return (
    <form className="al-card staff-form" noValidate onSubmit={submit}>
      <div className="staff-heading">
        <h2 className="al-title">Enter your code</h2>
        <p>
          Open your authenticator app and find <b>SRU Buddy</b> for <b>{email}</b>.
        </p>
      </div>
      <StaffCode box={box} value={code} onChange={setCode} onProblem={setError} />
      {error && (
        <div className="al-error" role="alert">
          {error}
        </div>
      )}
      <label className="staff-check">
        <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
        <span>
          Don’t ask for a code on this browser for {days} days
          <small>Untick this on a shared computer.</small>
        </span>
      </label>
      <button className="al-submit" disabled={busy}>
        {busy ? "Please wait…" : "Sign in"}
      </button>
      <details>
        <summary>Code not accepted?</summary>
        <ul className="staff-steps">
          <li>Two SRU Buddy entries in the app? Use the one that you added last.</li>
          <li>Just signed in on another device? Wait for the next code. Each one works once.</li>
          <li>Set the date and time of the phone with the app to automatic.</li>
        </ul>
      </details>
      <div className="staff-recovery">
        <button type="button" className="staff-link" onClick={onBack} disabled={busy}>
          ← Use another account
        </button>
      </div>
    </form>
  );
}
