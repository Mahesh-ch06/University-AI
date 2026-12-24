import { useEffect, useState } from "react";
import type { Fresh } from "./useFresh";
import "./Refresh.css";

const clock = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" });

function ago(at: number, now: number) {
  const minutes = Math.floor((now - at) / 60000);
  return minutes < 1 ? "Updated just now" : minutes < 60 ? `Updated ${minutes} min ago` : `Updated at ${clock.format(at)} IST`;
}

/** "Updated just now", and it grows older by itself. */
function useAge(at: number) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 20000);
    return () => clearInterval(timer);
  }, []);
  return at ? ago(at, Math.max(at, now)) : "";
}

type Props = {
  view: Pick<Fresh<unknown>, "phase" | "at" | "error"> & { refresh: () => Promise<unknown> };
  label?: string;
  /** What the refresh brought, such as "2 new or changed". */
  found?: string;
  className?: string;
  disabled?: boolean;
};

/**
 * The CRM's one refresh button. The arrows turn while the newest data is on its way, a tick shows that it arrived, and
 * the words beside it say how old the data on the screen is.
 */
export function RefreshButton({ view, label = "Refresh", found, className = "crm-quiet", disabled }: Props) {
  const { phase, at, error } = view;
  const age = useAge(at);
  const busy = phase === "busy";
  const words = busy ? "Refreshing…" : error ? "Couldn’t refresh" : phase === "done" && found ? `${age} · ${found}` : age;
  return (
    <span className="crm-refresh" data-phase={error && !busy ? "failed" : phase || undefined}>
      <small>{words}</small>
      <span className="crm-unseen" aria-live="polite">
        {phase ? words : ""}
      </span>
      <button
        type="button"
        className={className}
        disabled={disabled}
        aria-disabled={busy || undefined}
        onClick={() => !busy && void view.refresh()}
      >
        <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.2"
             strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          {phase === "done" ? (
            <path className="crm-tick" d="M5 12.5l4.5 4.5L19 7.5" pathLength={1} />
          ) : (
            <path d="M20 11a8 8 0 0 0-14.3-4L3 9.5M3 4v5.5h5.5M4 13a8 8 0 0 0 14.3 4l2.7-2.5M21 20v-5.5h-5.5" />
          )}
        </svg>
        {label}
      </button>
    </span>
  );
}

/** The newest data did not come. What is on the screen stays, and says so. */
export function LoadError({ view }: { view: Pick<Fresh<unknown>, "at" | "error" | "refresh"> }) {
  if (!view.error) return null;
  return (
    <div className="crm-panel crm-line crm-load-error" role="alert">
      <span>
        {view.at ? "Showing earlier results. " : ""}
        {view.error}
      </span>
      <button type="button" className="crm-quiet" onClick={() => void view.refresh()}>
        Try again
      </button>
    </div>
  );
}

/** Grey lines in the shape of what is coming, instead of an empty page that looks like "no data". */
export function Skeleton({ rows = 6, tiles = 0, label }: { rows?: number; tiles?: number; label: string }) {
  return (
    <div className="crm-skeleton" role="status">
      <span className="crm-unseen">{label}</span>
      {tiles > 0 && (
        <div className="crm-skeleton-tiles" aria-hidden="true">
          {Array.from({ length: tiles }, (_, i) => <i key={i} />)}
        </div>
      )}
      {Array.from({ length: rows }, (_, i) => (
        <div className="crm-skeleton-row" key={i} aria-hidden="true">
          <i />
          <i />
          <i />
        </div>
      ))}
    </div>
  );
}
