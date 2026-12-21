// Checks for the widget's plain answers (src/components/widgetSurface.ts, docs/101 Phase 4).
//   npm run test:surface
// 1. The full website keeps every card; the widget drops only the cards its text already covers.
// 2. The comparison and the library become plain markdown tables with every fact kept.
// 3. The placement card always stays, as the poster with three headline figures and the offers-by-company table
//    (16 Dec 2026).
import assert from "node:assert/strict";
import {
  WIDGET_TEXT_ONLY,
  admissionsContact,
  comparisonMarkdown,
  libraryMarkdown,
  placementMarkdown,
  posterAlt,
  posterStats,
  surfaceCards,
  widgetMarkdown,
} from "../src/components/widgetSurface.ts";

let passed = 0;
const ok = (cond, label) => {
  assert.ok(cond, label);
  passed++;
};
const setSurface = (surface) => {
  globalThis.document = { documentElement: { dataset: surface ? { surface } : {} } };
};

const comparison = {
  type: "comparison",
  title: "Comparison: B.Tech CSE (Core) vs B.Tech CSE (AI & ML)",
  columns: [
    { name: "B.Tech CSE (Core)", focus: "Algorithms | Systems", careers: "SDE,\nCloud", labs: "Systems Lab", key_advantage: "Versatility" },
    { name: "B.Tech CSE (AI & ML)", focus: "Machine learning", careers: "ML Engineer", labs: "CAIDL", key_advantage: "AI roles" },
  ],
};
const library = {
  type: "library_showcase",
  stats: [
    { value: "53,111", label: "Books", note: "10,129 titles" },
    { value: "10 PM", label: "Reading Hall open till", note: "100 seats" },
    { value: "84", label: "Digital library systems", note: "Plus Wi-Fi" },
  ],
  hours: [
    { label: "Weekdays", value: "8 AM – 8 PM" },
    { label: "Reading Hall", value: "8 AM – 10 PM" },
  ],
  eresources: ["IEEE Xplore", "J-Gate"],
  services: ["RFID issue and return", "Book bank"],
  source: "University Library Profile 2025-26",
};
const placement = {
  type: "placement_highlights",
  title: "Three Consecutive Years of Excellence in Highest Packages & Internships",
  stats: [
    { label: "Total Job Offers", value: "1,300+" },
    { label: "Paid Internships", value: "3,500+" },
    { label: "Average Package", value: "₹8–8.5 LPA" },
    { label: "Highest Monthly Stipend", value: "₹1.25L / mo" },
    { label: "Recruiters", value: "150+" },
  ],
  superstars: [
    { name: "B. Shiva Krishna", company: "Microsoft", package: "51 LPA", year: "2024" },
    { name: "Kencha Bhavana", company: "Amazon", package: "46.38 LPA", year: "2025" },
    { name: "Mohammed Akramuddin", company: "ServiceNow", package: "49.30 LPA", year: "2026" },
  ],
  top_mnc_offers: [
    { company: "Cognizant", offers: 165 },
    { company: "Accenture", offers: 254 },
    { company: "Brakes India", offers: 66 },
    { company: "Capgemini", offers: 57 },
    { company: "Virtusa", offers: 48 },
    { company: "Wipro", offers: 12 },
  ],
};
const kept = ["fee_plan", "calculate_fee", "programme_catalogue", "video_recommendations", "event_highlights", "details_form"].map(
  (type) => ({ type }),
);
const dropped = [...WIDGET_TEXT_ONLY].map((type) => ({ type }));
const all = [...kept, ...dropped, comparison, library, placement];

