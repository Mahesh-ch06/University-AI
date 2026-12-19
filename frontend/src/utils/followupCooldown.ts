export const FOLLOWUP_COOLDOWN_KEY = "sru_followup_cooldown_turns";
export const FOLLOWUP_DISMISSED_KEY = "sru_followup_dismissed";
export const FOLLOWUP_COOLDOWN_TURNS = 5;

export interface SessionStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function defaultStore(): SessionStore | null {
  try {
    if (typeof window !== "undefined" && window.sessionStorage) return window.sessionStorage;
  } catch {}
  return null;
}

export function getFollowupCooldownRemaining(store: SessionStore | null = defaultStore()): number {
  if (!store) return 0;
  try {
    const raw = Number(store.getItem(FOLLOWUP_COOLDOWN_KEY) || "0");
    return Number.isFinite(raw) && raw > 0 ? Math.floor(raw) : 0;
  } catch {
    return 0;
  }
}

export function startFollowupCooldown(
  turns: number = FOLLOWUP_COOLDOWN_TURNS,
  store: SessionStore | null = defaultStore()
): void {
  if (!store) return;
  try {
    const count = Math.max(0, Math.floor(turns));
    if (count > 0) store.setItem(FOLLOWUP_COOLDOWN_KEY, String(count));
    else store.removeItem(FOLLOWUP_COOLDOWN_KEY);
  } catch {}
}

export function decrementFollowupCooldown(store: SessionStore | null = defaultStore()): number {
  const remaining = getFollowupCooldownRemaining(store);
  if (remaining <= 0 || !store) return 0;
  const next = remaining - 1;
  try {
    if (next > 0) store.setItem(FOLLOWUP_COOLDOWN_KEY, String(next));
    else store.removeItem(FOLLOWUP_COOLDOWN_KEY);
  } catch {}
  return next;
}

export function isFollowupSuppressed(
  offerId: string,
  callbackOnly?: boolean,
  store: SessionStore | null = defaultStore()
): boolean {
  if (!store) return false;
  try {
    if (store.getItem(FOLLOWUP_DISMISSED_KEY) === offerId) return true;
  } catch {}
  if (callbackOnly) return false;
  return getFollowupCooldownRemaining(store) > 0;
}

export function clearFollowupCooldown(store: SessionStore | null = defaultStore()): void {
  if (!store) return;
  try {
    store.removeItem(FOLLOWUP_COOLDOWN_KEY);
    store.removeItem(FOLLOWUP_DISMISSED_KEY);
  } catch {}
}
