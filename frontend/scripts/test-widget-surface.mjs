// Checks for the widget's plain answers (src/components/widgetSurface.ts, docs/101 Phase 4).
//   npm run test:surface
// 1. The full website keeps every card; the widget drops only the cards its text already covers.
// 2. The comparison, the library and the offers by company become plain markdown tables with every fact kept.
// 3. The offers table is skipped when the reply already names each company with its offers.
import assert from "node:assert/strict";
import {
  WIDGET_TEXT_ONLY,
  admissionsContact,
  comparisonMarkdown,
  libraryMarkdown,
  placementMarkdown,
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
setSurface("widget");
const shown = surfaceCards(all, "The average package is 6 to 6.5 LPA.");
for (const c of kept) ok(shown.includes(c), `the widget keeps ${c.type}`);
for (const c of dropped) ok(!shown.includes(c), `the widget leaves out ${c.type}`);
ok(shown.includes(comparison) && shown.includes(library), "the comparison and the library stay (as tables)");
ok(shown.includes(placement), "the offers table stays under a reply without the offers");
const recruiters = "Most offers came from **Accenture (254), Cognizant (165), Brakes India (66), Capgemini (57), Virtusa (48)**.";
ok(!surfaceCards([placement], recruiters).length, "the offers table is skipped when the reply already lists them");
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

const pl = placementMarkdown(placement);
ok(pl.includes("as reported by SRU"), "offers: the figures are attributed to the university");
const order = ["Accenture", "Cognizant", "Brakes India", "Capgemini", "Virtusa"].map((c) => pl.indexOf(c));
ok(order.every((i, n) => i > 0 && (n === 0 || i > order[n - 1])), "offers: the top five, most offers first");
ok(!pl.includes("Wipro"), "offers: only the top five");

ok(widgetMarkdown({ type: "fee_plan" }) === null, "other cards are not turned into tables");

// --- 3. the contact buttons ---------------------------------------------------------------------------------------
const c1 = admissionsContact({ phone: "833 100 3030" });
ok(c1.admissionsClean === "8331003030" && c1.whatsappUrl.startsWith("https://wa.me/918331003030"), "contact: WhatsApp uses the admissions number");
ok(admissionsContact({}).admissionsNum === "833 100 3030", "contact: the admissions number when none is given");

console.log(`widget surface: ${passed} checks passed`);
