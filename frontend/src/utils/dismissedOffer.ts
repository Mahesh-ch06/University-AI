/**
 * The callback offer the student said "Not now" to in this tab. The server decides when a call may be offered again
 * (docs/116); this only keeps the same card from flashing back while the server is being told.
 */
export const DISMISSED_OFFER_KEY = "sru_followup_dismissed";

export interface SessionStore {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export function isOfferDismissed(offerId: string, store: SessionStore): boolean {
  try {
    return Boolean(offerId) && store.getItem(DISMISSED_OFFER_KEY) === offerId;
  } catch {
    return false;
  }
}

export function rememberDismissedOffer(offerId: string, store: SessionStore): void {
  try {
    store.setItem(DISMISSED_OFFER_KEY, offerId);
  } catch {
    /* private mode: the card is still hidden while it is on screen */
  }
}

export function forgetDismissedOffer(store: SessionStore): void {
  try {
    store.removeItem(DISMISSED_OFFER_KEY);
  } catch {
    /* private mode */
  }
}
