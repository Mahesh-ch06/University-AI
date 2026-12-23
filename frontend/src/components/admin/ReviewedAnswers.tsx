import { useEffect, useRef, useState, type FormEvent } from "react";
import { changeAnswer, draftAnswer, loadAnswers, type FollowUp, type ReviewedAnswer } from "../../services/followUps";

const day = new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", dateStyle: "medium" });
const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());

function state(item: ReviewedAnswer): [string, string] {
  if (item.status === "withdrawn") return ["Withdrawn", ""];
  if (item.expires_on < today()) return ["Expired", "waiting"];
  if (item.status === "draft") return ["Draft, not shown to students", "waiting"];
  return item.live ? ["Shown to students", "ready"] : [`Starts ${day.format(new Date(item.effective_from))}`, ""];
}

/**
 * Answers the university has confirmed. Staff write one on purpose, with its source and dates, and a named person
 * approves it. A private note or a call is never turned into one (docs/116, STAFF-10).
 */
export default function ReviewedAnswers({ adminKey, topics, task, named, onDone }: {
  adminKey: string;
  topics: string[];
  /** The request this answer is written from. */
  task?: FollowUp;
  /** The staff member's name, or "" after asking for it. */
  named: () => string;
  onDone: () => void;
}) {
  const [items, setItems] = useState<ReviewedAnswer[]>();
  const [failed, setFailed] = useState(false);
  const [notice, setNotice] = useState("");
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const formRef = useRef<HTMLFormElement>(null);
  const writing = adding || Boolean(task);

  useEffect(() => {
    const controller = new AbortController();
    loadAnswers(adminKey, controller.signal).then(rows => { setItems(rows); setFailed(false); })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [adminKey, revision]);
  useEffect(() => {
    if (writing) formRef.current?.querySelector("textarea")?.focus();
  }, [writing, task?.id]);

  async function run(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await work();
      setNotice(done);
      return true;
    } catch (err) {
      setNotice(err instanceof Error && !(err instanceof TypeError) ? err.message : "Couldn’t reach the server. Nothing was saved. Try again.");
      return false;
    } finally {
      setBusy(false);
      setRevision(n => n + 1);
    }
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const staff = named();
    if (!staff) return;
    const field = Object.fromEntries(new FormData(event.currentTarget)) as Record<string, string>;
    if (field.expires_on < field.effective_from) {
      setNotice("The last day must be after the first day.");
      return;
    }
    const saved = await run(() => draftAnswer(adminKey, {
      topic: field.topic, question: field.question, answer: field.answer, source: field.source, scope: field.scope,
      owner: field.owner, effective_from: field.effective_from, expires_on: field.expires_on, staff,
      ...(task && { task_id: task.id }),
    }), "Draft saved. Students see it only after it is approved.");
    if (saved) { setAdding(false); onDone(); }
  }
  function change(item: ReviewedAnswer, action: "approve" | "withdraw") {
    const staff = named();
    if (!staff || action === "withdraw" && !window.confirm("Stop showing this answer to students? A withdrawn answer can’t be approved again.")) return;
    void run(() => changeAnswer(adminKey, item, action, staff), action === "approve" ? "Answer approved." : "Answer withdrawn.");
  }

  return <section className="fu-answers" aria-label="Reviewed answers">
    <div className="fu-line"><h2>Reviewed answers</h2>
      {!writing && <button type="button" onClick={() => { setNotice(""); setAdding(true); }}>Add an answer</button>}</div>
    <p>Buddy uses an approved answer for the same question, only between its dates. Notes and calls are never used as answers.</p>
    <div role="status" className="fu-notice">{notice}</div>
    {failed && <p role="alert" className="fu-alert">Couldn’t load the reviewed answers.{" "}
      <button type="button" onClick={() => setRevision(n => n + 1)}>Try again</button></p>}
    {writing && <form key={task?.id || "new"} ref={formRef} className="fu-write" onSubmit={submit}><fieldset disabled={busy}>
      <label className="wide">Question
        <input name="question" required minLength={8} maxLength={300} defaultValue={task?.question} /></label>
      <label className="wide">Answer students will read
        <textarea name="answer" required minLength={8} maxLength={1000} rows={4} /></label>
      <label>Topic
        <select name="topic" required defaultValue={task?.topic || ""}><option value="" disabled>Choose a topic</option>
          {topics.map(name => <option key={name}>{name}</option>)}</select></label>
      <label>What it covers
        <input name="scope" required minLength={3} maxLength={200} placeholder="For example: canteen, Sundays" /></label>
      <label>Confirmed by (at the university)
        <input name="owner" required maxLength={64} /></label>
      <label>Source
        <input name="source" required minLength={3} maxLength={300} placeholder="For example: canteen notice, 20 December" /></label>
      <label>First day <input name="effective_from" type="date" required defaultValue={today()} /></label>
      <label>Last day <input name="expires_on" type="date" required min={today()} /></label>
      <div className="fu-line wide"><button className="primary">Save draft</button>
        <button type="button" onClick={() => { setAdding(false); setNotice(""); onDone(); }}>Cancel</button></div>
    </fieldset></form>}
    {!items && !failed && <p>Loading answers…</p>}
    {items && !items.length && !writing && <p>No reviewed answers yet.</p>}
    {items?.map(item => { const [text, tone] = state(item); return <article key={item.id}>
      <div className="fu-line"><strong>{item.topic}</strong><span className={"fu-tag " + tone}>{text}</span>
        <small>{day.format(new Date(item.effective_from))} to {day.format(new Date(item.expires_on))}</small></div>
      <p className="fu-question" dir="auto">{item.question}</p>
      <p dir="auto">{item.answer}</p>
      <dl><div><dt>Covers</dt><dd>{item.scope}</dd></div>
        <div><dt>Confirmed by</dt><dd>{item.owner}</dd></div><div><dt>Source</dt><dd>{item.source}</dd></div>
        <div><dt>Written by</dt><dd>{item.created_by}{item.approved_by && `, approved by ${item.approved_by}`}
          {item.withdrawn_by && `, withdrawn by ${item.withdrawn_by}`}</dd></div></dl>
      {item.status !== "withdrawn" && <div className="fu-line">
        {item.status === "draft" && item.expires_on >= today() &&
          <button type="button" className="primary" disabled={busy} onClick={() => change(item, "approve")}>Approve for students</button>}
        <button type="button" disabled={busy} onClick={() => change(item, "withdraw")}>Withdraw</button></div>}
    </article>; })}
  </section>;
}
