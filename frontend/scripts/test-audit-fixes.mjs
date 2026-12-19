import assert from "node:assert/strict";
import {
  FOLLOWUP_COOLDOWN_TURNS,
  clearFollowupCooldown,
  decrementFollowupCooldown,
  getFollowupCooldownRemaining,
  isFollowupSuppressed,
  startFollowupCooldown,
} from "../src/utils/followupCooldown.ts";
import { stripObsoleteFormPrompt } from "../src/utils/stripFormPrompt.ts";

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

// 1. Cooldown lifecycle: 5 turns decrement -> expires after 5 turns
const store = makeStore();
check(getFollowupCooldownRemaining(store) === 0, "fresh store starts at 0 cooldown");
check(!isFollowupSuppressed("offer-1", false, store), "fresh store does not suppress offer");

startFollowupCooldown(FOLLOWUP_COOLDOWN_TURNS, store);
check(getFollowupCooldownRemaining(store) === 5, "cooldown starts at 5 turns");
check(isFollowupSuppressed("offer-2", false, store), "non-callback offer suppressed during cooldown");
check(!isFollowupSuppressed("offer-2", true, store), "explicit callback_only offer bypasses cooldown");

for (let expected = 4; expected >= 1; expected--) {
  const rem = decrementFollowupCooldown(store);
  check(rem === expected, `cooldown decrements to ${expected}`);
  check(isFollowupSuppressed(`offer-turn-${expected}`, false, store), `still suppressed at ${expected}`);
}
check(decrementFollowupCooldown(store) === 0, "5th turn expires cooldown to 0");
check(!isFollowupSuppressed("offer-after", false, store), "offer allowed again after 5 turns");

// 2. Clear cooldown on new session / restore
startFollowupCooldown(5, store);
clearFollowupCooldown(store);
check(getFollowupCooldownRemaining(store) === 0, "clearFollowupCooldown resets counter");
check(!isFollowupSuppressed("offer-after-reset", false, store), "offer allowed immediately after reset");

// 3. Stale form prompt stripping preserves useful university info
const fallback = "No problem — feel free to keep asking.";
const mixed =
  "B.Tech CSE at SR University is a 4-year programme with 60+ recruiters. " +
  "To see fee or scholarship details, add your 10-digit mobile number in the form below. " +
  "You can choose **Not now** and keep chatting about eligibility or campus life.";
const cleanedMixed = stripObsoleteFormPrompt(mixed, fallback);
check(cleanedMixed.includes("B.Tech CSE at SR University"), "useful programme info is preserved");
check(!/form below/i.test(cleanedMixed), "obsolete form-below sentence is removed");
check(!/not now/i.test(cleanedMixed), "obsolete Not now sentence is removed");

const gateOnly =
  "To see fee or scholarship details, add your 10-digit mobile number in the form below. " +
  "You can choose **Not now** and keep chatting about eligibility or campus life.";
const cleanedGateOnly = stripObsoleteFormPrompt(gateOnly, fallback);
check(cleanedGateOnly === fallback, "gate-only reply falls back to localized text");

const normalReply = "SR University is ranked 91st in NIRF Engineering.";
check(stripObsoleteFormPrompt(normalReply, fallback) === normalReply, "non-form reply is untouched");

console.log(`audit fixes: ${passed} checks passed.`);
