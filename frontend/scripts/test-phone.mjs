// A pasted mobile number (GATE-09): every supported way to write it gives the same ten digits, anything else is refused.
//   node scripts/test-phone.mjs       The server's rule is checked against the same list by backend/tests/test_phone_rule.py
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { cleanPhone } from "../src/utils/phone.ts";

const cases = JSON.parse(readFileSync(new URL("./phoneCases.json", import.meta.url), "utf8"));
for (const text of cases.accepted) assert.equal(cleanPhone(text), "9876543210", `accepted: ${text}`);
for (const [text, number] of Object.entries(cases.other_numbers)) assert.equal(cleanPhone(text), number, `read whole: ${text}`);
for (const text of cases.refused) assert.equal(cleanPhone(text), null, `refused: ${text}`);

console.log(`phone rule: ${cases.accepted.length + Object.keys(cases.other_numbers).length + cases.refused.length} checks passed.`);
