import { useEffect, useRef, useState, type ReactNode } from "react";
import { crm, isoDay, type Permissions, readable } from "../../services/crm";
import { formatAdminShortDateTime } from "./adminFormat";

export function Dialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="crm-dialog"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      aria-label={title}
    >
      <div className="crm-line">
        <h2>{title}</h2>
        <button type="button" className="crm-quiet" onClick={close}>
          Close ×
        </button>
      </div>
      {children}
    </dialog>
  );
}

export function ExportDialog({
  kind,
  total,
  period,
  privateAccess,
  busy,
  close,
  download,
}: {
  kind: "students" | "chats";
  total: number;
  period: string;
  privateAccess: boolean;
  busy: boolean;
  close: () => void;
  download: (fmt: "csv" | "markdown" | "json", masked: boolean) => Promise<void>;
}) {
  const [fmt, setFmt] = useState<"csv" | "markdown" | "json">("csv");
  const [include, setInclude] = useState(false);
  return (
    <Dialog title="Export current filters" close={close}>
      <div className="crm-stack">
        <p>
          {total.toLocaleString("en-IN")} matching {kind === "students" ? "lead records" : "conversations"} ·{" "}
          {period} · Indian time
        </p>
        {kind === "chats" && (
          <label>
            Format{" "}
            <select value={fmt} onChange={(e) => setFmt(e.target.value as typeof fmt)}>
              <option value="csv">CSV</option>
              <option value="markdown">Markdown</option>
              <option value="json">JSON</option>
            </select>
          </label>
        )}
        <p>
          {kind === "chats"
            ? "Includes the role and time of each message within this period."
            : "Includes programme, request, stage, capture time and source information."}
        </p>
        {privateAccess ? (
          <label>
            <input type="checkbox" checked={include} onChange={(e) => setInclude(e.target.checked)} /> Include{" "}
            {kind === "chats" ? "private message text" : "names and contact details"}
          </label>
        ) : (
          <small>Private fields are omitted. Full exports require a named administrator.</small>
        )}
        {include && (
          <p role="alert">Contains private student information. Keep this file in approved secure storage.</p>
        )}
        <button
          type="button"
          className="admin-btn-primary"
          disabled={busy || !total}
          onClick={() => download(fmt, !include)}
        >
          {busy ? "Preparing…" : "Download " + fmt.toUpperCase()}
        </button>
      </div>
    </Dialog>
  );
}

