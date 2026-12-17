/**
 * Online application PREVIEW (frontend only, sample data; src/config/applicationPreview.ts, docs/97).
 *
 * One dialog: the SRU Buddy offer (50% off the application registration fee), then four short steps
 * (programme, your details, verify mobile, pay) and a confirmation. Every step is a sample: nothing is sent to the
 * server, the CRM or a payment gateway, and each screen says so. Progress is kept for this browser tab, so closing
 * the dialog and tapping "Preview application" again continues where the student left off.
 */
import { useEffect, useId, useMemo, useRef, useState } from "react";
import bundledFeeConfig from "../../data/feeConfig.json";
import { HOME_STATE_NAMES } from "../../data/homeStates";
import { DISTRICT_SUGGESTIONS } from "../../data/districts";
import { cleanPhone, readStudentDetails } from "../../utils/studentProfile";
import {
  APPLICATION_PREVIEW,
  dismissOffer,
  inr,
  loadPreviewApplication,
  previewFee,
  programmeFromFeeCard,
  savePreviewApplication,
  type PreviewApplication,
  type PreviewStep,
} from "../../config/applicationPreview";
import "./ApplicationPreview.css";

interface Programme {
  id: string;
  name: string;
  level?: string;
}

const PROGRAMMES: Programme[] = ((bundledFeeConfig as any).programs || []).map((p: any) => ({
  id: String(p.id),
  name: String(p.name),
  level: p.level,
}));

const STEPS: { key: PreviewStep; label: string }[] = [
  { key: "programme", label: "Programme" },
  { key: "details", label: "Details" },
  { key: "verify", label: "Verify" },
  { key: "pay", label: "Pay" },
];

const LEVEL_LABEL: Record<string, string> = { ug: "Undergraduate", pg: "Postgraduate" };

function matchProgramme(name: string): Programme | undefined {
  const n = name.toLowerCase().replace(/\s+/g, " ").trim();
  if (!n) return undefined;
  return (
    PROGRAMMES.find((p) => p.name.toLowerCase() === n) ||
    PROGRAMMES.find((p) => n.startsWith(p.name.toLowerCase()) || p.name.toLowerCase().startsWith(n))
  );
}

function freshApplication(card: any): PreviewApplication {
  const fromCard = programmeFromFeeCard(card);
  const known = matchProgramme(fromCard);
  const me = readStudentDetails();
  const words = (me?.name || "").trim().split(/\s+/).filter(Boolean);
  return {
    step: "offer",
    programmeId: known?.id,
    programmeName: known?.name || fromCard,
    level: known?.level,
    // a first guess the student checks: never sent anywhere as a fact
    firstName: words.length > 1 ? words.slice(0, -1).join(" ") : words[0] || "",
    lastName: words.length > 1 ? words[words.length - 1] : "",
    mobile: cleanPhone(me?.phone || "") || "",
    email: "",
    state: "",
    district: "",
    consent: false,
    updates: false,
  };
}

