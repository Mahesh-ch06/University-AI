/**
 * Google Analytics, through the university's Google Tag Manager container (docs/124-google-analytics.md).
 *
 * The same page serves the student chat, the widget on sru.edu.in and the staff console, so Google's own snippet in
 * index.html would run on all of them. This is that snippet, for the student chat at srubuddy.in only:
 *
 * - Not in the widget, the staff console, a staff link or a tab staff use, and not on any other address.
 * - Not for a visitor who asks not to be tracked (the rule of our own visit counts, utils/attribution.ts).
 * - Google gets the page address without the chat id, a shared chat (#s=...) or any other private part.
 * - Measurement only. Many visitors are under 18, so advertising use stays off (security/DATA_PRIVACY.md).
 *
 * Google's file may load only because the Content-Security-Policy names its host (frontend/vercel.json, render.yaml).
 * If it is blocked or slow, the chat works as before.
 */
import { trackingAllowed } from "./attribution";
import { STUDENT_HOSTS } from "./consoleAddress";
import { safeSession } from "./safeStorage";
import { isAdminRoute, isWidgetMode } from "./surface";

/** Public: every visitor's browser sees it. */
const CONTAINER = "GTM-KQBQ8X4K";
/** The campaign and Google Ads click tags of a link. Everything else in an address stays here. */
const CAMPAIGN_TAG = /^(utm_\w+|gclid|gbraid|wbraid|dclid)$/;

type TagWindow = Window & { dataLayer?: unknown[] };

/** A page address that is safe to pass on: no "#..." and no query value except campaign tags. */
function publicAddress(address: string): string {
  try {
    const url = new URL(address);
    url.hash = "";
    for (const name of [...url.searchParams.keys()]) {
      if (!CAMPAIGN_TAG.test(name)) url.searchParams.delete(name);
    }
    return url.href;
  } catch {
    return "";
  }
}

/**
 * Google's own page, form and click counters read the address bar themselves, past the page_location given below. These
 * listeners are registered before Google's file loads, so they run first.
 */
function keepAddressPrivate(): void {
  // "#s=..." of a shared chat holds the chat itself. Nothing here reads it.
  const dropHash = () => {
    const url = new URL(window.location.href);
    url.hash = "";
    replaceAddress(url);
  };
  if (window.location.hash) dropHash();
  // The chat has no pages of its own: such an event is a link pasted into this tab, or Back after one.
  const onAddress = (event: Event) => {
    event.stopImmediatePropagation();
    if (isAdminRoute()) window.location.reload();          // a staff link: start again without Google
    else if (window.location.hash) dropHash();
  };
  window.addEventListener("popstate", onAddress);
  window.addEventListener("hashchange", onAddress);

  // A form without an address of its own is reported with the full address of the page, chat id included.
  const nameForm = (event: Event) => {
    const form = event.target instanceof Element ? event.target.closest("form") : null;
    if (form && !form.hasAttribute("action")) form.setAttribute("action", "/");
  };
  for (const name of ["focusin", "input", "change", "submit"]) document.addEventListener(name, nameForm, true);
}

/**
 * Updates the address bar for this tab only (the chat id). Google replaces window.history.replaceState with its own page
 * counter: through that, every chat would count as another page view, with its id.
 */
export function replaceAddress(url: URL): void {
  History.prototype.replaceState.call(window.history, null, "", url.toString());
}

function isStudentVisit(): boolean {
  return STUDENT_HOSTS.includes(window.location.hostname) &&
    import.meta.env.BASE_URL === "/" &&                    // not the version under test (docs/119-testing-version.md)
    !isWidgetMode() && !isAdminRoute() && !safeSession.getItem("sru_staff_mode") &&
    !navigator.webdriver &&                                // automated checks are not visitors
    trackingAllowed();
}

/** Call once when the app starts (main.tsx). */
export function startGoogleTag(): void {
  if (!isStudentVisit()) return;

  const layer = ((window as TagWindow).dataLayer ??= []);
  // Google reads the `arguments` object itself; a normal array is ignored.
  const gtag: (...command: unknown[]) => void = function () {
    layer.push(arguments);
  };
  gtag("consent", "default", {
    ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "granted",
  });
  gtag("set", {
    page_location: publicAddress(window.location.href), page_referrer: publicAddress(document.referrer),
  });
  gtag("js", new Date());

  keepAddressPrivate();

  const script = document.createElement("script");
  script.async = true;
  script.src = `https://www.googletagmanager.com/gtm.js?id=${CONTAINER}`;
  document.head.append(script);
}
