import assert from "node:assert/strict";
import { applicationFee, latestFeesByApplicant, outdatedForApplicant } from "../src/utils/messageActions.ts";

function fee(id, applicant, snapshot_id, scenario = false, type = "fee_tuition") {
  return {id, cards: [{type, data: {snapshot_id, applicant, scenario}}]};
}
const son = fee("1", "son", "one");
const daughter = fee("2", "daughter", "different");
const alternative = fee("3", "son", "alt", true);
const schedule = fee("4", "son", "one", false, "fee_schedule");
const personal = fee("5", undefined, "legacy");
const messages = [son, daughter, alternative, schedule, personal];
const latest = latestFeesByApplicant(messages);
assert.equal(latest.size, 3);
assert.equal(latest.get("son"), schedule);
assert.equal(latest.get("daughter"), daughter);
assert.equal(latest.get("self"), personal);
for (const msg of messages) assert.equal(outdatedForApplicant(msg, latest), false);
const updated = latestFeesByApplicant([...messages, fee("6", "son", "changed")]);
assert.deepEqual(messages.map(m => outdatedForApplicant(m, updated)), [true, false, false, true, false]);
assert.equal(applicationFee(alternative.cards[0]), false);
assert.equal(applicationFee(daughter.cards[0]), false);
assert.equal(applicationFee(personal.cards[0]), true);
assert.equal(applicationFee(fee("7", "self", "try", true).cards[0]), false);
// Another course's price leaves this one current; new marks for the same course do not.
const priced = (id, program, snapshot_id) => ({id, cards: [{type: "fee_tuition", data: {snapshot_id, program}}]});
const prices = [priced("a", "B.Tech CSE", "a"), priced("b", "B.Tech CSE", "b"), priced("c", "MBA", "c")];
assert.deepEqual(prices.map(m => outdatedForApplicant(m, latestFeesByApplicant(prices))), [true, false, false]);
assert.equal(latestFeesByApplicant(prices).get("self"), prices[2]);
console.log("Applicant fee cards: 16 checks passed");
