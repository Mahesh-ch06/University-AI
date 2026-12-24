import { useEffect, useRef, useState, type FormEvent } from "react";
import { loadQueue, record, type Action, type Dashboard, type FollowUp, type FollowUpEvent } from "../../services/followUps";
import { safeLocal, safeSession } from "../../utils/safeStorage";
import ReviewedAnswers from "./ReviewedAnswers";
import "./FollowUps.css";

const labels = {
  open: "Open", unassigned: "Unassigned", assigned: "Assigned", waiting: "Awaiting university",
  ready: "Ready to call", reached: "Student reached", resolved: "Resolved", all: "All requests",
};
const counts = ["open", "unassigned", "waiting", "ready", "resolved"] as const;
const ages = { "0": "Any age", "1": "1 day or older", "3": "3 days or older", "7": "7 days or older", "14": "14 days or older", "30": "30 days or older" };
const savedName = "sru_admin_counsellor_name";
const savedFilters = "sru_admin_followup_filters";
const noFilters = { status: "open", owner: "", topic: "", min_days: "0", page: 1 };
type Filters = typeof noFilters;
const date = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", dateStyle: "medium", timeStyle: "short" });
const languageNames = new Intl.DisplayNames(["en"], { type: "language", fallback: "code" });

function readFilters(): Filters {
  try {
    const kept = JSON.parse(safeSession.getItem(savedFilters) || "{}");
    return { ...noFilters, ...kept, status: kept.status in labels ? kept.status : "open", min_days: kept.min_days in ages ? kept.min_days : "0" };
  } catch {
    return noFilters;
  }
}

function language(code: string) {
  try {
    return languageNames.of(code) || code;
  } catch {
    return code;
  }
}

function age(start: string, end: string) {
  const minutes = Math.max(0, Math.floor((Date.parse(end) - Date.parse(start)) / 60000));
  return minutes < 60 ? minutes + "m" : minutes < 1440 ? Math.floor(minutes / 60) + "h " + minutes % 60 + "m"
    : Math.floor(minutes / 1440) + "d " + Math.floor(minutes % 1440 / 60) + "h";
}

const did: Record<string, (e: FollowUpEvent) => string> = {
  assign: e => e.old_value ? `Moved from ${e.old_value} to ${e.new_value}` : `Assigned to ${e.new_value}`,
  wait: () => "Waiting for the university",
  reply: () => "University replied",
  reach: () => "Student reached",
  resolve: () => "Resolved",
  topic: e => `Topic changed from ${e.old_value} to ${e.new_value}`,
  note: () => "Note",
  withdrawn: () => "Call withdrawn",
};

/** Requests from before the history was kept have only their times. */
function past(task: FollowUp): FollowUpEvent[] {
  const event = (action: string, created_at: string | null, new_value: string | null = null) =>
    created_at ? [{ action, created_at, new_value, staff: null, old_value: null, note: null }] : [];
  const kept = task.history || [];
  const known = new Set(kept.map(e => e.action));
  return [...kept, ...[
    ...event("assign", task.assigned_at, task.owner), ...event("wait", task.waiting_at), ...event("reply", task.replied_at),
    ...event("reach", task.reached_at), ...event("resolve", task.resolved_at),
  ].filter(e => !known.has(e.action))].sort((a, b) => a.created_at.localeCompare(b.created_at));
}

type Change = { action: Action; owner?: string; topic?: string; note?: string };
type Save = (task: FollowUp, change: Change) => void;

