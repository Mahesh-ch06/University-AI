import { useEffect, useState } from "react";
import { loadQueue, record, type Action, type Dashboard, type FollowUp } from "../../services/followUps";
import { safeLocal } from "../../utils/safeStorage";
import "./FollowUps.css";

const labels = {
  open: "Open", unassigned: "Unassigned", assigned: "Assigned", waiting: "Awaiting university",
  ready: "Ready to call", reached: "Student reached", resolved: "Resolved", all: "All requests",
};
const counts = ["open", "unassigned", "waiting", "ready", "resolved"] as const;
const savedOwner = "sru_admin_counsellor_name";
const date = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" });

function age(start: string, end: string) {
  const minutes = Math.max(0, Math.floor((Date.parse(end) - Date.parse(start)) / 60000));
  return minutes < 60 ? minutes + "m" : minutes < 1440 ? Math.floor(minutes / 60) + "h " + minutes % 60 + "m"
    : Math.floor(minutes / 1440) + "d " + Math.floor(minutes % 1440 / 60) + "h";
}

type Save = (task: FollowUp, action: Action, owner?: string) => void;

function RequestRow({ task, now, save, busy }: { task: FollowUp; now: string; save: Save; busy: boolean }) {
  const [name, setName] = useState(() => task.owner || safeLocal.getItem(savedOwner) || "");
  const stage = task.resolved_at ? "resolved" : task.reached_at ? "reached" : task.replied_at ? "ready"
    : task.waiting_at ? "waiting" : task.owner ? "assigned" : "unassigned";
  const history = {
    Requested: task.created_at, Assigned: task.assigned_at, "Waiting since": task.waiting_at,
    "University replied": task.replied_at, "Student reached": task.reached_at, Resolved: task.resolved_at,
  };
  return <article>
    <div className="fu-line"><strong>{task.topic}</strong><span className={"fu-tag " + stage}>{labels[stage]}</span>
      <small>{task.resolved_at ? "Resolved in " : "Open for "}{age(task.created_at, task.resolved_at || now)}</small>
    </div>
    <p className="fu-question">{task.question}</p>
    <div className="fu-line"><strong>{task.name}</strong>
      {task.resolved_at ? "Ending in " + task.phone.slice(-4) : <a href={"tel:" + task.phone}>{task.phone}</a>}
      {task.language && <span>{task.language}</span>}
      {task.owner && <small>Assigned to {task.owner}</small>}
    </div>
    {!task.resolved_at && <fieldset disabled={busy}>
      <form className="fu-line" onSubmit={e => { e.preventDefault(); save(task, "assign", name.trim()); }}>
        <input aria-label="Counsellor name" placeholder="Counsellor name" list="fu-staff" maxLength={64}
          required value={name} onChange={e => setName(e.target.value)} />
        <button disabled={!/\p{L}/u.test(name) || name.trim() === task.owner}>{task.owner ? "Reassign" : "Assign"}</button>
      </form>
      <div className="fu-line">
        {stage === "assigned" && <button onClick={() => save(task, "wait")}>Await university</button>}
        {stage === "waiting" && <button onClick={() => save(task, "reply")}>University replied</button>}
        {(stage === "assigned" || stage === "ready") &&
          <button className="primary" onClick={() => save(task, "reach")}>Mark student reached</button>}
        {stage === "reached" && <button className="primary" onClick={() => save(task, "resolve")}>Resolve</button>}
      </div>
    </fieldset>}
    <details><summary>Activity (IST)</summary>
      {Object.entries(history).map(([label, time]) => time && <div key={label}>{label} · {date.format(new Date(time))}</div>)}
    </details>
  </article>;
}

export default function FollowUps({ adminKey }: { adminKey: string }) {
  const [status, setStatus] = useState("open");
  const [owner, setOwner] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Dashboard>();
  const [failed, setFailed] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const query = new URLSearchParams({ status, owner, page: String(page), size: "10" }).toString();

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;
    async function reload() {
      try {
        const result = await loadQueue(adminKey, query, signal);
        if (!signal.aborted) {
          setData(result);
          setFailed(false);
          if (page > 1 && !result.items.length) setPage(1);
        }
      } catch {
        if (!signal.aborted) { setFailed(true); setData(undefined); }
      } finally {
        if (!signal.aborted) timer = window.setTimeout(reload, 60000);
      }
    }
    void reload();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [query, adminKey, revision, page]);

  function refresh() {
    setFailed(false);
    setData(undefined);
    setRevision(n => n + 1);
  }
  function filter(value: string, staff = owner) {
    setStatus(value); setOwner(staff); setPage(1); setNotice(""); refresh();
  }
  async function save(task: FollowUp, action: Action, staff?: string) {
    setBusy(true);
    try {
      await record(adminKey, task, action, staff);
      if (staff) safeLocal.setItem(savedOwner, staff);
      setNotice(action === "resolve" ? "Request resolved." : "Request updated.");
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Unable to update this request.");
    } finally {
      setBusy(false); refresh();
    }
  }
  return <section className="fu" aria-label="Counsellor follow-ups">
    <div className="fu-line"><h2>Callback queue</h2>
      <button disabled={busy} onClick={refresh}>Refresh queue</button>
      {data && <small>Updated {date.format(new Date(data.as_of))} IST</small>}
    </div>
    <div role="status">{notice}</div>
    {failed ? <p role="alert">Couldn’t load the requests. Refresh the queue to try again.</p> : !data ?
      <p>Loading requests…</p> : <>
      <div className="fu-stats">{counts.map(k => <button key={k} aria-pressed={status === k}
        onClick={() => filter(k)}>{labels[k]}<b>{data.counts[k]}</b></button>)}</div>
      <div className="fu-panel">
        <div>
          <div className="fu-line">
            <select aria-label="Request status" value={status} onChange={e => filter(e.target.value)}>
              {Object.entries(labels).map(([v, text]) => <option key={v} value={v}>{text}</option>)}
            </select>
            <select aria-label="Filter by counsellor" value={owner} onChange={e => filter(status, e.target.value)}>
              <option value="">All counsellors</option>
              {Array.from(new Set([...data.owners, owner])).filter(Boolean).map(o => <option key={o}>{o}</option>)}
            </select>
            <datalist id="fu-staff">{data.owners.map(o => <option key={o}>{o}</option>)}</datalist>
            <small>{data.total} · Oldest first</small>
          </div>
          {!data.items.length && <p>No requests match these filters.</p>}
          {data.items.map(t => <RequestRow key={t.id + ":" + t.version} task={t} now={data.as_of} save={save} busy={busy} />)}
          {data.total > 10 && <div className="fu-line">
            <button disabled={page === 1} onClick={() => { setPage(page - 1); refresh(); }}>Previous</button>
            Page {page} of {Math.ceil(data.total / 10)}
            <button disabled={page * 10 >= data.total} onClick={() => { setPage(page + 1); refresh(); }}>Next</button>
          </div>}
        </div>
        <aside><h3>Unanswered topics</h3><p>Last 30 days · All counsellors</p>
          <table><thead><tr><th>Topic</th><th>Offers</th><th>Requests</th></tr></thead>
            <tbody>{data.topics.map(t => <tr key={t.topic}><td>{t.topic}</td><td>{t.offers}</td><td>{t.requests}</td></tr>)}</tbody>
          </table>
          <p>Offers count unanswered questions with a callback option. Requests count saved questions with consent.
            General callbacks are excluded.</p>
        </aside>
      </div>
    </>}
  </section>;
}
