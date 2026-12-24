import { useEffect, useState } from "react";
import { crm } from "../../services/crm";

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
  const [sites, setSites] = useState<string[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    crm<string[]>(adminKey, "sites", undefined, "GET", controller.signal)
      .then(setSites)
      .catch(() => {}); // the list below still reports a lost connection, and the chosen site stays selectable
    return () => controller.abort();
  }, [adminKey]);
  return (
    <select className="admin-select" aria-label="Website" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">All websites</option>
      {[...new Set([...sites, value])].filter(Boolean).map((site) => (
        <option key={site}>{site}</option>
      ))}
    </select>
  );
}
