/**
 * The student's own details (name, mobile number), in ONE place.
 *
 * Before this file there were three separate copies that could disagree: what the chat agent
 * remembered on the server, `sru_student_lead` in this browser, and the forms that wrote to
 * only one of them. So a new number given in the chat never reached the contact form.
 *
 * Now every writer goes through saveStudentDetails() and every reader through
 * readStudentDetails(); the server copy (GET/PUT /api/v1/agent/profile) is the one that wins,
 * and anything listening to "sru-profile-changed" redraws itself.
 */
import { API_BASE, sessionHeader } from "../services/api";
import { isFreshSession } from "../hooks/useSession";
import { safeLocal } from "./safeStorage";
import { currentAttribution } from "./attribution";

export interface StudentDetails {
  name: string;
  phone: string;
  program_interest?: string;
  open_request?: string;
}

const STORAGE_KEY = "sru_student_lead";
export const PROFILE_EVENT = "sru-profile-changed";
const profileSyncs = new Map<string, Promise<void>>();

export function cleanPhone(raw: string): string | null {
  const digits = (raw || "").replace(/\D/g, "").replace(/^(?:91|0)(?=[6-9]\d{9}$)/, "");
  return /^[6-9]\d{9}$/.test(digits) ? digits : null;
}

export function readStudentDetails(): StudentDetails | null {
  try {
    const raw = safeLocal.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object") return null;
    return {
      name: String(parsed.name || "").trim(),
      phone: String(parsed.phone || "").trim(),
      program_interest: parsed.program_interest || undefined,
      open_request: parsed.open_request || undefined,
    };
  } catch {
    return null;
  }
}

function writeLocal(details: Partial<StudentDetails> | null) {
  try {
    if (!details || (!details.name && !details.phone)) {
      safeLocal.removeItem(STORAGE_KEY);
    } else {
      safeLocal.setItem(STORAGE_KEY, JSON.stringify({ ...readStudentDetails(), ...details }));
    }
  } catch {
    /* private mode: the server copy still holds the details */
  }
  window.dispatchEvent(new CustomEvent(PROFILE_EVENT));
}

/** Take what the server knows (sent with every agent reply) as the truth for this browser. */
export function applyServerProfile(profile: Record<string, unknown> | null | undefined) {
  if (!profile) return;
  const name = typeof profile.name === "string" ? profile.name : "";
  const phone = typeof profile.phone === "string" ? profile.phone : "";
  if (!name && !phone) return;
  const current = readStudentDetails();
  const next = {
    name: name || current?.name || "",
    phone: phone || current?.phone || "",
    program_interest: (profile.program_interest as string) || current?.program_interest,
    open_request: (profile.open_request as string) || undefined,
  };
  if (JSON.stringify(next) !== JSON.stringify(current)) writeLocal(next);
}

