import { safeLocal } from "./safeStorage";

/*
 * A staff browser that already gave its authenticator code (docs/119). The token replaces the code for a few days;
 * it never replaces the password, and the server can forget it at any time.
 */
const KEY = "sru_staff_browser";
const TOKEN = /^crmb_[A-Za-z0-9_-]{43}$/;

export function rememberedBrowser(now = Date.now()): string {
  try {
    const saved = JSON.parse(safeLocal.getItem(KEY) || "{}") as { token?: unknown; until?: unknown };
    if (typeof saved?.token === "string" && TOKEN.test(saved.token) && Number(saved.until) > now) return saved.token;
  } catch {
    /* not ours or damaged: ask for the code */
  }
  return "";
}

export function rememberBrowser(token: string, days: number, now = Date.now()): void {
  safeLocal.setItem(KEY, JSON.stringify({ token, until: now + days * 86_400_000 }));
}

export function forgetBrowser(): void {
  safeLocal.removeItem(KEY);
}
