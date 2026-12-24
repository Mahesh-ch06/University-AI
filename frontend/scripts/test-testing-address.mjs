// srubuddy.in/testing=1 opens the version under test; every other address stays on the live one (docs/119).
//   node scripts/test-testing-address.mjs
import assert from "node:assert/strict";
import { testingAddress } from "../src/utils/testingAddress.ts";

const at = (address, base = "/") => testingAddress(new URL(address), base);
const opens = {
  "https://srubuddy.in/testing=1": "/testing/",
  "https://srubuddy.in/testing=1/": "/testing/",
  "https://srubuddy.onrender.com//testing=1": "/testing/",
  "https://srubuddy.in/?testing=1": "/testing/",
  "https://srubuddy.in/?mode=widget&testing=1": "/testing/?mode=widget",
  "https://srubuddy.in/testing=1?utm_source=x#staff": "/testing/?utm_source=x#staff",
};
const stays = [
  "https://srubuddy.in/", "https://srubuddy.in/?mode=widget", "https://srubuddy.in/widget", "https://srubuddy.in/#staff",
  "https://srubuddy.in/?testing=0", "https://srubuddy.in/testing", "https://srubuddy.in/testing=10",
  // The version under test itself, and the live page shown there when no version is set: never a loop.
  "https://srubuddy.in/testing/", "https://srubuddy.in/testing/?testing=1", "https://srubuddy.in/testing/?mode=widget",
];
for (const [address, there] of Object.entries(opens)) assert.equal(at(address), there, address);
for (const address of stays) assert.equal(at(address), null, address);
// The version under test shows /testing=1 too and contains the same code: it never sends itself away.
for (const address of [...Object.keys(opens), ...stays]) assert.equal(at(address, "/testing/"), null, `under test: ${address}`);

console.log(`testing address: ${2 * (Object.keys(opens).length + stays.length)} checks passed.`);
