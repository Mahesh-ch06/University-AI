/**
 * Helpers for the widget's plain answers (15 Dec 2026, docs/101 Phase 4). Components are in WidgetPlainCards.tsx.
 *
 * In the widget, a card is either
 *  - dropped, when the reply's text already says everything it shows (WIDGET_TEXT_ONLY), or
 *  - turned into a plain table in the chat's one table style (widgetMarkdown), when it holds facts the text leaves
 *    out (the library's hours and figures, the programme comparison).
 * The placement guide shares the same disclosure and full-size viewer on both surfaces.
 * Older saved placement cards include headline figures and an optional offers table inside the disclosure.
 */

/** Cards whose facts the reply already gives in words (checked against the backend replies that send them). */
export const WIDGET_TEXT_ONLY = new Set([
  "hostel_facilities", // the hostel replies list rooms, dining and safety
  "campus_tour", // the about-SRU / why-SRU replies are built from the same facts
  "agent_plan", // the steps the fee agent took: the fee card that follows is the answer
  "programs_offered", // renders nothing on any surface
]);

/** True only inside the embeddable widget. The full-page chat (srubuddy.in, docs/112) borrows the widget's look
 * (data-surface="widget") but, like the full website before it, keeps every card: data-layout="page". */
export function isWidgetSurface(): boolean {
  if (typeof document === "undefined") return false;
  const ds = document.documentElement?.dataset;
  return ds?.surface === "widget" && ds?.layout !== "page";
}

const cell = (v: unknown) =>
  String(v ?? "")
    .replace(/\|/g, "/")
    .replace(/\s*\n+\s*/g, " ")
    .trim() || "—";

const table = (head: string[], rows: string[][]) =>
  [`| ${head.join(" | ")} |`, `| ${head.map(() => "---").join(" | ")} |`, ...rows.map((r) => `| ${r.join(" | ")} |`)].join(
    "\n",
  );

/** The comparison as one markdown table (one row per programme), rendered like every other table in the chat. */
export function comparisonMarkdown(card: any): string {
  const columns: any[] = Array.isArray(card?.columns) ? card.columns : [];
  if (!columns.length) return "";
  const hasEligibility = columns.some((c) => c?.eligibility);
  const head = ["Programme", "Focus", "Career paths", "Labs", ...(hasEligibility ? ["Eligibility & duration"] : []), "Key edge"];
  const rows = columns.map((c) => [
    `**${cell(c?.name)}**`,
    cell(c?.focus),
    cell(c?.careers),
    cell(c?.labs),
    ...(hasEligibility ? [cell(c?.eligibility)] : []),
    cell(c?.key_advantage),
  ]);
  return table(head, rows);
}

/** The library card's hours and figures as one two-column table, then its e-resources and services in lines. */
export function libraryMarkdown(card: any): string {
  const hours: any[] = Array.isArray(card?.hours) ? card.hours : [];
  const stats: any[] = Array.isArray(card?.stats) ? card.stats : [];
  const hourRows = hours.filter((h) => h?.label && h?.value).map((h) => ({ label: String(h.label), value: cell(h.value) }));
  const statRows: string[][] = [];
  for (const s of stats.filter((x) => x?.label && x?.value)) {
    // "Reading Hall open till 10 PM (100 seats)" repeats the Reading Hall hours: keep only its note, on that row
    const same = hourRows.find((h) => String(s.label).toLowerCase().startsWith(h.label.toLowerCase()));
    if (same) {
      if (s.note) same.value = `${same.value} (${cell(s.note)})`;
      continue;
    }
    statRows.push([cell(s.label), s.note ? `${cell(s.value)} (${cell(s.note)})` : cell(s.value)]);
  }
  const rows = [...hourRows.map((h) => [cell(h.label), h.value]), ...statRows];
  if (!rows.length) return "";
  const parts = [table(["Library", "Details"], rows)];
  const eres: string[] = Array.isArray(card?.eresources) ? card.eresources.filter(Boolean) : [];
  if (eres.length) parts.push(`**E-resources:** ${eres.map(cell).join(", ")}`);
  const services: string[] = Array.isArray(card?.services) ? card.services.filter(Boolean) : [];
  if (services.length) parts.push(`**Services:** ${services.map(cell).join(", ")}`);
  if (card?.source) parts.push(`*Source: ${cell(card.source)}*`);
  return parts.join("\n\n");
}

