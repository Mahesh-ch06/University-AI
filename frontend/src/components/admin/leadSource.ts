/**
 * Admin > Leads: what each lead is and where it came from (Dec 2026).
 *
 * - requestLabel(): the Source pill, from the lead's source and request type (the server keeps the strongest request
 *   type of the student's open lead: a callback beats a fee enquiry, which beats a saved number).
 * - capturedFrom(): the page the student was on (a link staff can open) and what sent them there (campaign tag,
 *   referring site, or the website widget). Only http(s) links are ever made clickable.
 *
 * Pure functions with no imports, so scripts/test-lead-attribution.mjs can check them in Node.
 */

type LeadLike = { source?: string | null; metadata?: Record<string, unknown> | null };

const REQUEST_LABELS: Record<string, string> = {
  callback: "Callback request",
  campus_visit: "Campus visit",
  registration: "Registration",
  fee_enquiry: "Fee details",
  mobile_shared: "Number saved",
  conversational_lead: "Chat contact",
  details_shared: "Contact form",
};

function text(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

/** The Source pill text. */
export function requestLabel(lead: LeadLike): string {
  const meta = lead.metadata || {};
  const source = text(lead.source);
  if (source === "scholarship_calculator_callback") return "Calculator callback";
  if (source === "scholarship_calculator") return "Fee calculator";
  if (text(meta.contact_form) === "fee_calculator") return "Fee calculator";
  return REQUEST_LABELS[text(meta.request_type)] || "Chat";
}

/** A link staff may open: http(s) only, else null. */
export function safeLink(raw: unknown): URL | null {
  const value = text(raw);
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "http:" || url.protocol === "https:" ? url : null;
  } catch {
    return null;
  }
}

/** "sru.edu.in/admissions/btech" (no www., no campaign tags), shortened for the table. */
export function shortLink(url: URL, max = 42): string {
  const path = url.pathname === "/" ? "" : url.pathname.replace(/\/$/, "");
  const shown = `${url.hostname.replace(/^www\./, "")}${path}`;
  return shown.length > max ? `${shown.slice(0, max - 1)}…` : shown;
}

export interface CapturedFrom {
  /** the page the lead was captured on (null when unknown, e.g. leads saved before Dec 2026) */
  page: URL | null;
  /** the first page of that visit, when different from page */
  landing: URL | null;
  /** what sent the student: "google / ug2027", "Referred by instagram.com", "Website chat button" … */
  via: string | null;
}

export function capturedFrom(lead: LeadLike): CapturedFrom {
  const meta = lead.metadata || {};
  const raw = meta.attribution;
  const where = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const page = safeLink(where.page_url);
  const landingUrl = safeLink(where.landing_url);
  const landing = landingUrl && (!page || landingUrl.href !== page.href) ? landingUrl : null;
  const campaign = [text(where.utm_source), text(where.utm_medium), text(where.utm_campaign)].filter(Boolean);
  const referrer = safeLink(where.referrer);
  let via: string | null = null;
  if (campaign.length) via = campaign.join(" / ");
  else if (referrer) via = `Referred by ${referrer.hostname.replace(/^www\./, "")}`;
  else if (text(where.channel) === "widget") via = "Website chat button";
  else if (text(where.channel) === "page") via = "SRU Buddy page";
  return { page, landing, via };
}

export function consent(l:LeadLike & {status:string}){
  const m=l.metadata||{};
  const flags=["consent","consent_given"].filter(k=>k in m);
  return l.status!=="do_not_contact"&&!("cancelled_at" in m)&&flags.length>0&&flags.every(k=>m[k]===true);
}

/** Why the number is hidden: the student said no, or no permission was saved with the enquiry. */
export function noContactLabel(l:LeadLike & {status:string}){
  const m=l.metadata||{};
  const asked=["consent","consent_given"].some(k=>k in m);
  return l.status==="do_not_contact"||"cancelled_at" in m||asked?"Do not contact":"No permission saved";
}

/** The programme the student chose, or the one they only asked about (the server tells the two apart). */
export const programme = (lead: { program_interest?: string | null; program_asked?: boolean }) =>
  lead.program_interest && lead.program_asked ? "Asked about " + lead.program_interest : lead.program_interest || "";
