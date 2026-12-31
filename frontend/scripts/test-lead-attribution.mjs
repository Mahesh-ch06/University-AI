// Where a lead came from (Dec 2026): the link the browser sends and what Admin > Leads shows.
//   node scripts/test-lead-attribution.mjs
import assert from "node:assert/strict";
import { cleanLink, mergeFirstTouch, readAttribution } from "../src/utils/attributionCore.ts";
import { capturedFrom, requestLabel, safeLink, shortLink } from "../src/components/admin/leadSource.ts";

let passed = 0;
function ok(cond, msg) {
  assert.ok(cond, msg);
  passed++;
}
function eq(actual, expected, msg) {
  assert.deepEqual(actual, expected, msg);
  passed++;
}

// 1. Links keep origin, path and campaign tags only
eq(cleanLink("https://sru.edu.in/admissions/?utm_source=google&phone=9876543210&utm_campaign=ug#apply"),
  "https://sru.edu.in/admissions/?utm_source=google&utm_campaign=ug", "personal query values and #fragment dropped");
eq(cleanLink("https://user:pass@sru.edu.in/fees"), "https://sru.edu.in/fees", "user and password dropped");
eq(cleanLink("javascript:alert(1)"), undefined, "javascript: is not a link");
eq(cleanLink("not a url"), undefined, "text is not a link");
ok(cleanLink(`https://sru.edu.in/${"a".repeat(2000)}`).length <= 1000, "links are at most 1,000 characters");

// 2. Full page: the page itself, the outside referrer, the campaign
const page = readAttribution(
  { href: "https://srubuddy.in/?utm_source=instagram&utm_medium=social", origin: "https://srubuddy.in",
    search: "?utm_source=instagram&utm_medium=social" },
  "https://www.instagram.com/p/abc?igsh=xyz",
);
eq(page, {
  channel: "page", page_url: "https://srubuddy.in/?utm_source=instagram&utm_medium=social",
  referrer: "https://www.instagram.com/p/abc", utm_source: "instagram", utm_medium: "social",
}, "full page attribution");
eq(readAttribution({ href: "https://srubuddy.in/", origin: "https://srubuddy.in", search: "" }, "https://srubuddy.in/x")
  .referrer, undefined, "a referrer on the same site is navigation, not a source");

// 3. Widget: the website page around the iframe (host_page), never the app itself
const hostPage = encodeURIComponent("https://sru.edu.in/admissions/btech?utm_campaign=ug2027");
const widget = readAttribution(
  { href: `https://srubuddy.in/?mode=widget&host_page=${hostPage}&host_ref=${encodeURIComponent("https://www.google.com/")}`,
    origin: "https://srubuddy.in", search: `?mode=widget&host_page=${hostPage}&host_ref=${encodeURIComponent("https://www.google.com/")}` },
  "https://sru.edu.in/admissions/btech",
);
eq(widget.channel, "widget", "widget channel");
eq(widget.page_url, "https://sru.edu.in/admissions/btech?utm_campaign=ug2027", "widget page is the website page");
eq(widget.referrer, "https://www.google.com/", "widget referrer is the website's referrer");
eq(widget.utm_campaign, "ug2027", "campaign read from the website page");

// 3b. An older copy of widget.js passes no page: the browser says which site holds the iframe, else nothing is claimed
const bare = { href: "https://srubuddy.in/?mode=widget", origin: "https://srubuddy.in", search: "?mode=widget" };
eq(readAttribution(bare, "", "https://admission.sru.edu.in"), { channel: "widget",
  page_url: "https://admission.sru.edu.in/" }, "site around the widget");
eq(readAttribution(bare, "", ""), { channel: "widget" }, "a site the browser hides is not guessed");
eq(readAttribution({ ...bare, search: `?mode=widget&host_page=${hostPage}` }, "", "https://sru.edu.in").page_url,
  "https://sru.edu.in/admissions/btech?utm_campaign=ug2027", "the page passed by widget.js wins");
eq(readAttribution({ href: "https://srubuddy.in/widget", origin: "https://srubuddy.in", search: "" },
  "https://www.google.com/"), { channel: "widget", page_url: "https://srubuddy.in/widget" },
  "the widget page opened as a normal page is its own page");

// 4. First touch: landing page, referrer and campaign of the visit are kept; the current page updates
const first = mergeFirstTouch(null, page);
eq(first.landing_url, page.page_url, "first page is the landing page");
const later = mergeFirstTouch(first, { channel: "page", page_url: "https://srubuddy.in/fees" });
eq(later.page_url, "https://srubuddy.in/fees", "current page updates");
eq(later.landing_url, page.page_url, "landing page kept");
eq(later.referrer, "https://www.instagram.com/p/abc", "first referrer kept");
eq(later.utm_source, "instagram", "first campaign kept");

// 5. Admin > Leads: Source pill
eq(requestLabel({ source: "chat_inquiry", metadata: { request_type: "callback" } }), "Callback request", "callback");
eq(requestLabel({ source: "chat_inquiry", metadata: { request_type: "campus_visit" } }), "Campus visit", "visit");
eq(requestLabel({ source: "chat_inquiry", metadata: { request_type: "registration" } }), "Registration", "registration");
eq(requestLabel({ source: "chat_inquiry", metadata: { request_type: "fee_enquiry" } }), "Fee details", "fee step");
eq(requestLabel({ source: "chat_inquiry", metadata: { request_type: "fee_enquiry", contact_form: "fee_calculator" } }),
  "Fee calculator", "fee calculator number");
eq(requestLabel({ source: "chat_inquiry", metadata: { request_type: "mobile_shared" } }), "Number saved", "number saved");
eq(requestLabel({ source: "scholarship_calculator", metadata: null }), "Fee calculator", "calculator lead");
eq(requestLabel({ source: "scholarship_calculator_callback" }), "Calculator callback", "calculator callback");
eq(requestLabel({ source: "chat_inquiry" }), "Chat", "older chat lead");

// 6. Admin > Leads: Captured from
const captured = capturedFrom({ metadata: { attribution: {
  page_url: "https://www.sru.edu.in/admissions/btech/", landing_url: "https://www.sru.edu.in/",
  referrer: "https://www.google.com/", channel: "widget" } } });
eq(captured.page?.href, "https://www.sru.edu.in/admissions/btech/", "page link");
eq(shortLink(captured.page), "sru.edu.in/admissions/btech", "short page text");
eq(captured.landing?.href, "https://www.sru.edu.in/", "landing page when different");
eq(captured.via, "Referred by google.com", "referrer named");
eq(capturedFrom({ metadata: { attribution: { page_url: "https://srubuddy.in/", utm_source: "facebook",
  utm_campaign: "dec" } } }).via, "facebook / dec", "campaign named first");
eq(capturedFrom({ metadata: { attribution: { page_url: "https://srubuddy.in/", channel: "widget" } } }).via,
  "Website chat button", "widget when nothing else");
eq(capturedFrom({ metadata: { attribution: { page_url: "javascript:alert(1)" } } }).page, null,
  "a javascript: page is never a link");
eq(capturedFrom({ metadata: {} }), { page: null, landing: null, via: null }, "older lead: nothing recorded");
eq(safeLink("data:text/html,hi"), null, "data: is never a link");
ok(shortLink(new URL(`https://sru.edu.in/${"b".repeat(80)}`)).length <= 42, "long links are shortened");

console.log(`lead attribution: all ${passed} checks passed.`);