// --- 1. which cards each surface shows ----------------------------------------------------------------------------
setSurface(null);
ok(surfaceCards(all).length === all.length, "the full website keeps every card");
// The full-page chat (docs/112) borrows the widget's look but keeps every card, like the full website before it.
globalThis.document = { documentElement: { dataset: { surface: "widget", layout: "page" } } };
ok(surfaceCards(all).length === all.length, "the full-page chat keeps every card");
setSurface("widget");
const shown = surfaceCards(all, "SRU reports an average engineering package of ₹8–8.5 LPA.");
for (const c of kept) ok(shown.includes(c), `the widget keeps ${c.type}`);
for (const c of dropped) ok(!shown.includes(c), `the widget leaves out ${c.type}`);
ok(shown.includes(comparison) && shown.includes(library), "the comparison and the library stay (as tables)");
ok(shown.includes(placement), "the placement poster stays");
ok(surfaceCards([placement]).length === 1, "the placement poster stays whatever the reply says");
ok(!surfaceCards([placement], "SRU reports an average engineering package of ₹8–8.5 LPA.")[0].offers_in_text, "the offers table shows under the record reply");
const listed = "Most offers came from Accenture (254), Cognizant (165), Brakes India (66), Capgemini (57), Virtusa (48).";
const recruiters = surfaceCards([placement], listed);
ok(recruiters.length === 1 && recruiters[0].offers_in_text === true, "the poster stays under the recruiters reply, its table is not repeated");
ok(placement.offers_in_text === undefined, "the card itself is not changed");
ok(widgetMarkdown(placement) === null, "the placement card is a picture, not a table");
ok(!surfaceCards([{ type: "comparison", columns: [] }]).length, "an empty comparison shows nothing");

// --- 2. the tables ------------------------------------------------------------------------------------------------
const cmp = comparisonMarkdown(comparison).split("\n");
ok(cmp.length === 4, "comparison: header, rule and one row per programme");
ok(cmp[0] === "| Programme | Focus | Career paths | Labs | Key edge |", "comparison: no eligibility column without data");
ok(cmp[2].includes("Algorithms / Systems") && cmp[2].includes("SDE, Cloud"), "comparison: pipes and line breaks are made safe");
ok(cmp[2].startsWith("| **B.Tech CSE (Core)** |"), "comparison: the programme name leads its row");
ok(
  comparisonMarkdown({ columns: [{ name: "X", eligibility: "Min 55%" }] }).includes("Eligibility & duration"),
  "comparison: the eligibility column appears when given",
);

const lib = libraryMarkdown(library);
ok(lib.includes("| Weekdays | 8 AM – 8 PM |"), "library: the hours are kept");
ok(lib.includes("| Reading Hall | 8 AM – 10 PM (100 seats) |"), "library: the Reading Hall seats join its hours row");
ok(!lib.includes("open till"), "library: the Reading Hall is not listed twice");
ok(lib.includes("| Books | 53,111 (10,129 titles) |") && lib.includes("84 (Plus Wi-Fi)"), "library: every figure is kept");
ok(lib.includes("**E-resources:** IEEE Xplore, J-Gate"), "library: the e-resources are listed");
ok(lib.includes("**Services:** RFID issue and return, Book bank"), "library: the services are listed");
ok(lib.includes("Source: University Library Profile 2025-26"), "library: the source is named");

// --- the placement poster -----------------------------------------------------------------------------------------
const figures = posterStats(placement);
ok(figures.map((f) => f.value).join(" ") === "1,300+ 3,500+ 150+", "poster: offers, paid internships and recruiters");
ok(!figures.some((f) => /average|highest/i.test(f.label)), "poster: the packages the reply gives are not repeated");
ok(posterStats({ stats: [{ label: "A", value: "1" }, { label: "B", value: "2" }] }).length === 2, "poster: other figures when those are missing");
const alt = posterAlt(placement);
ok(["51 LPA at Microsoft (2024)", "46.38 LPA at Amazon (2025)", "49.30 LPA at ServiceNow (2026)"].every((t) => alt.includes(t)),
  "poster: the description names each year's highest package for a screen reader");
ok(posterAlt({}) === "SR University placement highlights", "poster: a plain description without data");
const offers = placementMarkdown(placement).split("\n");
ok(offers[0] === "**Most offers by company** (as reported by SRU)", "offers: the heading names the source");
ok(offers[2] === "| Company | Offers |", "offers: company and offers columns");
ok(offers[4] === "| Accenture | 254 |" && offers.length === 9, "offers: the top five, most offers first");
ok(!placementMarkdown(placement).includes("Wipro"), "offers: only five companies");
ok(placementMarkdown({}) === "", "offers: nothing without data");

ok(widgetMarkdown({ type: "fee_plan" }) === null, "other cards are not turned into tables");

// --- 3. the contact buttons ---------------------------------------------------------------------------------------
const c1 = admissionsContact({ phone: "833 100 3030" });
ok(c1.admissionsClean === "8331003030" && c1.whatsappUrl.startsWith("https://wa.me/918331003030"), "contact: WhatsApp uses the admissions number");
ok(admissionsContact({}).admissionsNum === "833 100 3030", "contact: the admissions number when none is given");

console.log(`widget surface: ${passed} checks passed`);