const topOffers = (card: any) =>
  (Array.isArray(card?.top_mnc_offers) ? card.top_mnc_offers : [])
    .filter((m: any) => m?.company && Number(m?.offers) > 0)
    .sort((a: any, b: any) => Number(b.offers) - Number(a.offers))
    .slice(0, 5);

/** The offers by company (the part of the placement card the text does not give), university-reported. Shown under
 * the poster. */
export function placementMarkdown(card: any): string {
  const top = topOffers(card);
  if (!top.length) return "";
  return [
    "**Most offers by company** (as reported by SRU)",
    table(["Company", "Offers"], top.map((m: any) => [cell(m.company), Number(m.offers).toLocaleString("en-IN")])),
  ].join("\n\n");
}

/** The answer already names the companies with their offer counts (the recruiters reply): the table would repeat it. */
export function textHasOffers(card: any, answer: string): boolean {
  const top = topOffers(card);
  return top.length > 0 && top.every((m: any) => answer.includes(String(m.company)) && answer.includes(String(m.offers)));
}

/** The poster's three headline figures, university-reported: offers, paid internships and recruiters (the reply
 * itself gives the average and highest packages, so they are not repeated here). */
export function posterStats(card: any): { value: string; label: string }[] {
  const stats: any[] = (Array.isArray(card?.stats) ? card.stats : []).filter((s: any) => s?.value && s?.label);
  const wanted = [/offers/i, /internships?/i, /recruiters?/i];
  const picked = wanted
    .map((re) => stats.find((s) => re.test(String(s.label))))
    .filter(Boolean) as any[];
  return (picked.length === wanted.length ? picked : stats.slice(0, 3)).map((s) => ({
    value: cell(s.value),
    label: cell(s.label),
  }));
}

/** What the poster shows, in words, for a screen reader: the highest package of each of the three years. */
export function posterAlt(card: any): string {
  const stars: any[] = (Array.isArray(card?.superstars) ? card.superstars : []).filter((s: any) => s?.package && s?.company);
  const base = card?.image_alt || card?.title || "SR University placement highlights";
  if (!stars.length) return String(base);
  const years = stars.map((s) => `${s.package} at ${s.company}${s.year ? ` (${s.year})` : ""}${s.name ? `, ${s.name}` : ""}`);
  return `${base}: highest packages ${years.join("; ")}`;
}

/** A card the widget shows as a plain table: its markdown ("" = nothing to show); null = not one of them. */
export function widgetMarkdown(card: any): string | null {
  switch (card?.type) {
    case "comparison":
      return comparisonMarkdown(card);
    case "library_showcase":
      return libraryMarkdown(card);
    default:
      return null;
  }
}

/** The cards a reply shows on this surface: the widget drops the ones its text already covers. The placement
 * poster always stays (it is the picture of what the text says); its offers table is marked to be left out only when
 * the reply already lists every company with its offers. */
export function surfaceCards<T extends { type?: string } | null | undefined>(cards: T[], answer = ""): T[] {
  if (!isWidgetSurface()) return cards;
  return cards
    .filter((c: any) => {
      const type = String(c?.type || "");
      if (WIDGET_TEXT_ONLY.has(type)) return false;
      const md = widgetMarkdown(c);
      return md === null || md !== "";
    })
    .map((c: any) =>
      c?.type === "placement_highlights" && textHasOffers(c, answer) ? ({ ...c, offers_in_text: true } as T) : c,
    );
}

/** The admissions numbers and links, the same for the card and the plain buttons. */
export function admissionsContact(d: any) {
  const admissionsNum = d?.phone || "833 100 3030";
  const rawDigits = String(admissionsNum).replace(/\D/g, "");
  const admissionsClean = rawDigits.length >= 10 ? rawDigits.slice(-10) : "8331003030";
  const rawWa = d?.whatsapp || "";
  const whatsappUrl = rawWa
    ? rawWa.replace(/wa\.me\/\+?[\d\s-]+/g, `wa.me/91${admissionsClean}`)
    : `https://wa.me/91${admissionsClean}?text=${encodeURIComponent("Hi, I have a question about SR University admissions.")}`;
  return { admissionsNum, admissionsClean, whatsappUrl };
}
