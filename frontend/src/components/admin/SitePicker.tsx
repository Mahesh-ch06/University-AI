import { crm } from "../../services/crm";
import { useFresh } from "./useFresh";

/** The websites the chats and leads came from, as choices: a typed address had to match exactly. */
export function SitePicker({
  adminKey,
  value,
  onChange,
}: {
  adminKey: string;
  value: string;
  onChange: (site: string) => void;
}) {
  // Without an answer the chosen site stays selectable, and the list below reports a lost connection.
  const { data: sites = [] } = useFresh("sites", (signal) => crm<string[]>(adminKey, "sites", undefined, "GET", signal));
  return (
    <select className="admin-select" aria-label="Website" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All websites</option>
      {[...new Set([...sites, value])].filter(Boolean).map((site) => (
        <option key={site}>{site}</option>
      ))}
    </select>
  );
}
