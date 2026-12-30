import { safeSession } from "./safeStorage";

/*
 * Between the password and the code (docs/119). Opening the authenticator app on the same phone can make the browser
 * drop this page; with the ticket it comes back at the code. No password is kept. The ticket is good for ten minutes
 * on the server, works for one account and is no use without the code.
 */
const KEY = "sru_staff_ticket";
const GOOD_FOR = 9 * 60_000;

export type Pending = { email: string; ticket: string };

export function keepTicket(pending: Pending, now = Date.now()): void {
  safeSession.setItem(KEY, JSON.stringify({ ...pending, until: now + GOOD_FOR }));
}

export function dropTicket(): void {
  safeSession.removeItem(KEY);
}

export function pendingTicket(now = Date.now()): Pending | null {
  try {
    const { email, ticket, until } = JSON.parse(safeSession.getItem(KEY) || "{}");
    if (email && ticket && until > now) return { email, ticket };
  } catch {
    /* damaged: start with the password */
  }
  dropTicket();
  return null;
}
