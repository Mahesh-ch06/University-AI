/**
 * Online application PREVIEW (frontend only, sample data; owner's request, 14 Dec 2026).
 *
 * After a fee card, SRU Buddy offers "register through SRU Buddy and get 50% off the application registration
 * fee" and walks the student through a sample registration: programme, details, mobile verification, payment and
 * confirmation. Nothing here talks to the server, the university CRM or a payment gateway: no lead or application
 * is created and nothing is charged. The real journey (CRM-validated offer, official application number, Easebuzz
 * payment through the CRM) replaces these sample steps once the CRM API is supplied (docs/97 has the plan).
 *
 * Because it is a sample, real students never see it by default. It shows only when
 *   - the site was built with VITE_APPLICATION_PREVIEW=true, or
 *   - the page was opened with ?apply_preview=1 (kept for this browser tab; ?apply_preview=0 turns it off).
 */
import { safeSession } from "../utils/safeStorage";

export const APPLICATION_PREVIEW = {
  /** Sample amounts from the owner's brief. The live journey takes them from the CRM's quotation. */
  originalFee: 1500,
  discountPercent: 50,
  academicYear: "2027–28",
  /** The sample one-time code shown on the verification step (no SMS is sent). */
  sampleOtp: "123456",
} as const;

export const previewFee = (): number =>
  Math.round((APPLICATION_PREVIEW.originalFee * (100 - APPLICATION_PREVIEW.discountPercent)) / 100);

export const inr = (n: number): string => `₹${n.toLocaleString("en-IN")}`;

const FLAG_KEY = "sru_apply_preview";
const STATE_KEY = "sru_apply_preview_app";
const DISMISS_KEY = "sru_apply_preview_dismissed";

export function applicationPreviewEnabled(): boolean {
  if (import.meta.env.VITE_APPLICATION_PREVIEW === "true") return true;
  try {
    const flag = new URLSearchParams(window.location.search).get("apply_preview");
    if (flag === "1" || flag === "true") safeSession.setItem(FLAG_KEY, "1");
    else if (flag === "0" || flag === "false") safeSession.removeItem(FLAG_KEY);
    return safeSession.getItem(FLAG_KEY) === "1";
  } catch {
    return false;
  }
}

export type PreviewStep = "offer" | "programme" | "details" | "verify" | "pay" | "done";

export interface PreviewApplication {
  step: PreviewStep;
  programmeId?: string;
  programmeName: string;
  level?: string;
  firstName: string;
  lastName: string;
  mobile: string;
  email: string;
  state: string;
  district: string;
  consent: boolean;
  updates: boolean;
  applicationNo?: string;
}

export function loadPreviewApplication(): PreviewApplication | null {
  try {
    const raw = safeSession.getItem(STATE_KEY);
    const parsed = raw ? JSON.parse(raw) : null;
    return parsed && typeof parsed === "object" && parsed.step ? (parsed as PreviewApplication) : null;
  } catch {
    return null;
  }
}

export function savePreviewApplication(app: PreviewApplication | null): void {
  try {
    if (app) safeSession.setItem(STATE_KEY, JSON.stringify(app));
    else safeSession.removeItem(STATE_KEY);
  } catch {
    /* storage blocked: the sample simply starts again next time */
  }
}

/** "Not now" on the pop-up: it does not open by itself again in this tab (the button under the fee card stays). */
export function offerDismissed(): boolean {
  return safeSession.getItem(DISMISS_KEY) === "1";
}

export function dismissOffer(): void {
  try {
    safeSession.setItem(DISMISS_KEY, "1");
  } catch {
    /* ignore */
  }
}

/** Start afresh: forget the sample application and the "Not now". */
export function resetApplicationPreview(): void {
  try {
    safeSession.removeItem(STATE_KEY);
    safeSession.removeItem(DISMISS_KEY);
  } catch {
    /* ignore */
  }
}

/** The programme a fee card is for (fee_summary, calculate_fee, concession_fee and the staged fee cards). */
export function programmeFromFeeCard(card: any): string {
  const d = (card && (card.data || card)) || {};
  const name = d.course || d.program || d.program_name || d.programme || d.name || card?.title || "";
  const spec = d.specialization && !String(name).includes(d.specialization) ? ` (${d.specialization})` : "";
  return `${String(name).trim()}${spec}`.trim();
}
