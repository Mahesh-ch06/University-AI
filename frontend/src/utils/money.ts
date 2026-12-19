export function money(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") {
    const sign = value < 0 ? "− " : "";
    return `${sign}₹${Math.abs(Math.round(value)).toLocaleString("en-IN")}`;
  }
  const text = String(value).trim();
  return text.startsWith("-") ? `− ${text.slice(1)}` : text;
}