function RequestRow({ task, now, save, busy, topics, me, expanded, onAnswer }: {
  task: FollowUp; now: string; save: Save; busy: boolean; topics: string[]; me: string; expanded: boolean; onAnswer: (task: FollowUp) => void;
}) {
  const [owner, setOwner] = useState(task.owner || me);
  const [note, setNote] = useState("");
  const [topic, setTopic] = useState(task.topic);
  const [reason, setReason] = useState("");
  const stage = task.resolved_at ? "resolved" : task.reached_at ? "reached" : task.replied_at ? "ready"
    : task.waiting_at ? "waiting" : task.owner ? "assigned" : "unassigned";
  const events = past(task);
  const submit = (change: Change) => (e: FormEvent) => { e.preventDefault(); save(task, change); };
  return <article>
    <div className="fu-line"><strong>{task.topic}</strong><span className={"fu-tag " + stage}>{labels[stage]}</span>
      <small>{task.resolved_at ? "Resolved in " : "Open for "}{age(task.created_at, task.resolved_at || now)}</small>
    </div>
    <p className="fu-question" dir="auto">{task.question}</p>
    {(task.context || task.detail) && <dl>
      {task.context && <div><dt>Asked after</dt><dd dir="auto">{task.context}</dd></div>}
      {task.detail && <div><dt>Not confirmed</dt><dd dir="auto">{task.detail}</dd></div>}
    </dl>}
    <div className="fu-line"><strong>{task.name || "Name not given"}</strong>
      {task.resolved_at ? "Ending in " + task.phone.slice(-4) : <a href={"tel:" + task.phone}>{task.phone}</a>}
      {task.language && <span>{language(task.language)}</span>}
      {task.owner && <small>Assigned to {task.owner}</small>}
    </div>
    {!task.resolved_at && <fieldset disabled={busy}>
      <form className="fu-line fu-assign" onSubmit={submit({ action: "assign", owner: owner.trim() })}>
        <input aria-label="Counsellor name" placeholder="Counsellor name" list="fu-staff" maxLength={64}
          required value={owner} onChange={e => setOwner(e.target.value)} />
        <button disabled={!/\p{L}/u.test(owner) || owner.trim() === task.owner}>{task.owner ? "Reassign" : "Assign"}</button>
      </form>
      <div className="fu-line">
        {stage === "assigned" && <button type="button" onClick={() => save(task, { action: "wait" })}>Await university</button>}
        {stage === "waiting" && <button type="button" onClick={() => save(task, { action: "reply" })}>University replied</button>}
        {(stage === "assigned" || stage === "ready") &&
          <button type="button" className="primary" onClick={() => save(task, { action: "reach" })}>Mark student reached</button>}
        {stage === "reached" &&
          <button type="button" className="primary" onClick={() => save(task, { action: "resolve" })}>Resolve</button>}
      </div>
    </fieldset>}
    <details open={expanded}><summary>History, notes and topic</summary>
      <ol className="fu-history">
        <li>Requested · <time dateTime={task.created_at}>{date.format(new Date(task.created_at))}</time></li>
        {events.map((e, i) => <li key={i}>{(did[e.action] || (() => e.action))(e)}{e.staff && ` · by ${e.staff}`}{" · "}
          <time dateTime={e.created_at}>{date.format(new Date(e.created_at))}</time>
          {e.note && <p dir="auto">{e.note}</p>}</li>)}
      </ol>
      <fieldset disabled={busy} className="fu-forms">
        <form onSubmit={submit({ action: "note", note })}>
          <label>Private note
            <textarea required maxLength={500} rows={2} value={note} onChange={e => setNote(e.target.value)} /></label>
          <button disabled={!note.trim()}>Save note</button>
        </form>
        {topics.length > 0 && <form onSubmit={submit({ action: "topic", topic, note: reason })}>
          <label>Topic
            <select value={topic} onChange={e => setTopic(e.target.value)}>
              {Array.from(new Set([...topics, task.topic])).map(name => <option key={name}>{name}</option>)}</select></label>
          <label>Why is it changing?
            <input required maxLength={500} value={reason} onChange={e => setReason(e.target.value)} /></label>
          <button disabled={topic === task.topic || !reason.trim()}>Change topic</button>
        </form>}
      </fieldset>
      {(task.replied_at || task.reached_at) &&
        <button type="button" onClick={() => onAnswer(task)}>Write a reviewed answer</button>}
    </details>
  </article>;
}

