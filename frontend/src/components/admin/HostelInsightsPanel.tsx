import { useCallback, useEffect, useState } from "react";
import { fetchHostelInsights, type HostelInsights } from "../../services/api";
import { TILE_NAMES } from "../../data/homeStates";
import "./HostelInsights.css";

/**
 * Tile positions for a schematic map of India (column, row). Each state / UT is one equal tile, placed roughly
 * where it lies, so small states stay readable and no boundary is drawn (no disputed or inexact borders).
 */
const TILES: Record<string, [number, number]> = {
  JK: [2, 0], LA: [3, 0],
  PB: [1, 1], HP: [2, 1], UK: [3, 1],
  CH: [1, 2], HR: [2, 2], DL: [3, 2], UP: [4, 2], BR: [5, 2], SK: [6, 2], AS: [7, 2], AR: [8, 2],
  GJ: [0, 3], RJ: [1, 3], MP: [2, 3], CG: [3, 3], JH: [4, 3], WB: [5, 3], ML: [6, 3], NL: [7, 3], MN: [8, 3],
  DH: [0, 4], MH: [1, 4], TG: [2, 4], OD: [3, 4], TR: [6, 4], MZ: [7, 4],
  GA: [1, 5], KA: [2, 5], AP: [3, 5],
  LD: [1, 6], KL: [2, 6], TN: [3, 6], PY: [4, 6], AN: [6, 6],
};
type Range = { dateFrom: string; dateTo: string };

