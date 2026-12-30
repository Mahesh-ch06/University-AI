import { safeLocal } from "./safeStorage";

/*
 * Browsers that already gave an authenticator code (docs/119). The token replaces the code for some days; it never
 * replaces the password, and the server can forget it at any time. Each person who signs in here has an entry, so
 * changing between two accounts does not ask for a code each time. The email address itself is not kept.
 */
const KEY = "sru_staff_browser";
const TOKEN = /^crmb_[A-Za-z0-9_-]{43}$/;
/** An entry that does not say whose it is: from before 30 Dec 2026, or from a page without https. */
const UNNAMED = "";

type Entry = { token: string; until: number };

function entries(now: number): Record<string, Entry> {
  try {
    const saved = JSON.parse(safeLocal.getItem(KEY) || "{}");
    const all: Record<string, Entry> = saved?.token ? { [UNNAMED]: saved } : saved || {};
    return Object.fromEntries(
      Object.entries(all).filter(([, entry]) => TOKEN.test(String(entry?.token)) && Number(entry.until) > now),
    );
  } catch {
    return {}; // not ours or damaged: ask for the code
  }
}

async function account(email: string): Promise<string> {
  if (!globalThis.crypto?.subtle) return UNNAMED; // only offered on https and localhost
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(email.trim().toLowerCase()));
  return Array.from(new Uint8Array(bytes).slice(0, 12), (b) => b.toString(16).padStart(2, "0")).join("");
}

export async function rememberedBrowser(email: string, now = Date.now()): Promise<string> {
  const all = entries(now);
  return (all[await account(email)] || all[UNNAMED])?.token || "";
}

export async function rememberBrowser(email: string, token: string, days: number, now = Date.now()): Promise<void> {
  const entry = { token, until: now + days * 86_400_000 };
  safeLocal.setItem(KEY, JSON.stringify({ ...entries(now), [await account(email)]: entry }));
}

/** This person on this browser, or everybody on it. */
export async function forgetBrowser(email?: string): Promise<void> {
  if (!email) return safeLocal.removeItem(KEY);
  const all = entries(Date.now());
  delete all[await account(email)];
  delete all[UNNAMED];
  safeLocal.setItem(KEY, JSON.stringify(all));
}
