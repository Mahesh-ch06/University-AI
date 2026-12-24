import { useState, useEffect, useRef } from "react";
import { getSessionId } from "../hooks/useSession";
import { readStudentDetails, saveStudentDetails, cleanPhone, CONSENT_LINE } from "../utils/studentProfile";
import { UserIcon, PhoneIcon } from "./Icons";
import "./ChatLeadForm.css";
import { useI18n } from "../i18n";
import { safeSession } from "../utils/safeStorage";
import { finePointer } from "../utils/finePointer";

interface Props {
  onComplete: () => void;
  pendingQuestion?: string | null;
  prompt?: string | null;
  /** "name": Buddy's one question about the name. It never advances to a phone field and cannot be skipped. */
  mode?: "name" | "contact";
  /** Why the server asked ("fee": a fee question waits for the number). */
  reason?: string | null;
  /** Drop a held contact request. */
  onSkip?: () => void;
  /** A sentence in the name field that is no name ("my name is Asha", a call for help): the chat reads it instead. */
  onSentence?: (text: string) => void;
  /** A reply is on its way: what was typed stays, and nothing is submitted until it has arrived. */
  busy?: boolean;
  /** What was typed so far. The form is drawn again under each new reply, and must not come back empty. */
  typed?: TypedContact;
  onTyped?: (typed: TypedContact) => void;
}

export interface TypedContact { phone: string; optIn: boolean }

function detectProgramInterest(text?: string | null): string | undefined {
  const existing = readStudentDetails();
  if (
    existing?.program_interest &&
    !["not specified", "unknown", "none", "null", "undefined"].includes(existing.program_interest.toLowerCase())
  ) {
    return existing.program_interest;
  }
  const q = (text || "").toLowerCase().trim();
  if (!q) return undefined;

  if (q.includes("ai & robotics") || q.includes("ai and robotics") || q.includes("artificial intelligence and robotics")) {
    return "B.Tech in AI and Robotics";
  }
  if (q.includes("ece") || q.includes("electronics") || q.includes("communication") || q.includes("vlsi")) {
    return "B.Tech ECE";
  }
  if (q.includes("eee") || q.includes("electrical") || q.includes("electric vehicle")) {
    return "B.Tech EEE";
  }
  if (q.includes("mech") || q.includes("mechanical") || q.includes("smart manufacturing")) {
    return "B.Tech Mechanical";
  }
  if (q.includes("civil") || q.includes("construction") || q.includes("structural")) {
    return "B.Tech Civil";
  }
  if (q.includes("biotech") || q.includes("biotechnology")) {
    return "B.Tech Biotechnology";
  }
  if (q.includes("food tech") || q.includes("food technology")) {
    return "B.Tech Food Technology";
  }
  if (q.includes("agri") || q.includes("agriculture") || q.includes("icar") || q.includes("farming")) {
    return "B.Sc Agriculture";
  }
  if (q.includes("mba") || q.includes("business administration") || q.includes("management")) {
    return "MBA";
  }
  if (q.includes("bba")) {
    return "BBA";
  }
  if (q.includes("bca") || q.includes("computer application")) {
    return "BCA";
  }
  if (q.includes("mca")) {
    return "MCA";
  }
  if (q.includes("mtech") || q.includes("m.tech")) {
    return "M.Tech";
  }
  if (q.includes("msc") || q.includes("m.sc")) {
    return "M.Sc";
  }
  if (q.includes("bdes") || q.includes("design") || q.includes("fashion") || q.includes("interior")) {
    return "B.Des";
  }
  if (q.includes("bcom") || q.includes("commerce") || q.includes("accounting")) {
    return "B.Com";
  }
  if (
    q.includes("cse") ||
    q.includes("computer science") ||
    q.includes("software engineering") ||
    q.includes("data science") ||
    q.includes("aiml") ||
    q.includes("ai & ml") ||
    q.includes("ai and ml") ||
    q.includes("cyber security") ||
    q.includes("cybersecurity") ||
    q.includes("cyber") ||
    q.includes("quantum")
  ) {
    return "B.Tech CSE";
  }
  return undefined;
}

