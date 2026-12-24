import { crm, isoDay, readable } from "../../services/crm";
import { useState } from "react";
import type { FeedbackItem } from "../../services/api";
import MarkdownContent from "../MarkdownContent";
import { LoadError, RefreshButton, Skeleton } from "./Refresh";
import { changedRows, foundText, type Fresh } from "./useFresh";
import { formatAdminDate, formatAdminTime, plainPreview } from "./adminFormat";

interface FeedbackTabProps {
  view: Fresh<{ items: FeedbackItem[] }>;
  adminKey: string;
  onChat: (id: string) => void;
}

const ANSWER_PREVIEW = 220;

function Thumb({ down }: { down?: boolean }) {
  return (
    <svg
      className="fb-thumb"
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {down ? (
        <path d="M17 14V2M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z" />
      ) : (
        <path d="M7 10v12M15 5.88 14 10h5.83a2 2 0 0 1 1.92 2.56l-2.33 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.76a2 2 0 0 0 1.79-1.11L12 2a3.13 3.13 0 0 1 3 3.88Z" />
      )}
    </svg>
  );
}

/** Long answers show their start; the full text is one tap away instead of being cut off for good. */
function AnswerCell({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const plain = plainPreview(text);
  const long = plain.length > ANSWER_PREVIEW;
  return (
    <div className="fb-answer">
      {open ? <MarkdownContent content={text} /> : <p>{long ? `${plain.slice(0, ANSWER_PREVIEW).trimEnd()}…` : plain}</p>}
      {long && (
        <button type="button" className="fb-more" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? "Show less" : "Show full answer"}
        </button>
      )}
    </div>
  );
}

export function FeedbackTab({ view, adminKey, onChat }: FeedbackTabProps) {
  const feedback = view.data?.items || [];
  const fresh = changedRows(view.data?.items, view.before?.items);
  const [state, setState] = useState("All ratings");
  const [date, setDate] = useState("");
  const [overrides, setOverrides] = useState<Record<string, boolean>>({});
  const [error, setError] = useState("");
  const reviewed = (f: FeedbackItem) => overrides[f.id] ?? f.reviewed;
  const rows = feedback.filter(
    (f) =>
      (!date || isoDay(0, Date.parse(f.created_at)) === date) &&
      (state === "All ratings" ||
        (state === "Not helpful" && f.rating === -1) ||
        (state === "To review" && !reviewed(f)) ||
        (state === "Reviewed" && reviewed(f))),
  );
  async function change(f: FeedbackItem) {
    const done = !reviewed(f);
    try {
      await crm(adminKey, "reviews/" + f.id + "?done=" + done, {}, "PATCH");
      setOverrides((v) => ({ ...v, [f.id]: done }));
      setError("");
    } catch (e) {
      setError(readable(e));
    }
  }
  return (
    <div className="tab-pane-container">
      <div className="crm-flex fb-filters">
        <select value={state} aria-label="Review status" onChange={(e) => setState(e.target.value)}>
          {["All ratings", "To review", "Not helpful", "Reviewed"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <label>
          Date (IST) <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        {view.data && <small>Latest {feedback.length} ratings</small>}
        {error && <p role="alert">{error}</p>}
      </div>
      <LoadError view={view} />
      <div className="admin-table-card">
        <div className="card-headline-row">
          <h3 className="card-headline">Student feedback</h3>
          {view.data && (
            <span className="card-headline-meta">
              {rows.length} {rows.length === 1 ? "rating" : "ratings"}
            </span>
          )}
          <RefreshButton view={view} found={foundText(fresh.size)} />
        </div>
        {!view.data ? (
          view.waiting && <Skeleton label="Loading feedback…" />
        ) : rows.length === 0 ? (
          <div className="admin-empty-state">
            <p>
              {feedback.length
                ? "No ratings match these filters."
                : "No feedback yet. Ratings students give to answers appear here."}
            </p>
          </div>
        ) : (
          <div className="admin-table-wrapper crm-renew" data-phase={view.phase || undefined}>
            <table className="admin-clean-table fb-table">
              <thead>
                <tr>
                  <th className="fb-col-rating">Rating</th>
                  <th className="fb-col-q">Question</th>
                  <th className="fb-col-a">Answer</th>
                  <th className="fb-col-comment">Comment</th>
                  <th className="col-date">Date</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((f) => (
                  <tr key={f.id} className={view.phase === "done" && fresh.has(f.id) ? "crm-new" : undefined}>
                    <td data-label="Rating" className="fb-col-rating">
                      {f.rating === 1 ? (
                        <span className="rating-tag rating-pos">
                          <Thumb /> Helpful
                        </span>
                      ) : (
                        <span className="rating-tag rating-neg">
                          <Thumb down /> Not helpful
                        </span>
                      )}
                      <span className="fb-actions">
                        <button type="button" className="crm-quiet" onClick={() => change(f)}>
                          {reviewed(f) ? "Reopen" : "Mark reviewed"}
                        </button>
                        <button type="button" className="crm-quiet" onClick={() => onChat(f.conversation_id)}>
                          Open chat
                        </button>
                      </span>
                    </td>
                    <td data-label="Question" className="fb-col-q">
                      {f.question || <span className="cell-muted">—</span>}
                    </td>
                    <td data-label="Answer" className="fb-col-a">
                      {f.answer ? <AnswerCell text={f.answer} /> : <span className="cell-muted">—</span>}
                    </td>
                    <td data-label="Comment" className="fb-col-comment">
                      {f.comment || <span className="cell-muted">—</span>}
                    </td>
                    <td data-label="Date" className="col-date">
                      <time dateTime={f.created_at} className="lead-captured">
                        <span>{formatAdminDate(f.created_at)}</span>
                        <span className="lead-sub-date">{formatAdminTime(f.created_at)}</span>
                      </time>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