export async function fetchServerProfile(sessionId: string): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/api/v1/agent/profile`, { headers: sessionHeader(sessionId) });
  if (!res.ok) throw new Error("Could not load your details");
  return (await res.json()).profile || {};
}

/**
 * Save the student's details everywhere: this browser, the chat agent's memory, and any
 * callback / visit request already saved. Throws with a readable message when the number is not valid.
 */
/**
 * The student agreed, on the contact form, that the admissions team may contact them on this number (Dec 2026).
 * The server saves the number as an admissions lead in the same request (PUT /agent/profile `lead`), with the page
 * the student is on, so a closed tab or a lost second request can no longer drop the lead.
 */
/** Shown wherever a student adds a mobile number; the server records the same words with the lead
 * (backend app/sru_agent/contact_leads.py CONSENT_TEXT). */
export const CONSENT_LINE = "SR University’s admissions team may contact you on this number about admissions.";

export interface ContactLeadConsent {
  reason: string;
  consent: true;
  pending_question?: string;
  conversation_id?: string;
}

export async function saveStudentDetails(
  sessionId: string,
  details: { name?: string; phone?: string; program_interest?: string; fresh_start?: boolean },
  invalidateSync = true,
  options: { requireConfirmation?: boolean; lead?: ContactLeadConsent } = {},
): Promise<StudentDetails> {
  if (invalidateSync) profileSyncs.delete(sessionId);
  const name = (details.name || "").trim();
  const phone = details.phone ? cleanPhone(details.phone) : null;
  if (details.phone && !phone) throw new Error("Please enter a valid 10-digit mobile number.");
  const saveLocal = () => writeLocal({ ...(name ? { name } : {}), ...(phone ? { phone } : {}) });
  try {
    const res = await fetch(`${API_BASE}/api/v1/agent/profile`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        name: name || null,
        phone: phone || null,
        program_interest: details.program_interest || null,
        ...(details.fresh_start ? { fresh_start: true } : {}),
        ...(options.lead && phone
          ? {
              lead: {
                ...options.lead,
                pending_question: (options.lead.pending_question || "").slice(0, 500) || undefined,
                attribution: currentAttribution(),
              },
            }
          : {}),
      }),
    });
    if (res.status === 422) {
      // The server says which detail it refused (the name or the number, docs/80); a schema error has no text.
      const body = await res.json().catch(() => null);
      const detail = body && typeof body.detail === "string" ? body.detail : "";
      throw new Error(detail.startsWith("Please enter") ? detail : "Please enter a valid 10-digit mobile number.");
    }
    // A voluntary Save must be acknowledged by the server before the UI reports success.
    if (!res.ok && options.requireConfirmation) throw new Error("Profile save failed");
    // A rejected name must never become the next conversation's saved name.
    saveLocal();
    if (res.ok) applyServerProfile((await res.json()).profile);
  } catch (err) {
    if (err instanceof Error && err.message.startsWith("Please enter")) throw err;
    if (options.requireConfirmation) throw new Error(phone
      ? "Couldn’t save your number. Please try again." : "Couldn’t save your name. Please try again.");
    saveLocal(); // offline, retry on the next sync
  }
  return readStudentDetails() || { name, phone: phone || "" };
}

/**
 * "Start afresh": keep only the contact details this browser needs for the contact form, and drop the
 * conversation details (programme, open request) so nothing from the old chat reaches the new one.
 */
export function keepContactOnly(): void {
  const current = readStudentDetails();
  try {
    if (current?.name || current?.phone) {
      safeLocal.setItem(STORAGE_KEY, JSON.stringify({ name: current.name, phone: current.phone }));
    }
  } catch {
    /* private mode */
  }
  window.dispatchEvent(new CustomEvent(PROFILE_EVENT));
}

/** "Not me?": remove the details from this browser and from the chat agent's memory. */
export async function forgetStudentDetails(sessionId: string): Promise<void> {
  profileSyncs.delete(sessionId);
  writeLocal(null);
  try {
    await fetch(`${API_BASE}/api/v1/agent/profile`, { method: "DELETE", headers: sessionHeader(sessionId) });
  } catch {
    /* offline: the browser copy is gone; the server copy expires by itself */
  }
}

/**
 * On page load: make this browser and the server agree. The server wins when it has details;
 * otherwise details typed earlier in this browser (verification form, calculator) are sent up
 * so the chat agent knows them too.
 */
export async function syncStudentDetails(sessionId: string): Promise<void> {
  const existing = profileSyncs.get(sessionId);
  if (existing) return existing;

  let succeeded = false;
  const sync = (async () => {
    try {
      const server = await fetchServerProfile(sessionId);
      if (server.name || server.phone) {
        applyServerProfile(server);
      } else {
        // Details typed earlier in this browser go to the server, so the contact form is not shown again.
        // In a session started with "Start afresh" they are marked fresh_start: kept for the contact form
        // and callbacks, but the new conversation does not address the student by name (and nothing else
        // from the earlier chat, such as the programme or marks, is sent).
        const local = readStudentDetails();
        if (local?.name || cleanPhone(local?.phone || "")) {
          await saveStudentDetails(
            sessionId,
            { name: local?.name, phone: cleanPhone(local?.phone || "") || undefined, ...(isFreshSession(sessionId) ? { fresh_start: true } : {}) },
            false,
          );
        }
      }
      succeeded = true;
    } catch {
      /* backend asleep: try again on the next load */
    } finally {
      if (!succeeded) profileSyncs.delete(sessionId);
    }
  })();

  profileSyncs.set(sessionId, sync);
  return sync;
}