export default function ChatLeadForm({ onComplete, pendingQuestion, mode = "contact", reason, prompt, onSkip, onSentence, busy = false, typed, onTyped }: Props) {
  const { t } = useI18n();
  const saving = useRef(false);
  const existing = readStudentDetails();
  const initialName = existing?.name?.trim() || "";
  const initialHasName = Boolean(initialName.length >= 2);

  const profilePhone = reason === "profile_phone";
  const phoneOnly = profilePhone || reason === "fee" || reason === "scholarship";
  const [step, setStep] = useState<1 | 2>(phoneOnly || (mode === "contact" && initialHasName) ? 2 : 1);
  const [name, setName] = useState(initialName);
  const [phone, setPhone] = useState(() => typed?.phone || "");
  const [optIn, setOptIn] = useState(() => typed?.optIn || false);
  useEffect(() => {
    onTyped?.({ phone, optIn });
  }, [onTyped, phone, optIn]);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const nameInputRef = useRef<HTMLInputElement>(null);
  const phoneInputRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    // The name field stands where the message box was, so it takes the focus. On a phone that would open the keyboard
    // over the answer: there the student taps it.
    if (mode === "name") {
      if (finePointer()) nameInputRef.current?.focus({ preventScroll: true });
      return;
    }
    if (step === 1) nameInputRef.current?.focus();
    else phoneInputRef.current?.focus();
  }, [mode, step]);

  const handleStep1Submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = name.trim();
    // A quick hint only; the server checks every name (docs/80).
    if (clean.length < 2 || /[0-9<>{}[\]`$\\|=;@#%^*_+]/.test(clean)) {
      setError(t("followup.invalidName"));
      nameInputRef.current?.focus();
      return;
    }
    setError(null);
    // The name is saved straight away (docs/85): it is kept even if the number is skipped with "Not now".
    if (saving.current) return;
    saving.current = true;
    setIsSubmitting(true);
    try {
      await saveStudentDetails(getSessionId(), { name: clean }, true, { requireConfirmation: true });
    } catch (err) {
      const refused = err instanceof Error ? err.message : "Please enter your name.";
      if (onSentence && refused.startsWith("Please enter") && clean.split(/\s+/).length > 2) onSentence(clean);
      else {
        setError(refused);
        nameInputRef.current?.focus();
      }
      return;
    } finally {
      saving.current = false;
      setIsSubmitting(false);
    }
    if (mode === "name") {
      onComplete();
      return;
    }
    setStep(2);
  };

  const handleStep2Submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanN = name.trim();
    // The whole pasted text is checked. An unclear number is refused, never shortened to ten digits.
    const validPhone = cleanPhone(phone);

    if (!phoneOnly && (!cleanN || cleanN.length < 2)) {
      setStep(1);
      setError("Please enter your name first.");
      return;
    }

    if (!validPhone) {
      setError(t("followup.invalidPhone"));
      phoneInputRef.current?.focus();
      return;
    }

    setError(null);
    if (saving.current) return;
    saving.current = true;
    setIsSubmitting(true);

    try {
      const detectedProgram = detectProgramInterest(pendingQuestion);
      const activeConv = safeSession.getItem("sru_active_conv_id");
      // Fee access and permission to contact the student are independent choices.
      await saveStudentDetails(getSessionId(), {
        ...(phoneOnly ? {} : { name: cleanN }),
        phone: validPhone,
        program_interest: phoneOnly ? undefined : detectedProgram,
      }, true, {
        requireConfirmation: true,
        lead: optIn ? {
          reason: reason || "question",
          consent: true,
          pending_question: pendingQuestion || undefined,
          conversation_id: activeConv || undefined,
        } : undefined,
      });
      onComplete();
    } catch (err) {
      const text = err instanceof Error ? err.message : "Could not save details. Please try again.";
      if (!phoneOnly && /\bname\b/i.test(text)) setStep(1);   // the server refused the name (docs/80): back to that field
      setError(text);
    } finally {
      saving.current = false;
      setIsSubmitting(false);
    }
  };

  return (
    <section className={mode === "name" ? "chat-lead-form chat-lead-name" : "chat-lead-form card-animate"}
             aria-label={mode === "name" ? "Your name" : "Student details"}>
      {step === 1 ? (
        <form onSubmit={handleStep1Submit} className="chat-lead-step" noValidate>
          <div className="chat-lead-form-heading" aria-live="polite">
            <span className="chat-lead-form-icon" aria-hidden="true">
              <UserIcon size={20} color="currentColor" />
            </span>
            <div>
              <h2>{prompt || (mode === "name" ? t("followup.name") : t("contact.address"))}</h2>
              {mode === "name" && <p>{t("contact.nameFirst")}</p>}
            </div>
          </div>

          <div className="chat-lead-form-row">
            <label>
              <span>{t("followup.name")}</span>
              <input
                ref={nameInputRef}
                type="text"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setError(null);
                }}
                maxLength={80}
                autoComplete="name"
                autoCapitalize="words"
                enterKeyHint="go"
                required
                aria-invalid={Boolean(error)}
                aria-describedby={error ? "chat-lead-name-error" : undefined}
              />
            </label>
            <button type="submit" className="chat-lead-submit-btn" disabled={isSubmitting || busy}>
              {isSubmitting ? t("contact.saving") : t("home_state_form.continue")}
            </button>
          </div>

          {error && <p className="chat-lead-form-error" role="alert" id="chat-lead-name-error">{error}</p>}
        </form>
      ) : (
        <form onSubmit={handleStep2Submit} className="chat-lead-step" noValidate>
          <div className="chat-lead-form-heading">
            <span className="chat-lead-form-icon" aria-hidden="true">
              <PhoneIcon size={20} color="currentColor" />
            </span>
            <div>
              <h2>{t("followup.mobile")}</h2>
              {phoneOnly && <p>{t("contact.privacy")}</p>}
            </div>
          </div>

          <label>
            <span className="sr-only">{t("followup.mobile")}</span>
            <input
              ref={phoneInputRef}
              type="tel"
              value={phone}
              onChange={(e) => {
                setPhone(e.target.value);
                setOptIn(false);         // agreeing to be contacted was for the number before
                setError(null);
              }}
              onBlur={() => {
                // "+91 98765 43210" is shown as the ten digits that will be saved
                const number = cleanPhone(phone);
                if (number) setPhone(number);
              }}
              placeholder={t("followup.digits")}
              inputMode="tel"
              autoComplete="tel"
              maxLength={40}
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "chat-lead-phone-error" : undefined}
            />
          </label>

          <label className="chat-lead-opt-in">
            <input type="checkbox" checked={optIn} disabled={isSubmitting}
              onChange={(e) => setOptIn(e.target.checked)} />
            <span>{CONSENT_LINE} (Optional)</span>
          </label>

          {error && <p className="chat-lead-form-error" role="alert" id="chat-lead-phone-error">{error}</p>}

          <div className="chat-lead-form-actions">
            <button type="submit" className="chat-lead-submit-btn" disabled={isSubmitting || busy}>
              {isSubmitting ? t("contact.saving") : profilePhone ? t("contact.saveNumber") : reason === "scholarship"
                ? t("contact.viewScholarship") : reason === "fee" ? t("contact.viewFees") : t("home_state_form.continue")}
            </button>
            {onSkip && (
              <button type="button" className="chat-lead-back-btn" onClick={onSkip} disabled={isSubmitting || busy}>
                {t("followup.dismiss")}
              </button>
            )}
            {!phoneOnly && !initialHasName && (
              <button
                type="button"
                className="chat-lead-back-btn"
                onClick={() => {
                  setError(null);
                  setStep(1);
                }}
              >
                ← Edit name
              </button>
            )}
          </div>
        </form>
      )}
    </section>
  );
}
