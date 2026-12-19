import { useEffect, useMemo, useState } from "react";
import {
  exportLanguageInsights,
  fetchLanguageInsights,
  type LanguageInsightFilters,
  type LanguageInsights,
} from "../../services/api";
import { LANGUAGES, languageByCode } from "../../i18n";
import { HOME_STATE_NAMES } from "../../data/homeStates";
import "./LanguageInsights.css";

/* Admin: Language & Regional Insights (docs/75). Real database rows only, nothing estimated.
   Explicit choices (what students picked) and automatic detection (what their messages looked like) are always
   shown apart. Language is never used to infer anything else about a student. */

function isoDay(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

function lastDays(n: number) {
  const to = new Date();
  const from = new Date();
  from.setDate(to.getDate() - (n - 1));
  return { dateFrom: isoDay(from), dateTo: isoDay(to) };
}

const SERIES = ["var(--li-series-1)", "var(--li-series-2)", "var(--li-series-3)", "var(--li-series-4)"];

function Bars({ rows, unit, empty }: { rows: { label: string; native?: string; value: number }[]; unit: string; empty: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const total = rows.reduce((a, r) => a + r.value, 0) || 1;
  if (!rows.length) return <p className="li-empty">{empty}</p>;
  return (
    <ul className="li-bars">
      {rows.map((r) => (
        <li key={r.label} className="li-bar-row" title={`${r.label}: ${r.value} ${unit} (${Math.round((100 * r.value) / total)}%)`}>
          <span className="li-bar-label">
            {r.label}
            {r.native && r.native !== r.label && <span className="li-bar-native"> · {r.native}</span>}
          </span>
          <span className="li-bar-track" aria-hidden="true">
            <span className="li-bar-fill" style={{ width: `${(100 * r.value) / max}%` }} />
          </span>
          <span className="li-bar-value">
            {r.value} <span className="li-bar-share">{Math.round((100 * r.value) / total)}%</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Split({ a, b, labelA, labelB }: { a: number; b: number; labelA: string; labelB: string }) {
  const total = a + b;
  if (!total) return <p className="li-empty">No explicit choices in this range yet.</p>;
  const pa = Math.round((100 * a) / total);
  return (
    <div className="li-split">
      <div className="li-split-bar" role="img" aria-label={`${labelA} ${a} (${pa}%), ${labelB} ${b} (${100 - pa}%)`}>
        {a > 0 && <span className="li-split-a" style={{ flexGrow: a }} />}
        {b > 0 && <span className="li-split-b" style={{ flexGrow: b }} />}
      </div>
      <div className="li-split-legend">
        <span><i className="li-key li-key-a" />{labelA} <b>{a}</b> <span className="li-bar-share">{pa}%</span></span>
        <span><i className="li-key li-key-b" />{labelB} <b>{b}</b> <span className="li-bar-share">{100 - pa}%</span></span>
      </div>
    </div>
  );
}

/** The element's width in CSS pixels, so the chart is drawn at its real size (text never scales with it). */
function useWidth<T extends HTMLElement>(fallback: number) {
  const [el, setEl] = useState<T | null>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const w = Math.round(entries[0]?.contentRect.width || 0);
      if (w > 0) setWidth(w);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return [setEl, width] as const;
}

function Trend({ data }: { data: LanguageInsights["trend"] }) {
  const [hovered, setHover] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);
  const [wrapRef, wrapWidth] = useWidth<HTMLDivElement>(560);
  const totals = new Map<string, number>();
  data.forEach((d) => Object.entries(d.languages).forEach(([k, v]) => totals.set(k, (totals.get(k) || 0) + v)));
  const top = [...totals.entries()].sort((a, b) => b[1] - a[1]).slice(0, 3).map(([k]) => k);
  const series = [...top, ...(totals.size > top.length ? ["other"] : [])];
  const points = data.map((d) => {
    const row: Record<string, number> = {};
    series.forEach((s) => {
      row[s] = s === "other"
        ? Object.entries(d.languages).filter(([k]) => !top.includes(k)).reduce((a, [, v]) => a + v, 0)
        : d.languages[s] || 0;
    });
    return { date: d.date, row };
  });
  const hover = hovered !== null && points[hovered] ? hovered : null;
  if (!points.length) return <p className="li-empty">No chat turns in this range.</p>;
  const W = Math.max(320, wrapWidth), H = 180, L = 32, R = 14, T = 10, B = 22;
  const max = Math.max(1, ...points.flatMap((p) => Object.values(p.row)));
  const x = (i: number) => L + (points.length === 1 ? (W - L - R) / 2 : (i * (W - L - R)) / (points.length - 1));
  const y = (v: number) => T + (H - T - B) * (1 - v / max);
  const name = (s: string) => (s === "other" ? "Other" : languageByCode(s)?.name || s);

  return (
    <div className="li-trend">
      <div className="li-legend">
        {!asTable && series.map((s, i) => (
          <span key={s}><i className="li-key" style={{ background: SERIES[i] }} />{name(s)}{points.length === 1 && " " + points[0].row[s]}</span>
        ))}
        <button type="button" className="li-link" onClick={() => setAsTable((v) => !v)}>
          {asTable ? "Show chart" : "Show table"}
        </button>
      </div>
      {asTable ? (
        <div className="li-table-wrap">
          <table className="li-table">
            <thead><tr><th>Date</th>{series.map((s) => <th key={s}>{name(s)}</th>)}</tr></thead>
            <tbody>
              {points.map((p) => (
                <tr key={p.date}><td>{p.date}</td>{series.map((s) => <td key={s}>{p.row[s]}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="li-svg-wrap" ref={wrapRef}>
          <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} className="li-svg" role="img"
            aria-label="Chat turns per day by reply language" onMouseLeave={() => setHover(null)}>
            {[...new Set([0, Math.round(max / 2), max])].map((f) => (
              <g key={f}>
                <line x1={L} x2={W - R} y1={y(f)} y2={y(f)} className="li-grid" />
                <text x={L - 6} y={y(f) + 4} className="li-axis" textAnchor="end">{f}</text>
              </g>
            ))}
            {series.map((s, i) => (
              <polyline key={s} fill="none" stroke={SERIES[i]} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
                points={points.map((p, j) => `${x(j)},${y(p.row[s])}`).join(" ")} />
            ))}
            {series.map((s, i) => (
              <circle key={s} cx={x(points.length - 1)} cy={y(points[points.length - 1].row[s])}
                r={3} fill={SERIES[i]} className="li-dot" />
            ))}
            <text x={L} y={H - 4} className="li-axis">{points[0].date}</text>
            {points.length > 1 && <text x={W - R} y={H - 4} className="li-axis" textAnchor="end">{points[points.length - 1].date}</text>}
            {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={T} y2={H - B} className="li-cross" />}
            {hover !== null && series.map((s, i) => (
              <circle key={s} cx={x(hover)} cy={y(points[hover].row[s])} r={4} fill={SERIES[i]} className="li-dot" />
            ))}
            {points.map((p, j) => (
              <rect key={p.date} x={x(j) - (W - L - R) / Math.max(1, points.length - 1) / 2} y={T}
                width={(W - L - R) / Math.max(1, points.length - 1)} height={H - T - B} fill="transparent"
                onMouseEnter={() => setHover(j)} />
            ))}
          </svg>
          {hover !== null && (
            <div className="li-tip" style={{ left: `clamp(72px, ${(100 * x(hover)) / W}%, 100% - 72px)` }} role="status">
              <b>{points[hover].date}</b>
              {series.map((s, i) => (
                <span key={s}><i className="li-key" style={{ background: SERIES[i] }} />{name(s)}: {points[hover].row[s]}</span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function LanguageInsightsPanel({ adminKey, refreshToken }: { adminKey: string; refreshToken: number }) {
  const [filters, setFilters] = useState<LanguageInsightFilters>({ ...lastDays(30), language: "all", homeState: "all" });
  const [data, setData] = useState<LanguageInsights | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [exporting, setExporting] = useState(false);
  const [retry, setRetry] = useState(0);
  const [loadedKey, setLoadedKey] = useState("");
  const key = `${JSON.stringify(filters)}|${refreshToken}|${retry}`;
  const loading = Boolean(adminKey) && loadedKey !== key;

  useEffect(() => {
    if (!adminKey) return;
    let alive = true;
    fetchLanguageInsights(adminKey, filters)
      .then((d) => {
        if (!alive) return;
        setData(d);
        setError(null);
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : "Could not load language insights");
      })
      .finally(() => {
        if (alive) setLoadedKey(key);
      });
    return () => {
      alive = false;
    };
  }, [adminKey, filters, key]);

  const quick = [
    { label: "7 days", range: lastDays(7) },
    { label: "30 days", range: lastDays(30) },
    { label: "All time", range: { dateFrom: "", dateTo: "" } },
  ];

  const states = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data?.by_state || []).filter((r) =>
      !q || r.state.toLowerCase().includes(q) || r.languages.some((l) => l.name.toLowerCase().includes(q)));
  }, [data, search]);

  const doExport = async () => {
    setExporting(true);
    try {
      const blob = await exportLanguageInsights(adminKey, filters);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "sru_language_insights.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setError("Could not export the CSV");
    } finally {
      setExporting(false);
    }
  };

  const named = (rows: { code: string; name: string; count: number }[]) =>
    rows.map((r) => ({ label: r.name, native: languageByCode(r.code)?.native, value: r.count }));

  return (
    <section className="li-panel hi-panel" aria-labelledby="li-title">
      <div className="hi-head">
        <div>
          <h3 id="li-title" className="hi-title">Language &amp; Regional Insights</h3>
          <p className="hi-sub">
            What students chose, kept apart from what was detected in their messages. Use it to reach students in their
            preferred language; never to judge anything else about them.
          </p>
        </div>
        <button type="button" className="hi-chip" onClick={doExport} disabled={exporting || !data}
          aria-label="Export language insights as CSV">
          {exporting ? "Exporting…" : "Export CSV"}
        </button>
      </div>

      <div className="li-filters" role="group" aria-label="Filters">
        {quick.map((q) => (
          <button key={q.label} type="button"
            className={`hi-chip ${q.range.dateFrom === filters.dateFrom && q.range.dateTo === filters.dateTo ? "is-on" : ""}`}
            onClick={() => setFilters((f) => ({ ...f, ...q.range }))}>
            {q.label}
          </button>
        ))}
        <label className="hi-date"><span>From</span>
          <input type="date" aria-label="Insights from date" value={filters.dateFrom} max={filters.dateTo || undefined}
            onChange={(e) => setFilters((f) => ({ ...f, dateFrom: e.target.value }))} />
        </label>
        <label className="hi-date"><span>To</span>
          <input type="date" aria-label="Insights to date" value={filters.dateTo} min={filters.dateFrom || undefined}
            onChange={(e) => setFilters((f) => ({ ...f, dateTo: e.target.value }))} />
        </label>
        <label className="hi-date"><span>Language</span>
          <select aria-label="Filter insights by language" value={filters.language} onChange={(e) => setFilters((f) => ({ ...f, language: e.target.value }))}>
            <option value="all">All languages</option>
            {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.name}</option>)}
          </select>
        </label>
        <label className="hi-date"><span>Home state</span>
          <select aria-label="Filter insights by state" value={filters.homeState} onChange={(e) => setFilters((f) => ({ ...f, homeState: e.target.value }))}>
            <option value="all">All states</option>
            <option value="not_provided">Not provided</option>
            {HOME_STATE_NAMES.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        {loading && <span className="li-loading" aria-live="polite">Loading…</span>}
      </div>

      {error && (
        <div className="hi-error" role="alert">
          {error} <button type="button" className="hi-chip" onClick={() => setRetry((n) => n + 1)}>Retry</button>
        </div>
      )}

      {data && (
        <>
          <div className="li-kpis">
            <div className="li-kpi"><span className="li-kpi-n">{data.explicit_users}</span><span className="li-kpi-l">Students who chose a language</span></div>
            <div className="li-kpi"><span className="li-kpi-n">{data.users_without_explicit}</span><span className="li-kpi-l">Chatting students without a choice</span></div>
            <div className="li-kpi"><span className="li-kpi-n">{data.active_users}</span><span className="li-kpi-l">Students who chatted</span></div>
            <div className="li-kpi"><span className="li-kpi-n">{data.total_changes}</span><span className="li-kpi-l">Preference changes</span></div>
          </div>

          <div className="li-grid2">
            <div className="li-block">
              <h4 className="li-h">Preferred languages <span className="li-tag is-explicit">Chosen by students</span></h4>
              <Bars rows={named(data.by_language)} unit="students" empty="No student has chosen a language in this range." />
            </div>
            <div className="li-block">
              <h4 className="li-h">Languages detected in messages <span className="li-tag is-auto">Automatic</span></h4>
              <Bars rows={named(data.detected_languages)} unit="students" empty="No detected messages in this range." />
            </div>
            <div className="li-block">
              <h4 className="li-h">Reply script <span className="li-tag is-explicit">Chosen</span></h4>
              <Split a={data.scripts.roman} b={data.scripts.native} labelA="English letters (Roman)" labelB="Native script" />
              <h4 className="li-h li-h-gap">Language mode <span className="li-tag is-explicit">Chosen</span></h4>
              <Split a={data.modes.auto} b={data.modes.locked} labelA="Adapt automatically" labelB="Locked language" />
            </div>
            <div className="li-block">
              <h4 className="li-h">Preference changes</h4>
              {data.changes.length ? (
                <ul className="li-changes">
                  {data.changes.map((c) => (
                    <li key={`${c.from}-${c.to}`}><span>{c.from_name} → {c.to_name}</span><b>{c.count}</b></li>
                  ))}
                </ul>
              ) : <p className="li-empty">No changes in this range.</p>}
              {Object.keys(data.change_sources).length > 0 && (
                <p className="li-note">
                  {Object.entries(data.change_sources).map(([k, v]) => `${v} via ${k === "chat" ? "the chat" : k}`).join(" · ")}
                </p>
              )}
            </div>
          </div>

          <div className="li-block">
            <h4 className="li-h">Reply languages over time <span className="li-tag is-auto">Chat turns</span></h4>
            <Trend data={data.trend} />
          </div>

          <div className="li-block">
            <div className="li-row-head">
              <h4 className="li-h">Language by home state <span className="li-tag is-explicit">Chosen, home state given by the student</span></h4>
              <input className="li-search" type="search" placeholder="Search state or language" value={search}
                onChange={(e) => setSearch(e.target.value)} aria-label="Search state or language" />
            </div>
            {states.length ? (
              <div className="li-table-wrap">
                <table className="li-table">
                  <thead><tr><th>Home state</th><th>Students</th><th>Preferred languages</th></tr></thead>
                  <tbody>
                    {states.map((r) => (
                      <tr key={r.state}>
                        <td>{r.state}</td>
                        <td>{r.total}</td>
                        <td>{r.languages.map((l) => `${l.name} ${l.count}`).join(", ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="li-empty">No rows match.</p>}
          </div>
        </>
      )}
    </section>
  );
}