type Impact = {
  id: string;
  token: string;
  counts: Record<string, number>;
  protected: number;
  phrase: string;
  expires: string;
};
type Receipt = { id: string; counts: Record<string, number>; outcome: string };
function Counts({ counts }: { counts: Record<string, number> }) {
  return (
    <div>
      {Object.entries(counts).map(([k, v]) => (
        <div key={k} className="crm-line crm-count">
          <span>{k.replaceAll("_", " ")}</span>
          <b>{v}</b>
        </div>
      ))}
    </div>
  );
}
export function DataControls({
  adminKey,
  permissions,
  target,
  clearTarget,
  onRemoved,
}: {
  adminKey: string;
  permissions: Permissions;
  target: string;
  clearTarget: () => void;
  onRemoved: () => void;
}) {
  const [resource, setResource] = useState("");
  const [before, setBefore] = useState("");
  const [reason, setReason] = useState("retention");
  const [impact, setImpact] = useState<Impact>();
  const [phrase, setPhrase] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [receipt, setReceipt] = useState<Receipt>();
  const scope = { resource: target ? "chats" : resource, before, reason, conversation_id: target || null };
  function cancel() {
    setImpact(undefined);
    setCode("");
    setPhrase("");
    setError("");
  }
  async function run() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      if (!impact) {
        const result = await crm<Impact>(adminKey, "cleanup/preview", scope);
        setImpact(result);
      } else {
        const result = await crm<Receipt>(adminKey, "cleanup/confirm", {
          scope,
          id: impact.id,
          token: impact.token,
          phrase,
          code,
        });
        cancel();
        setReceipt(result);
        onRemoved();
      }
    } catch (e) {
      setError(readable(e));
    } finally {
      setCode("");
      setBusy(false);
    }
  }
  return (
    <section className="crm-panel crm-stack crm-clean">
      <h2>Clear old records</h2>
      {!permissions.cleanup ? (
        <p>
          Cleanup is locked. A named administrator, an enrolled authenticator and server-side cleanup permission
          are required.
        </p>
      ) : receipt ? (
        <div role="status">
          <h3>Deletion confirmed in PostgreSQL</h3>
          <Counts counts={receipt.counts} />
          <p>Receipt · {receipt.id}</p>
          <button
            className="crm-quiet"
            onClick={() => {
              setReceipt(undefined);
              clearTarget();
              setBefore("");
              setResource("");
            }}
          >
            Done
          </button>
        </div>
      ) : !impact ? (
        <>
          <p>
            Preview up to 100 records at a time. Today’s activity is kept. Use Export in Students or Student
            chats to save a masked copy first.
          </p>
          <small>
            Chats with recent activity, linked leads, pending work or evaluation records are protected. Lost
            leads with callback history, reminders, withdrawals or retention holds are excluded.
          </small>
          {target ? (
            <div className="crm-line">
              Selected chat · {target.slice(0, 8)}{" "}
              <button className="crm-quiet" onClick={clearTarget}>
                Clear selection
              </button>
            </div>
          ) : (
            <label>
              Record type{" "}
              <select disabled={busy} value={resource} onChange={(e) => setResource(e.target.value)}>
                <option value="">Choose records</option>
                <option value="chats">Inactive chats without linked leads</option>
                <option value="lost_leads">Closed leads marked lost</option>
                <option value="events">Website activity events</option>
              </select>
            </label>
          )}
          <label>
            Before midnight IST on{" "}
            <input
              type="date"
              disabled={busy}
              value={before}
              max={isoDay()}
              onChange={(e) => setBefore(e.target.value)}
            />
          </label>
          <label>
            Reason{" "}
            <select value={reason} disabled={busy} onChange={(e) => setReason(e.target.value)}>
              <option value="retention">Retention period ended</option>
              <option value="test_data">Test data</option>
              <option value="duplicate">Duplicate</option>
            </select>
          </label>
          <small>The reason is recorded for audit. It does not filter the selected records.</small>
          <button
            className="admin-btn-secondary"
            disabled={busy || !scope.resource || !before || before > isoDay()}
            onClick={run}
          >
            {busy ? "Checking…" : "Preview impact"}
          </button>
        </>
      ) : (
        <>
          <h3>Review permanent deletion</h3>
          <p>
            Before {before} · 00:00 IST · {reason.replaceAll("_", " ")}
          </p>
          <p>{impact.protected} protected records excluded. The cutoff day is retained.</p>
          <Counts counts={impact.counts} />
          <p>
            This removes the listed rows from Supabase. Knowledge documents, approved answers, other chats,
            shared profile data, backups and previous downloads remain.
          </p>
          {Object.values(impact.counts)[0] > 0 && (
            <>
              <label>
                Type <b>{impact.phrase}</b>
                <input autoComplete="off" value={phrase} onChange={(e) => setPhrase(e.target.value)} />
              </label>
              <label>
                Authenticator code{" "}
                <input
                  type="password"
                  autoComplete="one-time-code"
                  inputMode="numeric"
                  maxLength={6}
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
              </label>
              <small>
                Expires {formatAdminShortDateTime(impact.expires)} IST · {permissions.actor}
              </small>
            </>
          )}
          <div className="crm-flex">
            <button className="admin-btn-secondary" disabled={busy} onClick={cancel}>
              Cancel
            </button>
            <button
              className="crm-danger"
              disabled={
                busy || !Object.values(impact.counts)[0] || phrase !== impact.phrase || !/^\d{6}$/.test(code)
              }
              onClick={run}
            >
              {busy ? "Verifying…" : "Delete permanently"}
            </button>
          </div>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
