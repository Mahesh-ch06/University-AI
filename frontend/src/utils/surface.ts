/**
 * Which surface this page load shows, and the matching attributes on <html> (21 Dec 2026).
 *
 * - "widget": the chat inside the embeddable widget (public/widget.js opens /?mode=widget) on sru.edu.in and other
 *   sites. Sets html[data-surface="widget"] (the official sru.edu.in look, styles/official-widget.css). Unchanged.
 * - "page": the chat opened directly (srubuddy.in): a full-page chat. It shows answers exactly like the widget, so it
 *   sets the same data-surface="widget", plus html[data-layout="page"] for its own layout (styles/full-page.css).
 * - "admin": the staff console, at crm.srubuddy.in (utils/consoleAddress.ts) or behind the slug below. No chat surface
 *   attributes, so the console keeps its own look.
 *
 * Set before the first render (main.tsx) so there is no flash of another look, and again when staff switch between
 * the chat and the console (App.tsx).
 */
import { isCrmHost } from "./consoleAddress";

export type Surface = "widget" | "page" | "admin";

/**
 * The secret admin slug used to access the university staff console.
 * Can be overridden via VITE_ADMIN_PATH in the host's environment settings.
 * Defaults to an unguessable randomized token so no one can guess `/#admin`.
 */
const ADMIN_SECRET_SLUG = ((import.meta.env.VITE_ADMIN_PATH as string | undefined) || "sru-ops-9f4a7c2e")
  .replace(/^#\/?/, "")
  .trim();

export function isAdminRoute(): boolean {
  try {
    if (isCrmHost()) return true;
    const hash = window.location.hash.split("?")[0].replace(/^#\/?/, "").trim().toLowerCase();
    const searchParams = new URLSearchParams(window.location.search);
    const querySlug = (searchParams.get("admin") || searchParams.get("admin_key") || "").trim().toLowerCase();
    const target = ADMIN_SECRET_SLUG.toLowerCase();
    return (hash.length > 0 && hash === target) || (querySlug.length > 0 && querySlug === target);
  } catch {
    return false;
  }
}

/** The embeddable widget (public/widget.js) opens this app with ?mode=widget. */
export function isWidgetMode(): boolean {
  try {
    const params = new URLSearchParams(window.location.search);
    return params.get("mode") === "widget" || /^\/widget\/?$/.test(window.location.pathname);
  } catch {
    return false;
  }
}

export function initialSurface(): Surface {
  if (isWidgetMode()) return "widget";
  return isAdminRoute() ? "admin" : "page";
}

export function applySurface(surface: Surface): void {
  try {
    const data = document.documentElement.dataset;
    if (surface === "admin") {
      if (!document.querySelector('meta[name="robots"]')) {       // the sign-in page is not for search engines
        document.head.append(Object.assign(document.createElement("meta"), { name: "robots", content: "noindex" }));
      }
      delete data.surface;
      delete data.layout;
      return;
    }
    data.surface = "widget";
    if (surface === "page") data.layout = "page";
    else delete data.layout;
  } catch {
    /* no DOM: keep the default look */
  }
}
