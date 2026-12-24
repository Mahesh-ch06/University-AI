/**
 * The last answer for each CRM view, in this page's memory only (never in browser storage: it holds student details).
 * A tab opens with it at once while the newest data is on its way. Signing out clears it.
 */
const MOST = 40;
const OLDEST = 15 * 60 * 1000;
const kept = new Map<string, { data: unknown; at: number }>();

export type Kept<T> = { data: T; at: number };

export function recall<T>(name: string): Kept<T> | undefined {
  const found = kept.get(name);
  return found && Date.now() - found.at < OLDEST ? (found as Kept<T>) : undefined;
}

export function remember(name: string, data: unknown, at = Date.now()) {
  kept.delete(name);
  kept.set(name, { data, at });
  if (kept.size > MOST) kept.delete(kept.keys().next().value as string);
}

export const forgetAll = () => kept.clear();
