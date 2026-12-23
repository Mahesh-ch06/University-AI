/**
 * One send, one answer (docs/116). Each message the student sends has its own key. The key is repeated when the same
 * send is tried again (a dropped connection, Retry, a reload while Buddy was answering), so the server returns the
 * answer it already gave instead of doing the work, or an action, twice.
 *
 * The last unanswered message is kept in this tab only, so that a reload can offer Retry. Forms and contact details
 * are never kept here.
 */
import type { SessionStore } from "./dismissedOffer";

export const PENDING_SEND_KEY = "sru_pending_send";
/** The server keeps an answered send for this long. */
export const PENDING_SEND_MS = 15 * 60 * 1000;

export interface PendingSend {
  key: string;
  text: string;
  source: "typed" | "button";
  session: string;
  replyTo?: string;
  at: number;
}

interface ShownMessage {
  role: string;
  content: string;
  created_at?: string;
}

export function keepPendingSend(send: PendingSend, store: SessionStore): void {
  try {
    store.setItem(PENDING_SEND_KEY, JSON.stringify(send));
  } catch {
    /* private mode: Retry still works until the page is reloaded */
  }
}

export function clearPendingSend(store: SessionStore, key?: string): void {
  try {
    if (key && !(store.getItem(PENDING_SEND_KEY) || "").includes(key)) return; // a newer send is waiting
    store.removeItem(PENDING_SEND_KEY);
  } catch {
    /* private mode */
  }
}

/** The message that was never answered, or null: too old, from another chat, or answered after all. */
export function unansweredSend(
  messages: ShownMessage[], session: string, store: SessionStore, now = Date.now(),
): PendingSend | null {
  let send: PendingSend | null = null;
  try {
    send = JSON.parse(store.getItem(PENDING_SEND_KEY) || "null");
  } catch {
    return null;
  }
  if (!send?.key || !send.text || send.session !== session || now - send.at > PENDING_SEND_MS) return null;
  const asked = messages.map((m) => m.role).lastIndexOf("user");
  const last = messages[asked];
  const saved = last?.created_at ? Date.parse(last.created_at) : 0;
  // The server finished it after the page was closed: the answer is already on screen.
  if (last && last.content.trim() === send.text.trim() && asked < messages.length - 1 && saved >= send.at - 60_000) return null;
  return send;
}
