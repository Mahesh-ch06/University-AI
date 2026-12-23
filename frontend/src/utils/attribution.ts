/**
 * Where a lead came from (Dec 2026): the page the student is on, the page this visit started on, the site that sent
 * them and the campaign (UTM) tags. Sent with every request that can save a lead (contact form, chat message, public
 * lead form) and shown to staff in Admin > Leads > Captured.
 *
 * - Widget (public/widget.js opens /?mode=widget): the iframe cannot read the page around it, so widget.js passes
 *   that page as `host_page` (and its referrer as `host_ref`). page_url is the website page, never this app.
 * - Full page (srubuddy.in): page_url is this page.
 *
 * Links keep only the origin, path and campaign tags (no other query values: they can hold personal data). The first
 * landing page, referrer and campaign of this browser session are kept; the current page updates. The backend
 * checks everything again (app/schemas/lead.py LeadAttribution).
 */
import { safeSession } from "./safeStorage";
import { cleanLink, mergeFirstTouch, readAttribution, type LeadAttribution } from "./attributionCore";

export { cleanLink, mergeFirstTouch, readAttribution, UTM_KEYS } from "./attributionCore";
export type { LeadAttribution } from "./attributionCore";

const KEY = "sru_lead_attribution_v1";

let current: LeadAttribution | undefined;

/** The site around this iframe ("" when the browser does not say), undefined for a normal page. */
function siteAround(): string | undefined {
  if (window.parent === window) return undefined;
  return location.ancestorOrigins?.[0] || document.referrer || "";
}

/** Call once when the app starts (main.tsx), before the address bar changes. */
export function captureAttribution(): LeadAttribution | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const now = readAttribution(window.location, document.referrer || "", siteAround());
    let first: LeadAttribution | null = null;
    try {
      const saved = safeSession.getItem(KEY);
      first = saved ? (JSON.parse(saved) as LeadAttribution) : null;
    } catch {
      first = null;
    }
    current = mergeFirstTouch(first, now);
    safeSession.setItem(KEY, JSON.stringify(current));
  } catch {
    current = undefined;
  }
  return current;
}

/** The attribution to send with a request that can save a lead (undefined when unknown). */
export function currentAttribution(): LeadAttribution | undefined {
  return current ?? captureAttribution();
}

const visitKey = "sru_visit";
let embeddedVisit = false;
export function trackingAllowed() {
  return import.meta.env.VITE_CRM_TRACKING !== "false" &&
    !/bot\b|crawler|spider|headlesscrawler/i.test(navigator.userAgent) && !safeSession.getItem("university_ai_admin_key") &&
    navigator.doNotTrack !== "1" && !(navigator as Navigator & {globalPrivacyControl?: boolean}).globalPrivacyControl;
}

export function updateHost(page: string, visit: string, placement: string) {
  if (!current || !trackingAllowed()) return;
  embeddedVisit = true;
  const clean = cleanLink(page);
  if(current.visit_id && current.visit_id!==visit) {
    current=mergeFirstTouch(null,readAttribution({href:location.href,origin:location.origin,
      search:"?mode=widget&host_page="+encodeURIComponent(clean||"")},""));
  }
  current = {...current, page_url: clean, visit_id: visit, placement};
}

export function refreshVisit() {
  if (!trackingAllowed() || !current || embeddedVisit) return;
  const now = Date.now();
  const [id, last] = (safeSession.getItem(visitKey) || "").split("|");
  current.visit_id = id && now - Number(last) < 1800000 ? id : crypto.randomUUID();
  if (id && id !== current.visit_id) {
    current = {...readAttribution(window.location,document.referrer,siteAround()),visit_id: current.visit_id};
    current.landing_url = current.page_url;
    safeSession.setItem(KEY,JSON.stringify(current));
  }
  safeSession.setItem(visitKey,current.visit_id + "|" + now);
}