const NAME_RE = /^[\p{L}][\p{L} .'-]{0,49}$/u;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

type Errors = Partial<Record<"firstName" | "lastName" | "mobile" | "email" | "state" | "district" | "consent", string>>;

function validate(a: PreviewApplication): Errors {
  const e: Errors = {};
  if (!NAME_RE.test(a.firstName.trim())) e.firstName = "Enter your first name.";
  const last = a.lastName.trim();
  if (last !== "." && !NAME_RE.test(last)) e.lastName = "Enter your last name, or a dot (.) if you have none.";
  if (!cleanPhone(a.mobile)) e.mobile = "Enter a 10-digit Indian mobile number.";
  if (!EMAIL_RE.test(a.email.trim())) e.email = "Enter a valid e-mail address.";
  if (!a.state) e.state = "Choose your state.";
  if (a.district.trim().length < 2) e.district = "Enter your district.";
  if (!a.consent) e.consent = "Please confirm to continue.";
  return e;
}

function maskMobile(m: string): string {
  const d = cleanPhone(m) || m;
  return d.length === 10 ? `+91 ${d.slice(0, 2)}••• ••${d.slice(-3)}` : d;
}

function sampleApplicationNo(): string {
  const n = Math.floor(100000 + Math.random() * 900000);
  return `SRU-PRV-27-${n}`;
}

interface Props {
  /** the latest fee card: the programme comes from it */
  feeCard: any;
  /** "popup": opened by itself after the fee card (always the offer); "button": the student tapped Register */
  from: "popup" | "button";
  onClose: () => void;
  /** the sample application reached its confirmation (the button under the fee card changes) */
  onCompleted?: () => void;
}

export default function ApplicationPreview({ feeCard, from, onClose, onCompleted }: Props) {
  const uid = useId();
  const headingRef = useRef<HTMLHeadingElement>(null);
  const [app, setApp] = useState<PreviewApplication>(() => {
    const saved = loadPreviewApplication();
    if (saved && (saved.step === "done" || from === "button")) return saved;
    const fresh = freshApplication(feeCard);
    // a new fee card: the offer is for its programme; details typed earlier are kept
    return saved ? { ...saved, programmeId: fresh.programmeId, programmeName: fresh.programmeName || saved.programmeName,
      level: fresh.level, step: "offer" } : fresh;
  });
  const [errors, setErrors] = useState<Errors>({});
  const [changing, setChanging] = useState(false);
  const [otp, setOtp] = useState("");
  const [otpError, setOtpError] = useState("");
  const [resendIn, setResendIn] = useState(0);
  const [paying, setPaying] = useState(false);

  const fee = previewFee();
  const saving = APPLICATION_PREVIEW.originalFee - fee;
  const stepIndex = STEPS.findIndex((s) => s.key === app.step);

  // keep progress for this tab; focus the new step's heading (screen readers hear it, keyboards start there)
  useEffect(() => {
    savePreviewApplication(app);
  }, [app]);
  useEffect(() => {
    headingRef.current?.focus();
  }, [app.step]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app.step]);
  useEffect(() => {
    if (resendIn <= 0) return;
    const t = window.setTimeout(() => setResendIn((s) => s - 1), 1000);
    return () => window.clearTimeout(t);
  }, [resendIn]);

  const update = (patch: Partial<PreviewApplication>) => {
    setApp((a) => ({ ...a, ...patch }));
    // a corrected field loses its error at once (the others keep theirs until the next Confirm)
    setErrors((e) => {
      const keys = Object.keys(patch).filter((k) => k in e);
      if (!keys.length) return e;
      const next = { ...e };
      for (const k of keys) delete next[k as keyof Errors];
      return next;
    });
  };
  const go = (step: PreviewStep) => update({ step });

  function close() {
    if (app.step === "offer") dismissOffer();
    onClose();
  }

  const districts = useMemo(() => DISTRICT_SUGGESTIONS[app.state] || [], [app.state]);
  const levelLabel = app.level ? LEVEL_LABEL[app.level] : "";

  const submitDetails = (e: React.FormEvent) => {
    e.preventDefault();
    const found = validate(app);
    setErrors(found);
    if (Object.keys(found).length) {
      const first = Object.keys(found)[0];
      document.getElementById(`${uid}-${first}`)?.focus();
      return;
    }
    update({ mobile: cleanPhone(app.mobile) || app.mobile, step: "verify" });
    setOtp("");
    setOtpError("");
    setResendIn(30);
  };

  const verify = (e: React.FormEvent) => {
    e.preventDefault();
    if (otp.trim() !== APPLICATION_PREVIEW.sampleOtp) {
      setOtpError(`That code doesn't match. In this preview the code is ${APPLICATION_PREVIEW.sampleOtp}.`);
      return;
    }
    go("pay");
  };

  const pay = () => {
    setPaying(true);
    window.setTimeout(() => {
      setPaying(false);
      update({ step: "done", applicationNo: app.applicationNo || sampleApplicationNo() });
      onCompleted?.();
    }, 1400);
  };

  const field = (key: keyof Errors) => ({
    id: `${uid}-${key}`,
    "aria-invalid": errors[key] ? true : undefined,
    "aria-describedby": errors[key] ? `${uid}-${key}-err` : undefined,
  });
  const fieldError = (key: keyof Errors) =>
    errors[key] ? <span className="ap-error" id={`${uid}-${key}-err`}>{errors[key]}</span> : null;

  return (
    <div className="ap-backdrop" onClick={close}>
      <div
        className={`ap-dialog ap-step-${app.step}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${uid}-title`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="ap-top">
          <span className="ap-preview-chip">Preview</span>
          {stepIndex >= 0 && (
            <span className="ap-step-count" aria-hidden="true">Step {stepIndex + 1} of {STEPS.length}</span>
          )}
          <button type="button" className="ap-close" onClick={close} aria-label="Close">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>

        {stepIndex >= 0 && (
          <ol className="ap-progress" aria-label={`Step ${stepIndex + 1} of ${STEPS.length}: ${STEPS[stepIndex].label}`}>
            {STEPS.map((s, i) => (
              <li key={s.key} className={i < stepIndex ? "is-done" : i === stepIndex ? "is-current" : ""}>
                <span>{s.label}</span>
              </li>
            ))}
          </ol>
        )}

        {app.step === "offer" && (
          <div className="ap-body ap-offer">
            <p className="ap-eyebrow">SRU Buddy exclusive</p>
            <h2 id={`${uid}-title`} ref={headingRef} tabIndex={-1} className="ap-offer-headline">
              {APPLICATION_PREVIEW.discountPercent}% off
              <span>your application registration fee</span>
            </h2>
            <div className="ap-price">
              <div className="ap-price-row">
                <span>Registration fee</span>
                <s aria-label={`was ${inr(APPLICATION_PREVIEW.originalFee)}`}>{inr(APPLICATION_PREVIEW.originalFee)}</s>
              </div>
              <div className="ap-price-row ap-price-now">
                <span>Your fee</span>
                <strong>{inr(fee)}</strong>
              </div>
            </div>
            <p className="ap-save">Save {inr(saving)} when you register through SRU Buddy.</p>
            {app.programmeName && (
              <p className="ap-for">
                For <strong>{app.programmeName}</strong> · <span className="ap-nowrap">{APPLICATION_PREVIEW.academicYear}</span>
              </p>
            )}
            <div className="ap-actions">
              <button type="button" className="ap-btn ap-primary" onClick={() => go("programme")}>Start application</button>
              <button type="button" className="ap-btn ap-text" onClick={close}>Not now</button>
            </div>
          </div>
        )}

        {app.step === "programme" && (
          <div className="ap-body">
            <h2 id={`${uid}-title`} ref={headingRef} tabIndex={-1} className="ap-title">Your selected programme</h2>
            {!changing ? (
              <>
                <div className="ap-programme">
                  <strong>{app.programmeName || "No programme chosen yet"}</strong>
                  <span>{[levelLabel, `Academic year ${APPLICATION_PREVIEW.academicYear}`].filter(Boolean).join(" · ")}</span>
                </div>
                <p className="ap-lead">Would you like to continue your application for this programme?</p>
                <div className="ap-actions">
                  <button type="button" className="ap-btn ap-primary" disabled={!app.programmeName}
                    onClick={() => go("details")}>Yes, continue</button>
                  <button type="button" className="ap-btn ap-secondary" onClick={() => setChanging(true)}>Change programme</button>
                </div>
              </>
            ) : (
              <div className="ap-field">
                <label htmlFor={`${uid}-programme`}>Choose your programme</label>
                <select id={`${uid}-programme`} value={app.programmeId || ""}
                  onChange={(e) => {
                    const p = PROGRAMMES.find((x) => x.id === e.target.value);
                    if (p) update({ programmeId: p.id, programmeName: p.name, level: p.level });
                  }}>
                  <option value="" disabled>Select a programme</option>
                  {["ug", "pg"].map((lvl) => (
                    <optgroup key={lvl} label={LEVEL_LABEL[lvl]}>
                      {PROGRAMMES.filter((p) => p.level === lvl).map((p) => (
                        <option key={p.id} value={p.id}>{p.name}</option>
                      ))}
                    </optgroup>
                  ))}
                </select>
                <p className="ap-hint">Your fee estimate in the chat was for the earlier programme; ask SRU Buddy for the new one any time.</p>
                <div className="ap-actions">
                  <button type="button" className="ap-btn ap-primary" disabled={!app.programmeId}
                    onClick={() => setChanging(false)}>Use this programme</button>
                </div>
              </div>
            )}
          </div>
        )}

        {app.step === "details" && (
          <form className="ap-body" onSubmit={submitDetails} noValidate>
            <h2 id={`${uid}-title`} ref={headingRef} tabIndex={-1} className="ap-title">Your application details</h2>
            <p className="ap-lead">I've filled in what you've already shared with me. Please check it and complete anything missing.</p>
            <div className="ap-grid">
              <div className="ap-field">
                <label htmlFor={`${uid}-firstName`}>First name</label>
                <input {...field("firstName")} autoComplete="given-name" value={app.firstName} maxLength={50}
                  onChange={(e) => update({ firstName: e.target.value })} />
                {fieldError("firstName")}
              </div>
              <div className="ap-field">
                <label htmlFor={`${uid}-lastName`}>Last name</label>
                <input {...field("lastName")} autoComplete="family-name" value={app.lastName} maxLength={50}
                  onChange={(e) => update({ lastName: e.target.value })} />
                {fieldError("lastName") || <span className="ap-hint">No last name? Type a dot (.)</span>}
              </div>
              <div className="ap-field ap-wide">
                <label htmlFor={`${uid}-mobile`}>Mobile number</label>
                <div className="ap-phone">
                  <span aria-hidden="true">+91</span>
                  <input {...field("mobile")} type="tel" inputMode="numeric" autoComplete="tel-national" maxLength={14}
                    value={app.mobile} onChange={(e) => update({ mobile: e.target.value })} />
                </div>
                {fieldError("mobile")}
              </div>
              <div className="ap-field ap-wide">
                <label htmlFor={`${uid}-email`}>E-mail address</label>
                <input {...field("email")} type="email" inputMode="email" autoComplete="email" maxLength={120}
                  value={app.email} onChange={(e) => update({ email: e.target.value })} />
                {fieldError("email")}
              </div>
              <div className="ap-field">
                <label htmlFor={`${uid}-state`}>State</label>
                <select {...field("state")} value={app.state}
                  onChange={(e) => update({ state: e.target.value, district: "" })}>
                  <option value="" disabled>Select</option>
                  {HOME_STATE_NAMES.filter((s) => s !== "Outside India").map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
                {fieldError("state")}
              </div>
              <div className="ap-field">
                <label htmlFor={`${uid}-district`}>District</label>
                <input {...field("district")} list={districts.length ? `${uid}-districts` : undefined} maxLength={60}
                  autoComplete="address-level2" value={app.district} disabled={!app.state}
                  onChange={(e) => update({ district: e.target.value })} />
                {districts.length > 0 && (
                  <datalist id={`${uid}-districts`}>
                    {districts.map((d) => <option key={d} value={d} />)}
                  </datalist>
                )}
                {fieldError("district")}
              </div>
            </div>
            <label className="ap-check">
              <input type="checkbox" {...field("consent")} checked={app.consent}
                onChange={(e) => update({ consent: e.target.checked })} />
              <span>These details are correct, and SR University may contact me about my application.</span>
            </label>
            {fieldError("consent")}
            <label className="ap-check">
              <input type="checkbox" checked={app.updates} onChange={(e) => update({ updates: e.target.checked })} />
              <span>Also send me updates about scholarships and events (optional).</span>
            </label>
            <div className="ap-actions">
              <button type="submit" className="ap-btn ap-primary">Confirm and continue</button>
              <button type="button" className="ap-btn ap-text" onClick={() => go("programme")}>Back</button>
            </div>
          </form>
        )}

        {app.step === "verify" && (
          <form className="ap-body" onSubmit={verify} noValidate>
            <h2 id={`${uid}-title`} ref={headingRef} tabIndex={-1} className="ap-title">Verify your mobile number</h2>
            <p className="ap-lead">Enter the 6-digit code sent to <strong>{maskMobile(app.mobile)}</strong>.</p>
            <div className="ap-field">
              <label htmlFor={`${uid}-otp`}>Verification code</label>
              <input id={`${uid}-otp`} className="ap-otp" inputMode="numeric" autoComplete="one-time-code" maxLength={6}
                value={otp} aria-invalid={otpError ? true : undefined}
                aria-describedby={`${uid}-otp-note${otpError ? ` ${uid}-otp-err` : ""}`}
                onChange={(e) => { setOtp(e.target.value.replace(/\D/g, "")); setOtpError(""); }} />
              {otpError && <span className="ap-error" id={`${uid}-otp-err`}>{otpError}</span>}
              <span className="ap-hint" id={`${uid}-otp-note`}>Preview: no SMS is sent. Use {APPLICATION_PREVIEW.sampleOtp}.</span>
            </div>
            <div className="ap-actions">
              <button type="submit" className="ap-btn ap-primary" disabled={otp.length !== 6}>Verify</button>
              <button type="button" className="ap-btn ap-text" disabled={resendIn > 0} onClick={() => setResendIn(30)}>
                {resendIn > 0 ? `Resend code in ${resendIn}s` : "Resend code"}
              </button>
              <button type="button" className="ap-btn ap-text" onClick={() => go("details")}>Change number</button>
            </div>
          </form>
        )}

        {app.step === "pay" && (
          <div className="ap-body">
            <h2 id={`${uid}-title`} ref={headingRef} tabIndex={-1} className="ap-title">Pay the registration fee</h2>
            <dl className="ap-summary">
              <div><dt>Programme</dt><dd>{app.programmeName}</dd></div>
              <div><dt>Applicant</dt><dd>{`${app.firstName} ${app.lastName === "." ? "" : app.lastName}`.trim()}</dd></div>
              <div><dt>Registration fee</dt><dd><s>{inr(APPLICATION_PREVIEW.originalFee)}</s></dd></div>
              <div className="ap-summary-benefit"><dt>SRU Buddy benefit ({APPLICATION_PREVIEW.discountPercent}%)</dt><dd>−{inr(saving)}</dd></div>
              <div className="ap-summary-total"><dt>Amount to pay</dt><dd>{inr(fee)}</dd></div>
            </dl>
            <div className="ap-actions">
              <button type="button" className="ap-btn ap-primary" onClick={pay} disabled={paying} aria-busy={paying}>
                {paying ? "Processing…" : `Pay ${inr(fee)}`}
              </button>
              <button type="button" className="ap-btn ap-text" onClick={() => go("details")} disabled={paying}>Back</button>
            </div>
            <p className="ap-note">Preview: nothing is charged. In the live version you pay securely through the university's payment partner.</p>
          </div>
        )}

        {app.step === "done" && (
          <div className="ap-body ap-done">
            <span className="ap-done-icon" aria-hidden="true">
              <svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6"><path d="M5 12.5l4.5 4.5L19 7.5" /></svg>
            </span>
            <h2 id={`${uid}-title`} ref={headingRef} tabIndex={-1} className="ap-title">Registration complete</h2>
            <p className="ap-lead">
              Thank you, {app.firstName.split(" ")[0]}. Your registration for <strong>{app.programmeName}</strong> is in.
            </p>
            <dl className="ap-summary">
              <div><dt>Application number</dt><dd className="ap-mono">{app.applicationNo}</dd></div>
              <div><dt>Registration fee paid</dt><dd>{inr(fee)}</dd></div>
              <div className="ap-summary-benefit"><dt>You saved</dt><dd>{inr(saving)}</dd></div>
            </dl>
            <div className="ap-actions">
              <button type="button" className="ap-btn ap-primary" onClick={onClose}>Back to chat</button>
            </div>
            <p className="ap-note">Preview: this is a sample number. No application was created and nothing was charged.</p>
          </div>
        )}

        {app.step !== "done" && app.step !== "pay" && app.step !== "verify" && (
          <p className="ap-note">Preview for testing: no application is created and nothing is charged.</p>
        )}
      </div>
    </div>
  );
}