export default function FollowUps({ adminKey, initialToday=false, actor }: { adminKey: string; initialToday?:boolean; actor:string }) {
  const [today,setToday]=useState(initialToday);
  const [filters,setFilters] = useState(()=>initialToday ? noFilters : readFilters());
  const [data, setData] = useState<Dashboard>();
  const [failed, setFailed] = useState(false);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [me, setMe] = useState(() => safeLocal.getItem(savedName) || "");
  const [answerFor, setAnswerFor] = useState<FollowUp>();
  const [expanded, setExpanded] = useState("");       // stays open so the saved note can be read
  const nameRef = useRef<HTMLInputElement>(null);
  const { status, owner, topic, min_days, page } = filters;
  const query = new URLSearchParams({ status, owner, page: String(page), size: "10", ...(today && { today: "true" }), ...(topic && { topic }), ...(min_days !== "0" && { min_days }) }).toString();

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
          if (page > 1 && !result.items.length) setFilters(f => ({ ...f, page: 1 }));
        }
      } catch {
        if (!signal.aborted) setFailed(true);
      } finally {
        if (!signal.aborted) timer = window.setTimeout(reload, 60000);
      }
    }
    void reload();
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [query, adminKey, revision, page]);

  function filter(change: Partial<Filters>) {
    const next = { ...filters, page: 1, ...change };
    setFilters(next);
    safeSession.setItem(savedFilters, JSON.stringify(next));
    setNotice("");
    setData(undefined);          // the old rows do not match the new filters
    setRevision(n=>n+1);
  }
  function named() {
    if (/\p{L}/u.test(me)) return me.trim();
    setNotice("Enter your name first. It is saved with each change.");
    nameRef.current?.focus();
    return "";
  }
  async function save(task: FollowUp, change: Change) {
    const staff = named();
    if (!staff) return;
    setBusy(true);
    try {
      await record(adminKey, task, { ...change, staff });
      setExpanded(change.action === "note" || change.action === "topic" ? task.id : "");
      setNotice({ resolve: "Request resolved.", note: "Note saved.", topic: "Topic changed." }[change.action as string] || "Request updated.");
    } catch (err) {
      setNotice(err instanceof Error && !(err instanceof TypeError) ? err.message : "Couldn’t reach the server. Nothing was saved. Try again.");
    } finally {
      setBusy(false);
      setRevision(n => n + 1);
    }
  }
  const filtered = Boolean(owner || topic || min_days !== "0");
  return <section className="fu" aria-label="Counsellor follow-ups">
    <div className="fu-line"><h2>Callback queue</h2>
      {data && <small>Updated {date.format(new Date(data.as_of))} IST</small>}
      <button disabled={busy} onClick={() => setRevision(n => n + 1)}>Refresh queue</button></div>
    <div className="fu-line fu-top">
      <div className="crm-segment">
        <button aria-pressed={today} onClick={()=>{if(!today){setToday(true);filter({ min_days:"0" })}}}>Today · IST</button>
        <button aria-pressed={!today} onClick={()=>{if(today){setToday(false);filter({})}}}>All dates</button>
      </div>
      {actor && actor!=="Staff" && actor!=="Shared admin" &&
        <button disabled={busy} onClick={()=>filter({status:"open",owner:actor})}>Mine</button>}
      <label className="fu-me">Your name
        <input ref={nameRef} maxLength={64} autoComplete="name" value={me}
          onChange={e => { setMe(e.target.value); safeLocal.setItem(savedName, e.target.value.trim()); }} /></label>
    </div>
    <div role="status" className="fu-notice">{notice}</div>
    {failed && <p role="alert" className="fu-alert">Couldn’t load the latest requests. {data ? "This list may be out of date. " : ""}
      Refresh the queue to try again.</p>}
    {data && <div className="fu-stats">{counts.map(k => <button key={k} aria-pressed={status === k}
      onClick={() => filter({ status: k })}>{labels[k]}<b>{data.counts[k]}</b></button>)}</div>}
    <div className="fu-panel">
      <div>
        <div className="fu-line fu-filters">
          <select aria-label="Request status" value={status} onChange={e => filter({ status: e.target.value })}>
            {Object.entries(labels).map(([v, text]) => <option key={v} value={v}>{text}</option>)}
          </select>
          <select aria-label="Filter by counsellor" value={owner} onChange={e => filter({ owner: e.target.value })}>
            <option value="">All counsellors</option>
            {Array.from(new Set([...(data?.owners || []), owner])).filter(Boolean).map(o => <option key={o}>{o}</option>)}
          </select>
          <select aria-label="Filter by topic" value={topic} onChange={e => filter({ topic: e.target.value })}>
            <option value="">All topics</option>
            {Array.from(new Set([...(data?.topic_names || []), topic])).filter(Boolean).map(o => <option key={o}>{o}</option>)}
          </select>
          <select disabled={today} aria-label="Filter by age" value={min_days} onChange={e => filter({ min_days: e.target.value })}>
            {Object.entries(ages).map(([v, text]) => <option key={v} value={v}>{text}</option>)}
          </select>
          {filtered && <button onClick={() => filter({ owner: "", topic: "", min_days: "0" })}>Clear filters</button>}
          {data && <small>{data.total} {data.total === 1 ? "question" : "questions"} · oldest first</small>}
        </div>
        <datalist id="fu-staff">{data?.owners.map(o => <option key={o}>{o}</option>)}</datalist>
        {!data && !failed && <p>Loading requests…</p>}
        {data && !data.items.length && <p>No requests match these filters.</p>}
        {data?.items.map(t => <RequestRow key={t.id + ":" + t.version} task={t} now={data.as_of} save={save} busy={busy}
          topics={data.topic_names || []} me={me} expanded={expanded === t.id} onAnswer={setAnswerFor} />)}
        {data && data.total > 10 && <div className="fu-line">
          <button disabled={page === 1} onClick={() => filter({ page: page - 1 })}>Previous</button>
          Page {page} of {Math.ceil(data.total / 10)}
          <button disabled={page * 10 >= data.total} onClick={() => filter({ page: page + 1 })}>Next</button>
        </div>}
      </div>
      {data && <aside><h3>Unanswered topics</h3><p>Last 30 days, all counsellors</p>
        {!data.topics.length ? <p>No unanswered questions in the last 30 days.</p> : <><table><thead><tr><th>Topic</th><th>Asked</th><th>Offers</th><th>Requests</th><th>Reached</th></tr></thead>
          <tbody>{data.topics.map(t => <tr key={t.topic}><td>{t.topic}</td><td>{t.gaps ?? "–"}</td><td>{t.offers}</td>
            <td>{t.requests}</td><td>{t.reached ?? "–"}</td></tr>)}</tbody>
        </table>
        <p><strong>Asked</strong> counts questions without a confirmed answer. No student details are kept with it.
          <strong> Offers</strong> are the call offers students saw. <strong>Requests</strong> were confirmed by the student.
          <strong> Reached</strong> is recorded by a counsellor. Plain “call me” requests are not counted here.</p></>}
      </aside>}
    </div>
    <ReviewedAnswers adminKey={adminKey} topics={data?.topic_names || []} task={answerFor}
      named={named} onDone={() => setAnswerFor(undefined)} />
  </section>;
}
