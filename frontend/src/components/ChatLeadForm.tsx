import { useState, useEffect, useRef } from "react";
import { createLead } from "../services/api";
import { getSessionId } from "../hooks/useSession";
import { readStudentDetails, saveStudentDetails, cleanPhone } from "../utils/studentProfile";
import { UserIcon, PhoneIcon } from "./Icons";
import "./ChatLeadForm.css";
import { safeSession } from "../utils/safeStorage";

interface Props {
  onComplete: () => void;
  pendingQuestion?: string | null;
  /** "name": only "What can I call you?" (asked by the chat after a couple of answers; no skip, docs/85).
   *  "contact" (default): the name when it is missing, then the 10-digit mobile number. */
  mode?: "name" | "contact";
  /** Why the server asked ("fee": a fee question waits for the number). */
  reason?: string | null;
  /** "Not now" on the mobile number step: closes the form; the held question is dropped. */
  onSkip?: () => void;
  /** Name card: goes up each time the student taps or sends something while it is open. The card comes into view
   *  and says the question will be answered right after the name (15 Dec 2026). */
  nudge?: number;
}

export function detectProgramInterest(text?: string | null): string | undefined {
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

export default function ChatLeadForm({ onComplete, pendingQuestion, mode = "contact", reason, onSkip, nudge = 0 }: Props) {
  const existing = readStudentDetails();
  const initialName = existing?.name?.trim() || "";
  const initialHasName = Boolean(initialName.length >= 2);

  const [step, setStep] = useState<1 | 2>(mode === "name" || !initialHasName ? 1 : 2);
  const [name, setName] = useState(initialName);
  const [phone, setPhone] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const firstName = name.trim().split(/\s+/)[0] || "";
  const nameInputRef = useRef<HTMLInputElement>(null);
  const phoneInputRef = useRef<HTMLInputElement>(null);
  const sectionRef = useRef<HTMLElement>(null);

  // A tap held while the name card is open: bring the card into view and put the cursor in the name box.
  useEffect(() => {
    if (!nudge) return;
    const frame = window.requestAnimationFrame(() => {
      sectionRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      nameInputRef.current?.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [nudge]);

  useEffect(() => {
    if (step === 1) {
      nameInputRef.current?.focus();
    } else {
      phoneInputRef.current?.focus();
    }
  }, [step]);

  const handleStep1Submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = name.trim();
    if (!clean || clean.length < 2) {
      setError("Please enter your name.");
      return;
    }
    if (/[0-9<>{}[\]`$\\|=;@#%^*_+]/.test(clean)) {
      // A quick hint only; the server checks every name (docs/80).
      setError("Please enter your name using letters only.");
      return;
    }
    setError(null);
    // The name is saved straight away (docs/85): it is kept even if the number is skipped with "Not now".
    setIsSubmitting(true);
    try {
      await saveStudentDetails(getSessionId(), { name: clean });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Please enter your name.");
      return;
    } finally {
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
    const rawP = phone.replace(/\D/g, "").slice(0, 10);
    const validPhone = cleanPhone(rawP);

    if (!cleanN || cleanN.length < 2) {
      setStep(1);
      setError("Please enter your name first.");
      return;
    }

    if (!validPhone) {
      setError("Please enter a valid 10-digit mobile number.");
      return;
    }

    setError(null);
    setIsSubmitting(true);

    try {
      const detectedProgram = detectProgramInterest(pendingQuestion);
      await saveStudentDetails(getSessionId(), {
        name: cleanN,
        phone: validPhone,
        program_interest: detectedProgram,
      });
      const activeConv = safeSession.getItem("sru_active_conv_id");
      try {
        await createLead({
          name: cleanN,
          phone: validPhone,
          program_interest: detectedProgram,
          source: "chat_inquiry",
          conversation_id: activeConv || undefined,
          metadata: {
            consent_given: true,
            request_type: "conversational_lead",
            pending_question: pendingQuestion || undefined,
          },
        });
      } catch (leadErr) {
        console.warn("Could not sync lead to CRM database (non-blocking):", leadErr);
      }
      onComplete();
    } catch (err) {
      const text = err instanceof Error ? err.message : "Could not save details. Please try again.";
      if (/\bname\b/i.test(text)) setStep(1);   // the server refused the name (docs/80): back to that field
      setError(text);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <section ref={sectionRef} className="chat-lead-form card-animate" aria-label={mode === "name" ? "Your name" : "Student details"}>
      {step === 1 ? (
        <form onSubmit={handleStep1Submit} className="chat-lead-step">
          <div className="chat-lead-form-heading">
            <span className="chat-lead-form-icon" aria-hidden="true">
              <UserIcon size={20} color="#0055a4" />
            </span>
            <div>
              <h2>What can I call you?</h2>
              <p>
                {mode === "name" && (nudge > 0 || pendingQuestion)
                  ? "Tell me your name, and I'll answer your question right after."
                  : mode === "name"
                  ? "I'd love to know your name, so I can help you better."
                  : reason === "fee"
                    ? "Fee and scholarship estimates need a name and mobile number. You can skip this and keep chatting."
                    : "Please share your name, so I can help you better."}
              </p>
            </div>
          </div>

          <label>
            Your Name
            <input
              ref={nameInputRef}
              type="text"
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                setError(null);
              }}
              placeholder="Enter your name"
              autoComplete="name"
              required
            />
          </label>

          {error && <p className="chat-lead-form-error" role="alert">{error}</p>}

          <div className="chat-lead-form-actions">
            <button type="submit" className="chat-lead-submit-btn" disabled={isSubmitting}>
              {isSubmitting ? "Saving..." : "Continue →"}
            </button>
            {reason === "fee" && onSkip && (
              <button type="button" className="chat-lead-back-btn" onClick={onSkip} disabled={isSubmitting}>
                Not now
              </button>
            )}
          </div>
        </form>
      ) : (
        <form onSubmit={handleStep2Submit} className="chat-lead-step">
          <div className="chat-lead-form-heading">
            <span className="chat-lead-form-icon" aria-hidden="true">
              <PhoneIcon size={20} color="#0055a4" />
            </span>
            <div>
              <h2>{firstName ? `Thanks, ${firstName}! ` : ""}Your mobile number</h2>
              <p className="chat-lead-tagline">
                {reason === "fee"
                  ? "Fee details are shared once your mobile number is added. I'll show them right after."
                  : "If chat is disconnected, we will connect you again."}
              </p>
            </div>
          </div>

          <label>
            Mobile Number
            <input
              ref={phoneInputRef}
              type="tel"
              value={phone}
              onChange={(e) => {
                const digits = e.target.value.replace(/\D/g, "").slice(0, 10);
                setPhone(digits);
                setError(null);
              }}
              placeholder="10-digit mobile number"
              inputMode="numeric"
              autoComplete="tel"
              maxLength={10}
              required
            />
          </label>

          {error && <p className="chat-lead-form-error" role="alert">{error}</p>}

          <div className="chat-lead-form-actions">
            <button type="submit" className="chat-lead-submit-btn" disabled={isSubmitting}>
              {isSubmitting ? "Connecting..." : "Continue →"}
            </button>
            {onSkip && (
              <button type="button" className="chat-lead-back-btn" onClick={onSkip} disabled={isSubmitting}>
                Not now
              </button>
            )}
            {!initialHasName && (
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
