import { useEffect, useState, useRef } from "react";
import {
  crm,
  downloadCSV,
  isoDay,
  period,
  sentence,
  SITE_NOTES,
  type Span,
  type Metric,
  type Report,
} from "../../services/crm";
import { formatAdminShortDateTime } from "./adminFormat";
import { useLiveRequests } from "./useLiveRequests";

const paths = {
  open: "M3 5h18v14H3z M3 9h18 M7 7h.1",
  click: "M3 3l7 18 3-7 7-3L3 3z M14 14l6 6 M13 3V1 M19 6l2-2",
  chat: "M21 14a5 5 0 0 1-5 5H8l-5 3V9a6 6 0 0 1 6-6h6a6 6 0 0 1 6 6z M8 9h8 M8 13h5",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  user: "M15 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M3 21v-2a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v2 M18 4a4 4 0 0 1 0 7 M20 14a6 6 0 0 1 2 5",
  globe: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M2 12h20 M12 2q-9 10 0 20 9-10 0-20",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2",
  save: "M12 3v12m-5-5 5 5 5-5M3 15v4q0 2 2 2h14q2 0 2-2v-4",
};
function Icon({ name }: { name: keyof typeof paths }) {
  return (
    <svg
      width="17"
      height="17"
      viewBox="0 0 24 24"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      fill="none"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}

export function Dates({
  value,
  onChange,
  all = true,
}: {
  value: Span;
  onChange: (r: Span) => void;
  all?: boolean;
}) {
  const custom = value.preset === "Custom";
  return (
    <div className="crm-flex crm-dates">
      <div className="crm-segment" role="group" aria-label="Reporting dates in India">
        {["Today", "Yesterday", "Last 7 days", "Last 30 days", "Custom", ...(all ? ["All records"] : [])].map(
          (x) => (
            <button type="button" key={x} aria-pressed={value.preset === x} onClick={() => onChange(period(x))}>
              {x}
            </button>
          ),
        )}
      </div>
      {custom && (
        <>
          <label>
            From{" "}
            <input
              type="date"
              max={value.dateTo}
              value={value.dateFrom}
              onChange={(e) => e.target.value && onChange({ ...value, dateFrom: e.target.value })}
            />
          </label>
          <label>
            To{" "}
            <input
              type="date"
              min={value.dateFrom}
              max={isoDay()}
              value={value.dateTo}
              onChange={(e) => e.target.value && onChange({ ...value, dateTo: e.target.value })}
            />
          </label>
        </>
      )}
      <small>Indian time (IST)</small>
    </div>
  );
}

const LINE = { opened: "Opened", chats: "Chatted", leads: "New leads" };
const number = (n: number) => n.toLocaleString("en-IN");
function Chart({ report, leads = false }: { report: Report; leads?: boolean }) {
  const [point, setPoint] = useState<number | null>(null);
  const series = report.series;
  const hourly = report.start.slice(0, 10) === isoDay(0, Date.parse(report.end) - 1);
  const showOpens =
    !!report.tracking_since && report.tracking && Date.parse(report.tracking_since) < Date.parse(report.end);
  const sets: (keyof Pick<Metric, "leads" | "opened" | "chats">)[] = leads
    ? ["leads"]
    : showOpens
      ? ["opened", "chats"]
      : ["chats"];
  const max = Math.max(4, ...series.flatMap((r) => sets.map((k) => r[k])));
  const top = Math.ceil(max / 4) * 4;
  const label = (x: Metric) =>
    hourly ? x.label.slice(11) + ":00" : x.label.slice(8, 10) + "/" + x.label.slice(5, 7);
  const row = point === null ? null : series[point];
  const gap = 100 / Math.max(1, series.length - 1);
  const known = (m: Metric) =>
    showOpens &&
    Date.parse(m.label.replace(" ", "T") + ":00:00+05:30") + (hourly ? 3600000 : 86400000) >
      Date.parse(report.tracking_since!);
  const describe = (x: Metric) =>
    label(x) +
    " · " +
    sets.map((k) => LINE[k] + " " + (k === "opened" && !known(x) ? "—" : number(x[k]))).join(" · ");
  return (
    <section className="crm-panel crm-chart">
      <div className="crm-line">
        <h2>{leads ? "New leads" : hourly ? "Activity by hour" : "Activity by day"}</h2>
        <div className="crm-flex">
          {sets.map((k) => (
            <span key={k} className={"crm-legend " + k}>
              {k === "leads" ? number(report.total.leads) + " records" : LINE[k]}
            </span>
          ))}
        </div>
      </div>
      <div
        className="crm-plot"
        onPointerLeave={() => setPoint(null)}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setPoint(
            Math.max(
              0,
              Math.min(series.length - 1, Math.round(((e.clientX - r.left) / r.width) * (series.length - 1))),
            ),
          );
        }}
      >
        {[0, 1, 2, 3, 4].map((i) => (
          <div className="crm-tick" key={i} style={{ bottom: i * 25 + "%" }}>
            <span>{number((i * top) / 4)}</span>
          </div>
        ))}
        <svg
          aria-label={leads ? "New leads trend" : "Chat sessions and opens"}
          role="img"
          width="100%"
          height="100%"
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
        >
          <defs>
            <linearGradient id="crm-shade" x2="0" y2="1">
              <stop stopColor="var(--sru-sky)" stopOpacity=".22" />
              <stop offset="1" stopColor="var(--sru-sky)" stopOpacity=".01" />
            </linearGradient>
          </defs>
          {sets.map((k) => {
            const values = series
              .map((x, i) => ({ x: i * gap, y: 100 - (x[k] * 100) / top, r: x }))
              .filter((p) => k !== "opened" || known(p.r));
            if (!values.length) return null;
            const line = values.map((p) => p.x + "," + p.y).join(" ");
            return (
              <g key={k}>
                {k !== "chats" && (
                  <polygon points={values[0].x + ",100 " + line + " 100,100"} fill="url(#crm-shade)" />
                )}
                {values.length === 1 && (
                  <line
                    x1={values[0].x}
                    x2={values[0].x + 0.01}
                    y1={values[0].y}
                    y2={values[0].y}
                    strokeLinecap="round"
                    vectorEffect="non-scaling-stroke"
                    stroke={k === "chats" ? "var(--crm-green)" : "var(--sru-sky)"}
                    strokeWidth="6"
                  />
                )}
                <polyline
                  vectorEffect="non-scaling-stroke"
                  points={line}
                  fill="none"
                  strokeLinejoin="round"
                  stroke={k === "chats" ? "var(--crm-green)" : "var(--sru-sky)"}
                  strokeWidth="2.6"
                />
              </g>
            );
          })}
        </svg>
        {series.map(
          (x, i) =>
            (i === 0 ||
              i === series.length - 1 ||
              (series.length === 24
                ? i % 6 === 0
                : [1, 2, 3].some(
                    (n) => series.length >= 5 && i === Math.round((n * (series.length - 1)) / 4),
                  ))) && (
              <small key={i} style={{ left: i * gap + "%" }}>
                {label(x)}
              </small>
            ),
        )}
        {row && <span className="crm-marker" style={{ left: (point || 0) * gap + "%" }} />}
      </div>
      <details>
        <summary>{row ? describe(row) : "View chart data"}</summary>
        <div className="crm-scroll">
          <table>
            <thead>
              <tr>
                <th>{hourly ? "Hour · IST" : "Date"}</th>
                {sets.map((k) => (
                  <th key={k}>{LINE[k]}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {series.map((s) => (
                <tr key={s.label}>
                  <th scope="row">{label(s)}</th>
                  {sets.map((k) => (
                    <td key={k}>{k === "opened" && !known(s) ? "—" : number(s[k])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}

const groups = {
  host: "Website",
  placement: "Placement",
  surface: "Channel",
  page: "Page",
  campaign: "Campaign",
  source: "UTM source",
  medium: "UTM medium",
  landing: "Landing site",
  referral: "Referrer",
};
const keys = ["opened", "clicked", "chats", "leads"] as const;
const labels = ["Opened", "Clicked", "Chatted", "New leads"];
const cards = [
  ["open", "Opened", "Visits", "One visit with a visible, ready chat. Reopens count once."],
  [
    "click",
    "Clicked",
    "Visits with action",
    "Visits with a deliberate in-chat click. Launcher clicks are separate.",
  ],
  [
    "chat",
    "Chatted",
    "Browser sessions",
    "Browser sessions that sent a message, including resumed conversations.",
  ],
  ["pulse", "Active now", "Messaged in 5 min", "Sessions that sent a message in the last five minutes today."],
  [
    "user",
    "New leads",
    "Lead records",
    "New lead records. Repeat enquiries merged into an existing lead are separate.",
  ],
] as const;
type Target = "leads" | "chats" | "agent" | "follow-ups" | "sources";
export type Navigate = (
  tab: Target,
  options?: { website?: string; owner?: string; queue?: string; active?: boolean; span?: Span },
) => void;

function Attention({ adminKey, report, go }: { adminKey: string; report: Report; go: Navigate }) {
  const { requests } = useLiveRequests(adminKey);
  const rows = [
    ["pulse", "Waiting now", requests.length, () => go("agent")],
    ["clock", "Reminders due", report.work.due, () => go("leads", { queue: "due" })],
    ["user", "Unassigned leads", report.work.unassigned, () => go("leads", { owner: "unassigned" })],
    ["chat", "Open callback questions", report.work.pending, () => go("follow-ups")],
  ] as const;
  return (
    <section className="crm-panel crm-attention">
      <h2>Needs attention today</h2>
      {rows.map(([icon, title, value, fn]) => (
        <button key={title} onClick={fn}>
          <span className="crm-symbol">
            <Icon name={icon} />
          </span>
          {title}
          <strong>{value}</strong>
          <span aria-hidden>›</span>
        </button>
      ))}
    </section>
  );
}

export function Admissions({
  adminKey,
  mode,
  go,
  range,
}: {
  adminKey: string;
  mode: "today" | "sources" | "students";
  go: Navigate;
  range?: Span;
}) {
  const [selected, setSelected] = useState<Span>(period);
  const today = mode === "today",
    student = mode === "students";
  const { dateFrom, dateTo } = range || selected;
  const [group, setGroup] = useState("host");
  const [host, setHost] = useState("");
  const [detail, setDetail] = useState(-1);
  const [tick, setTick] = useState(0);
  const [failure, setFailure] = useState("");
  const [result, setResult] = useState<{ query: string; data: Report }>();
  const query = "report?" + new URLSearchParams({ start: dateFrom, end: dateTo, group, host }).toString();
  const report = result?.query === query ? result.data : null;
  const [limit, setLimit] = useState(10);
  const sequence = useRef(0);
  useEffect(() => {
    if (!dateFrom || !dateTo) return;
    let pending = false;
    const controller = new AbortController();
    const fetchReport = () => {
      if (document.hidden || pending) return;
      const seq = ++sequence.current;
      if (today && dateFrom !== isoDay()) {
        setSelected(period());
        return;
      }
      pending = true;
      crm<Report>(adminKey, query, undefined, "GET", controller.signal)
        .then((data) => {
          if (!controller.signal.aborted && sequence.current === seq) {
            setResult({ query, data });
            setFailure("");
          }
        })
        .catch((e) => {
          if (!controller.signal.aborted) setFailure(e.message);
        })
        .finally(() => {
          pending = false;
        });
    };
    fetchReport();
    const timer = window.setInterval(fetchReport, 30000);
    document.addEventListener("visibilitychange", fetchReport);
    return () => {
      clearInterval(timer);
      controller.abort();
      document.removeEventListener("visibilitychange", fetchReport);
    };
  }, [adminKey, query, tick, dateFrom, dateTo, today]);

  if (!dateFrom || !dateTo) return null;
  const totals = report?.total;
  const tracked =
    !!report?.tracking_since && report.tracking && Date.parse(report.tracking_since) < Date.parse(report.end);
  const partial = tracked && Date.parse(report!.tracking_since!) > Date.parse(report!.start);
  // Opens and clicks always carry a website, so a row without one has none to show.
  const count = (m: Metric, k: (typeof keys)[number]) =>
    (!tracked || (m.label in SITE_NOTES && !m[k])) && (k === "opened" || k === "clicked") ? "—" : number(m[k]);
  function exportReport(r: Report) {
    const rows = (data: Metric[], series = false) =>
      data.map((m) => {
        const trackedHere =
          tracked &&
          (!series ||
            Date.parse(m.label.replace(" ", "T") + ":00:00+05:30") +
              (dateFrom === dateTo ? 3600000 : 86400000) >
              Date.parse(r.tracking_since!));
        return [
          m.label,
          ...keys.map((k) => (!trackedHere && (k === "opened" || k === "clicked") ? "—" : count(m, k))),
          m.conversations,
          m.messages,
          trackedHere ? m.clicks : "—",
          m.callbacks,
          m.visits,
        ];
      });
    const headings = [
      ...labels,
      "Conversations",
      "Student messages",
      "Total clicks",
      "Callback leads",
      "Campus visit leads",
    ];
    downloadCSV("sru-buddy-" + group + "_" + dateFrom + "_" + dateTo + "_IST", [
      [
        "From",
        dateFrom,
        "To",
        dateTo,
        "IST",
        host || "All sites",
        tracked ? (partial ? "Partial tracking" : "Tracked") : "Not tracked",
      ],
      ["Period", ...headings],
      ...rows([r.total]),
      ["Contact permitted", r.work.permitted],
      ["Launcher clicks", tracked ? r.total.launcher_clicks : "—"],
      ["Visit funnel", "Opened", "Sent message", "New lead"],
      [
        "Same visit",
        ...(["opened", "chatted", "converted"] as const).map((k) => (tracked ? r.funnel[k] : "—")),
      ],
      ["Activity", ...headings],
      ...rows(r.series, true),
      [groups[group as keyof typeof groups], ...headings],
      ...rows(r.sources),
      ["Action", "Clicks"],
      ...r.actions.map((a) => [sentence(a.label), a.clicks]),
    ]);
  }
  return (
    <div className="crm-stack">
      {!student && (
        <div className="crm-line">
          {today ? (
            <div>
              <h2>Admissions overview</h2>
              <small>
                {report ? "Updated " + formatAdminShortDateTime(report.as_of) + " IST" : "Today · IST"}
              </small>
            </div>
          ) : (
            <Dates
              value={selected}
              all={false}
              onChange={(v) => {
                setSelected(v);
                setLimit(10);
              }}
            />
          )}
          <div className="crm-flex">
            <button className="crm-quiet" onClick={() => setTick((i) => i + 1)}>
              Refresh
            </button>
            <button
              className="admin-btn-primary"
              disabled={!report || !!failure}
              onClick={() => report && exportReport(report)}
            >
              <Icon name="save" />
              {today ? "Export today" : "Export CSV"}
            </button>
          </div>
        </div>
      )}
      {failure && (
        <div className="crm-panel" role="alert">
          {report ? "Showing previous results. " : ""}
          {failure}{" "}
          <button className="crm-quiet" onClick={() => setTick((i) => i + 1)}>
            Retry
          </button>
        </div>
      )}
      {!report && !failure && (
        <div role="status" className="crm-panel">
          Loading activity…
        </div>
      )}
      {report &&
        totals &&
        (student ? (
          <Chart report={report} leads />
        ) : (
          <>
            {!today && (
              <div className="crm-flex">
                <label>
                  Break down by{" "}
                  <select
                    value={group}
                    onChange={(e) => {
                      setGroup(e.target.value);
                      setLimit(10);
                    }}
                  >
                    {Object.entries(groups).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
                {host && (
                  <button
                    className="crm-quiet"
                    onClick={() => {
                      setHost("");
                      setGroup("host");
                    }}
                  >
                    {host} ×
                  </button>
                )}
                <small>Updated {formatAdminShortDateTime(report.as_of)} IST</small>
              </div>
            )}
            <div className="crm-kpis">
              {cards.map(([icon, label, sub], i) => {
                if (!today && i === 3) return null;
                const value = [
                  count(totals, "opened"),
                  count(totals, "clicked"),
                  number(totals.chats),
                  number(totals.active),
                  number(totals.leads),
                ][i];
                return (
                  <button
                    className="crm-panel"
                    key={icon}
                    aria-pressed={detail === i}
                    onClick={() => setDetail(i === detail ? -1 : i)}
                  >
                    <span className="crm-flex">
                      <span className="crm-symbol">
                        <Icon name={icon} />
                      </span>
                      {label}
                    </span>
                    <strong>{value}</strong>
                    <small>{sub}</small>
                  </button>
                );
              })}
            </div>
            {(!tracked || partial) && (
              <small role="status">
                {partial ? "Partial data. " : "Opens and clicks not tracked for this period. "}
                {report.tracking_since &&
                  "First recorded event " + formatAdminShortDateTime(report.tracking_since) + " IST."}
              </small>
            )}
            {detail >= 0 && (
              <section className="crm-panel crm-line">
                <div>
                  <h2>{cards[detail][1]}</h2>
                  {cards[detail][3]}
                  <p>
                    {
                      [
                        tracked
                          ? totals.opens +
                            " total opens · " +
                            totals.automatic +
                            " automatic · " +
                            totals.launcher_clicks +
                            " launcher clicks"
                          : "Tracking unavailable",
                        report.actions.map((r) => sentence(r.label) + " " + r.clicks).join(" · ") ||
                          "No actions recorded",
                        totals.conversations +
                          " conversations · " +
                          totals.messages +
                          " student messages · " +
                          totals.replies +
                          " replies",
                        totals.live + " with a visible chat and recent heartbeat",
                        totals.callbacks +
                          " callbacks · " +
                          totals.visits +
                          " visit requests · " +
                          report.work.permitted +
                          " with contact permission" +
                          (!host ? " · " + report.work.repeats + " repeat enquiries" : ""),
                      ][detail]
                    }
                  </p>
                </div>
                {detail >= 2 && (
                  <button
                    className="crm-quiet"
                    onClick={() =>
                      go(detail === 4 ? "leads" : "chats", {
                        website: host,
                        span: selected,
                        active: detail === 3,
                      })
                    }
                  >
                    View {detail === 4 ? "students" : "chats"} →
                  </button>
                )}
              </section>
            )}
            <div className="crm-split">
              <Chart report={report} />
              {today ? (
                <Attention report={report} adminKey={adminKey} go={go} />
              ) : (
                <section className="crm-panel">
                  <h2>Visit conversion</h2>
                  {!tracked ? (
                    <p>Visit tracking unavailable for these dates.</p>
                  ) : (
                    <>
                      {(["opened", "chatted", "converted"] as const).map((k, i) => (
                        <div className="crm-funnel" key={k}>
                          <div className="crm-line">
                            <span>{["Opened chat", "Sent a message", "Became a lead"][i]}</span>
                            <strong>{report.funnel[k]}</strong>
                          </div>
                          <progress max={report.funnel.opened || 1} value={report.funnel[k]} />
                        </div>
                      ))}
                      <small>
                        {report.funnel.opened
                          ? ((100 * report.funnel.converted) / report.funnel.opened).toFixed(1) +
                            "% opened to lead"
                          : "No linked opens"}{" "}
                        · Same visit, in order
                      </small>
                      <p>
                        Launcher · {report.funnel.seen} seen → {report.funnel.launched} clicked →{" "}
                        {report.funnel.discovered} opened
                      </p>
                    </>
                  )}
                </section>
              )}
            </div>
            <section className="crm-panel">
              <div className="crm-line">
                <h2>Where visits came from</h2>
                {today && (
                  <button className="crm-quiet" onClick={() => go("sources")}>
                    All sources →
                  </button>
                )}
              </div>
              <div className="crm-source crm-head">
                <span>{groups[group as keyof typeof groups]}</span>
                {labels.map((l) => (
                  <span key={l}>{l}</span>
                ))}
              </div>
              {!report.sources.length && <p className="crm-empty">No activity in this period.</p>}
              {report.sources.slice(0, limit).map((r) => (
                <div key={r.label}>
                  <div className="crm-source">
                    <span className="crm-site">
                      <span className="crm-symbol">
                        <Icon name="globe" />
                      </span>
                      <span>
                      {group === "host" ? (
                        <button
                          onClick={() => {
                            if (today) go("leads", { website: r.label });
                            else {
                              setHost(r.label);
                              setGroup("placement");
                            }
                          }}
                        >
                          {r.label}
                        </button>
                      ) : (
                        r.label
                      )}
                      {SITE_NOTES[r.label] && <small>{SITE_NOTES[r.label]}</small>}
                      </span>
                    </span>
                    {keys.map((k, i) => (
                      <span key={k} data-title={labels[i]}>
                        {group === "host" && (i === 2 || i === 3) ? (
                          <button
                            onClick={() =>
                              go(i === 2 ? "chats" : "leads", { website: r.label, span: selected })
                            }
                          >
                            {count(r, k)}
                          </button>
                        ) : (
                          count(r, k)
                        )}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
              {report.sources.length > limit && (
                <button className="crm-quiet" onClick={() => setLimit(limit + 25)}>
                  Show more
                </button>
              )}
              <small>A session can appear in several hours or sources. The total counts it once.</small>
            </section>
            {!today && (
              <section className="crm-panel">
                <h2>Action clicks</h2>
                {!report.actions.length && <p>No tracked clicks yet.</p>}
                {report.actions.map((a) => (
                  <div className="crm-action" key={a.label}>
                    <span>{sentence(a.label)}</span>
                    <progress max={totals.clicks || 1} value={a.clicks} />
                    <b>{a.clicks}</b>
                  </div>
                ))}
              </section>
            )}
          </>
        ))}
    </div>
  );
}
