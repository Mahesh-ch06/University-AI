/** An answer's markdown as one line of plain text, for lists. */
export function plainPreview(text: string): string {
  return (text || "")
    .replace(/\*\*|__|`|#{1,6}\s/g, "")
    .replace(/^\s*[-*•]\s+/gm, "")
    .replace(/\|/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/* Dates in the admin dashboard use the Indian day-month-year order (20 Dec 2026), never the browser's default. */
export function formatAdminDate(value: string | null | undefined): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short", year: "numeric" });
}

/** "2026-12-23" as "23 Dec" for chart ends and "23 Dec 2026" for a range. */
export function plainDay(day: string, year = false): string {
  const d = new Date(day + "T00:00:00Z");
  if (Number.isNaN(d.getTime())) return day;
  return d.toLocaleDateString("en-IN", { timeZone: "UTC", day: "numeric", month: "short", ...(year && { year: "numeric" }) });
}

export function formatAdminTime(value: string | null | undefined): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" });
}

/* "20 Dec, 06:23 am" for the small "given on" lines in a cell. The time keeps a no-break space so "am" never ends up
   alone on the next line of a narrow column. */
export function formatAdminShortDateTime(value: string | null | undefined): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const day = d.toLocaleDateString("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short" });
  const time = d.toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" }).replace(/\s+/g, "\u00a0");
  return `${day}, ${time}`;
}
