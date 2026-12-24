// The staff console has its own address, crm.srubuddy.in (docs/118).
//   node scripts/test-console-address.mjs
import assert from "node:assert/strict";
import { followConsole, isCrmHost, movedConsole } from "../src/utils/consoleAddress.ts";

let passed = 0;
const same = (got, want, label) => {
  assert.equal(got, want, label);
  passed++;
};
const at = (address, base = "/") => movedConsole(new URL(address), base);

for (const host of ["crm.srubuddy.in", "CRM.srubuddy.in"]) same(isCrmHost(host), true, host);
for (const host of ["srubuddy.in", "www.srubuddy.in", "srubuddy.onrender.com", "localhost", "crm.srubuddy.in.evil.com", "acrm.srubuddy.in"])
  same(isCrmHost(host), false, host);

// The old link moves, with the tab or chat it opened. No old slug and nothing after "#" goes along.
same(at("https://srubuddy.in/#staff"), "https://crm.srubuddy.in/");
same(at("https://www.srubuddy.in/?admin=staff"), "https://crm.srubuddy.in/");
same(at("https://srubuddy.in/?tab=leads&admin=staff#staff"), "https://crm.srubuddy.in/?tab=leads");
same(at("https://srubuddy.in/?tab=chats&cid=abc#staff"), "https://crm.srubuddy.in/?tab=chats&cid=abc");
same(at("https://srubuddy.in/#staff?ticket=abc"), null, "a link from a staff email is finished where it was opened");
// These stay: the console itself, the second door, a developer's machine and the version under test.
for (const address of ["https://crm.srubuddy.in/", "https://srubuddy.onrender.com/#staff", "http://localhost:4174/#staff"])
  same(at(address), null, address);
same(at("https://srubuddy.in/#staff", "/testing/"), null, "under test");

// It goes there only once the new address answers, and only while the console is still open.
const went = [];
let probe;
globalThis.window = { location: { replace: (url) => went.push(url) } };
globalThis.Image = class {
  constructor() { probe = this; }
};
followConsole(null, () => true);
same(probe, undefined, "nothing to follow");
followConsole("https://crm.srubuddy.in/", () => false);
same(probe.src.startsWith("https://crm.srubuddy.in/favicon.svg?"), true, "asks the new address first");
probe.onload();
same(went.length, 0, "the console was closed meanwhile");
followConsole("https://crm.srubuddy.in/", () => true);
same(went.length, 0, "no answer yet");
probe.onload();
same(went.join(), "https://crm.srubuddy.in/");
followConsole("https://crm.srubuddy.in/", () => true);
const now = Date.now;
Date.now = () => now() + 5000;
probe.onload();
Date.now = now;
same(went.length, 1, "too late: someone may be typing by now");

console.log(`console address: ${passed} checks passed.`);
