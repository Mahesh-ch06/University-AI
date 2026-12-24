import type { Permissions } from "../services/crm";
import { safeSession } from "./safeStorage";

/*
 * Keeps a signed-in staff tab signed in when the page is refreshed (docs/119). It is kept for this tab only: closing
 * the tab drops it, and a tab that was away for more than ten minutes starts at the sign-in page. The server still
 * decides: its own four-hour limit, a sign-out and a role change end the session at once.
 */
const KEY = "sru_staff_session";
const AWAY = 10 * 60_000;
const TOKEN = /^crm1_[A-Za-z0-9_-]{43}$/;

type Saved = { token: string; identity: Permissions; seen: number };

const store = (saved: Saved) => safeSession.setItem(KEY, JSON.stringify(saved));

export function endStaffSession(): void {
  safeSession.removeItem(KEY);
}

export function resumeStaffSession(now = Date.now()): Saved | null {
  try {
    const saved = JSON.parse(safeSession.getItem(KEY) || "null") as Saved | null;
    if (
      saved &&
      TOKEN.test(saved.token) &&
      saved.identity?.role &&
      now - saved.seen <= AWAY &&
      Date.parse(saved.identity.expires || "") > now
    )
      return saved;
  } catch {
    /* damaged: sign in again */
  }
  endStaffSession();
  return null;
}

export function keepStaffSession(token: string, who: Permissions, now = Date.now()): void {
  const { actor, role, owner, permissions, expires } = who;
  store({ token, seen: now, identity: { actor, role, owner, permissions, expires, cleanup: false, private: false } });
}

/** The page is still open, or is being refreshed right now. */
export function touchStaffSession(now = Date.now()): void {
  try {
    const saved = JSON.parse(safeSession.getItem(KEY) || "null") as Saved | null;
    if (saved) store({ ...saved, seen: now });
  } catch {
    endStaffSession();
  }
}
