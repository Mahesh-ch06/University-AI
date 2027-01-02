import assert from "node:assert/strict";
import { forgetDismissedOffer, isOfferDismissed, rememberDismissedOffer } from "../src/utils/dismissedOffer.ts";
import { clearPendingSend, keepPendingSend, PENDING_SEND_MS, unansweredSend } from "../src/utils/pendingSend.ts";

function makeStore() {
  const map = new Map();
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    removeItem: (k) => map.delete(k),
  };
}

let passed = 0;
function check(cond, msg) {
  assert.ok(cond, msg);
  passed++;
}

// 1. "Not now" hides that offer in this tab. When a call may be offered again is the server's decision
// (backend/tests/test_callback_offers.py): the page never hides an offer the reply above it talks about.
const store = makeStore();
check(!isOfferDismissed("offer-1", store), "a new offer is shown");
rememberDismissedOffer("offer-1", store);
check(isOfferDismissed("offer-1", store), "a declined offer stays away");
check(!isOfferDismissed("offer-2", store), "another offer is not hidden by it");
forgetDismissedOffer(store);
check(!isOfferDismissed("offer-1", store), "a new chat starts clean");

// 2. A message that was never answered is offered again after a reload, with the same key, and only then
const now = Date.parse("2026-12-23T10:00:00Z");
const at = (minutes) => new Date(now + minutes * 60_000).toISOString();
const send = { key: "key-1", text: "Where is SRU?", source: "typed", session: "s1", at: now };
const hello = { role: "assistant", content: "Hi!", created_at: at(-9) };
keepPendingSend(send, store);
check(unansweredSend([hello], "s1", store, now)?.key === "key-1", "the lost message comes back with its own key");
check(unansweredSend([hello], "s2", store, now) === null, "never in another chat");
check(unansweredSend([hello], "s1", store, now + PENDING_SEND_MS + 1) === null, "not after the server forgot it");
const asked = { role: "user", content: "Where is SRU?", created_at: at(0) };
const reply = { role: "assistant", content: "In Warangal.", created_at: at(0) };
check(unansweredSend([hello, asked, reply], "s1", store, now) === null, "the server finished it: nothing to retry");
check(unansweredSend([hello, { ...asked, created_at: at(-30) }, reply], "s1", store, now)?.key === "key-1",
  "the same words asked earlier are not this message");
clearPendingSend(store, "key-2");
check(unansweredSend([hello], "s1", store, now)?.key === "key-1", "an older reply does not clear a newer message");
clearPendingSend(store, "key-1");
check(unansweredSend([hello], "s1", store, now) === null, "an answered message is forgotten");

console.log(`audit fixes: ${passed} checks passed.`);