function isoDay(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function lastDays(n: number): Range {
  const to = new Date();
  const from = new Date();
  from.setDate(to.getDate() - (n - 1));
  return { dateFrom: isoDay(from), dateTo: isoDay(to) };
}

/** Admin: Hostel Interest & Regional Insights (docs/74). Real data only: unique students, one per mobile number. */
export function HostelInsightsPanel({
  adminKey,
  refreshToken,
  onFilterState,
}: {
  adminKey: string;
  refreshToken: number;
  onFilterState?: (state: string) => void;
}) {
  const [range, setRange] = useState<Range>({ dateFrom: "", dateTo: "" });
  const [data, setData] = useState<HostelInsights | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!adminKey) return;
    setLoading(true);
    try {
      setData(await fetchHostelInsights(adminKey, range));
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Could not load hostel insights");
    } finally {
      setLoading(false);
    }
  }, [adminKey, range]);

  useEffect(() => {
    const timer = window.setTimeout(load, 0);
    return () => window.clearTimeout(timer);
  }, [load, refreshToken]);

  useEffect(() => {
    // new students arrive while the dashboard is open: refresh every minute while the tab is visible
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, 60000);
    return () => window.clearInterval(id);
  }, [load]);

  const counts = new Map((data?.by_state || []).map((r) => [r.code, r.count]));
  const max = Math.max(1, ...(data?.by_state || []).map((r) => r.count));
  const top = (data?.by_state || []).slice(0, 8);
  const inIndia = (data?.telangana || 0) + (data?.other_states || 0);
  const tgShare = inIndia ? Math.round((100 * (data?.telangana || 0)) / inIndia) : 0;
  const quick = [
    { label: "7 days", range: lastDays(7) },
    { label: "30 days", range: lastDays(30) },
    { label: "All time", range: { dateFrom: "", dateTo: "" } },
  ];

  return (
    <section className="hi-panel" aria-labelledby="hi-title">
      <div className="hi-head">
        <div>
          <h3 id="hi-title" className="hi-title">Hostel Interest &amp; Regional Insights</h3>
          <p className="hi-sub">Unique students who confirmed they plan to stay in the hostel, by home state.</p>
        </div>
        <div className="hi-range" role="group" aria-label="Date range">
          {quick.map((q) => (
            <button
              key={q.label}
              type="button"
              className={`hi-chip ${q.range.dateFrom === range.dateFrom && q.range.dateTo === range.dateTo ? "is-on" : ""}`}
              onClick={() => setRange(q.range)}
            >
              {q.label}
            </button>
          ))}
          <label className="hi-date">
            <span>From</span>
            <input type="date" value={range.dateFrom} max={range.dateTo || undefined}
              onChange={(e) => setRange((r) => ({ ...r, dateFrom: e.target.value }))} />
          </label>
          <label className="hi-date">
            <span>To</span>
            <input type="date" value={range.dateTo} min={range.dateFrom || undefined}
              onChange={(e) => setRange((r) => ({ ...r, dateTo: e.target.value }))} />
          </label>
        </div>
      </div>

      {error && (
        <div className="hi-error" role="alert">
          {error}{" "}
          <button type="button" className="hi-chip" onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}

      <div className="admin-metrics-grid hi-metrics" aria-busy={loading}>
        <Metric title="Hostel-interested students" value={data?.total_interested} caption="Unique, by mobile number" />
        <Metric title="From Telangana" value={data?.telangana} caption="Home state Telangana" />
        <Metric title="Other states / UTs" value={data?.other_states} caption="Moving from another state" />
        <Metric title="Outside India" value={data?.outside_india} caption="International students" />
        <Metric title="States represented" value={data?.states_represented} caption="States and UTs" />
        <Metric title="Not provided" value={data?.not_provided} caption="Skipped or not asked yet" />
        <Metric
          title="State completion rate"
          value={data ? `${data.completion_rate}%` : undefined}
          caption="Interested students who gave a state"
        />
      </div>

      {data && data.total_interested === 0 ? (
        <p className="hi-empty">No hostel-interested students in this period yet.</p>
      ) : (
        <div className="hi-grid">
          <div className="hi-card">
            <h4 className="hi-card-title">State distribution</h4>
            <div className="hi-map" role="list" aria-label="Students by home state (schematic map)">
              {Object.entries(TILES).map(([code, [col, row]]) => {
                const n = counts.get(code) || 0;
                const level = n === 0 ? 0 : Math.max(1, Math.ceil((4 * n) / max));
                return (
                  <button
                    key={code}
                    type="button"
                    role="listitem"
                    className={`hi-tile lvl-${level}`}
                    style={{ gridColumn: col + 1, gridRow: row + 1 }}
                    title={`${TILE_NAMES[code]}: ${n} student${n === 1 ? "" : "s"}`}
                    aria-label={`${TILE_NAMES[code]}: ${n} student${n === 1 ? "" : "s"}`}
                    onClick={() => onFilterState?.(TILE_NAMES[code])}
                  >
                    <span className="hi-tile-code">{code}</span>
                    {n > 0 && <span className="hi-tile-n">{n}</span>}
                  </button>
                );
              })}
            </div>
            <p className="hi-note">Schematic tile map: one tile per state / UT, placed by region. Select a tile to filter the leads below.</p>
          </div>

          <div className="hi-card">
            <h4 className="hi-card-title">Top states</h4>
            {top.length === 0 ? (
              <p className="hi-empty">No home states given yet.</p>
            ) : (
              <ul className="hi-bars">
                {top.map((r) => (
                  <li key={r.state} className="hi-bar-row">
                    <span className="hi-bar-label">{r.state}</span>
                    <span className="hi-bar-track" aria-hidden="true">
                      <span className="hi-bar-fill" style={{ width: `${(100 * r.count) / max}%` }} />
                    </span>
                    <span className="hi-bar-n">{r.count}</span>
                  </li>
                ))}
              </ul>
            )}

            <h4 className="hi-card-title hi-split-title">Telangana vs out-of-state</h4>
            <div className="hi-split" role="img"
              aria-label={`Telangana ${data?.telangana || 0}, other states ${data?.other_states || 0}`}>
              <span className="hi-split-tg" style={{ width: `${tgShare}%` }} />
              <span className="hi-split-out" style={{ width: `${inIndia ? 100 - tgShare : 0}%` }} />
            </div>
            <div className="hi-split-legend">
              <span><i className="dot dot-tg" /> Telangana {data?.telangana ?? 0}</span>
              <span><i className="dot dot-out" /> Other states {data?.other_states ?? 0}</span>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

function Metric({ title, value, caption }: { title: string; value: number | string | undefined; caption: string }) {
  return (
    <div className="metric-box">
      <span className="metric-title">{title}</span>
      <span className="metric-num num-indigo">{value ?? "—"}</span>
      <span className="metric-caption">{caption}</span>
    </div>
  );
}
