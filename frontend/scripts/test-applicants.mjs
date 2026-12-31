import assert from "node:assert/strict";
import { admissionAnswer, latestFeesByApplicant, outdatedForApplicant } from "../src/utils/messageActions.ts";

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
// Where the chat offers to register with the university (docs/126): under the newest fee, or a newer answer that names
// the university's form. Never under a "what if", an approved Why SRU answer or something the student typed.
const answer = (id, content, more = {}) => ({id, role: "assistant", content, ...more});
const priceOf = (id, program_key, applicant, scenario) =>
  answer(id, "The fee", {cards: [{type: "fee_tuition", data: {program_key, applicant, scenario}}]});
const form = answer("form", "Apply at https://admission.sru.edu.in/ today");
assert.equal(admissionAnswer([]), null);
assert.equal(admissionAnswer([answer("a", "Hello"), {...form, role: "user"}]), null);
assert.equal(admissionAnswer([{...form, protected: true}]), null);
assert.deepEqual(admissionAnswer([form, answer("b", "Anything else?")]), {id: "form", program: undefined, forSelf: true});
const mine = priceOf("mine", "btech_cse");
assert.deepEqual(admissionAnswer([form, mine]), {id: "mine", program: "btech_cse", forSelf: true});
assert.deepEqual(admissionAnswer([mine, form]), {id: "form", program: "btech_cse", forSelf: true});
assert.deepEqual(admissionAnswer([mine, priceOf("his", "mba", "son")]), {id: "his", program: "mba", forSelf: false});
assert.deepEqual(admissionAnswer([mine, priceOf("try", "mba", "self", true)]), {id: "mine", program: "btech_cse", forSelf: true});
// Another course's price leaves this one current; new marks for the same course do not.
const priced = (id, program, snapshot_id) => ({id, cards: [{type: "fee_tuition", data: {snapshot_id, program}}]});
const prices = [priced("a", "B.Tech CSE", "a"), priced("b", "B.Tech CSE", "b"), priced("c", "MBA", "c")];
assert.deepEqual(prices.map(m => outdatedForApplicant(m, latestFeesByApplicant(prices))), [true, false, false]);
assert.equal(latestFeesByApplicant(prices).get("self"), prices[2]);
console.log("Applicant fee cards: 20 checks passed");
