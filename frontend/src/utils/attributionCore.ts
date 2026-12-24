/**
 * Lead attribution, the pure part (no browser storage), so scripts/test-lead-attribution.mjs can run it in Node.
 * See attribution.ts for how it is used.
 */
export interface LeadAttribution {
  visit_id?: string;
  placement?: string;
  page_url?: string;
  landing_url?: string;
  referrer?: string;
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  utm_term?: string;
  utm_content?: string;
  channel?: "page" | "widget";
}

const URL_MAX = 1000;
const TAG_MAX = 150;
export const UTM_KEYS = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"] as const;
type UtmKey = (typeof UTM_KEYS)[number];

/** origin + path + campaign tags of an http(s) link; undefined for anything else. */
export function cleanLink(raw: string | null | undefined): string | undefined {
  if (!raw) return undefined;
  try {
    const u = new URL(raw);
    if (u.protocol !== "http:" && u.protocol !== "https:") return undefined;
    const keep = new URLSearchParams();
    for (const k of UTM_KEYS) {
      const v = u.searchParams.get(k);
      if (v) keep.set(k, v.slice(0, TAG_MAX));
    }
    const query = keep.toString();
    return `${u.origin}${u.pathname}${query ? `?${query}` : ""}`.slice(0, URL_MAX);
  } catch {
    return undefined;
  }
}

function tag(value: string | null): string | undefined {
  // control characters become spaces (a tag is shown to staff as plain text)
  const visible = Array.from(value || "", (ch) => (ch.charCodeAt(0) < 32 || ch.charCodeAt(0) === 127 ? " " : ch)).join("");
  const text = visible.replace(/\s+/g, " ").trim();
  return text ? text.slice(0, TAG_MAX) : undefined;
}

function utmFrom(link: string | undefined): Partial<Record<UtmKey, string>> {
  const out: Partial<Record<UtmKey, string>> = {};
  if (!link) return out;
  try {
    const params = new URL(link).searchParams;
    for (const k of UTM_KEYS) {
      const v = tag(params.get(k));
      if (v) out[k] = v;
    }
  } catch {
    /* not a link */
  }
  return out;
}

function sameSite(link: string | undefined, origin: string): boolean {
  if (!link) return false;
  try {
    return new URL(link).origin === origin;
  } catch {
    return false;
  }
}

/** What this page load tells us (pure, for tests): the current page, its referrer and campaign tags.
 * `around`: the site that holds the chat in an iframe, as the browser reports it (undefined when the chat is not in an
 * iframe). Used only when the widget script did not pass its page (an older copy of widget.js on a website). */
export function readAttribution(loc: { href: string; origin: string; search: string }, documentReferrer: string,
  around?: string): LeadAttribution {
  const params = new URLSearchParams(loc.search);
  const widget = params.get("mode") === "widget" || ["/widget", "/widget/"].includes(new URL(loc.href).pathname);
  const page = (widget && (cleanLink(params.get("host_page")) || cleanLink(around))) ||
    (widget && around !== undefined ? undefined : cleanLink(loc.href));
  let ref = widget ? cleanLink(params.get("host_ref")) : cleanLink(documentReferrer);
  // a referrer on the same site is navigation, not where the student came from
  if (ref && page && sameSite(ref, new URL(page).origin)) ref = undefined;
  if (ref && sameSite(ref, loc.origin)) ref = undefined;
  const result: LeadAttribution = { channel: widget ? "widget" : "page" };
  if (page) result.page_url = page;
  if (ref) result.referrer = ref;
  return { ...result, ...utmFrom(page) };
}

/** Joins this page load with the first one of the browser session (landing page, referrer, campaign kept). */
export function mergeFirstTouch(first: LeadAttribution | null, now: LeadAttribution): LeadAttribution {
  if (!first) return { ...now, ...(now.page_url ? { landing_url: now.page_url } : {}) };
  const merged: LeadAttribution = { ...now };
  merged.landing_url = first.landing_url || first.page_url || now.page_url;
  merged.referrer = first.referrer || now.referrer;
  const hasCampaign = UTM_KEYS.some((k) => first[k]);
  for (const k of UTM_KEYS) {
    merged[k] = hasCampaign ? first[k] : now[k];
    if (!merged[k]) delete merged[k];
  }
  for (const k of Object.keys(merged) as (keyof LeadAttribution)[]) {
    if (!merged[k]) delete merged[k];
  }
  return merged;
}
