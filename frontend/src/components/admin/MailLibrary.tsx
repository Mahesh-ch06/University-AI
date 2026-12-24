import { useEffect, useState } from "react";
import { crm } from "../../services/crm";
import MailEditor, { type MailCopy } from "./MailEditor";
import { embedImages } from "./mailImages";
import "./MailLibrary.css";

type Template = {
  key: string;
  label: string;
  group: string;
  preview: string;
  source: string;
  revision: number;
  content: MailCopy;
  defaults: MailCopy;
  optional: boolean;
  fields: string[];
  file: string;
  trigger: string;
  subject: string;
};
type Library = {
  items: Template[];
  images: Record<string, string>;
  editable: boolean;
};
type Member = { name: string; email: string; status: string; id: string };
type Props<T extends Member> = {
  adminKey: string;
  configured: boolean;
  sender: string;
  test: (key: string) => void;
  refresh: () => void;
  users: T[];
  open: (
    action: "invite" | "test" | "resend" | "reset" | "details" | "notice",
    target?: T,
  ) => void;
};

function download(file: string, source: string) {
  const anchor = document.createElement("a");
  const url = URL.createObjectURL(
    new Blob([source], { type: "text/html;charset=utf-8" }),
  );
  anchor.href = url;
  anchor.download = file;
  anchor.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function MailLibrary<T extends Member>({
  adminKey,
  configured,
  sender,
  test,
  refresh,
  users,
  open,
}: Props<T>) {
  const [editing, setEditing] = useState(false);
  const [library, setLibrary] = useState<Library>();
  const [key, setKey] = useState("invite");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("Staff access");
  const [phone, setPhone] = useState(false);
  const [error, setError] = useState("");
  const [copy, setCopy] = useState("");
  const [recipient, setRecipient] = useState("");
  const [reload, setReload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    crm<Library>(adminKey, "mail", undefined, "GET", controller.signal)
      .then(setLibrary)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [adminKey, reload]);
  if (error)
    return (
      <div role="alert">
        {error}{" "}
        <button
          onClick={() => {
            setError("");
            setReload((n) => n + 1);
          }}
        >
          Retry
        </button>
      </div>
    );
  if (!library) return <p role="status">Loading email templates…</p>;
  const groups = [...new Set(library.items.map((item) => item.group))];
  const filtered = library.items.filter(
    (t) =>
      (!category || t.group === category) &&
      (t.label + " " + t.subject)
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  );
  const selected = filtered.find((t) => t.key === key) || filtered[0];
  function choose(next: string) {
    setKey(next);
    setRecipient("");
    setCopy("");
  }
  const source = selected ? embedImages(selected.source, library.images) : "";
  const staff = selected?.group === "Staff access";
  const kind = selected?.key;
  const manual =
    kind === "details" ||
    kind === "notice" ||
    kind === "reset" ||
    kind === "invite";
  const recipients = users.filter(
    (u) => u.status === (kind === "invite" ? "pending" : "active"),
  );
  const target = recipients.find((u) => u.id === recipient);
  if (editing && selected)
    return (
      <section className="mail-studio">
        <MailEditor
          adminKey={adminKey}
          template={selected}
          images={library.images}
          close={() => setEditing(false)}
          saved={(revision) => {
            setEditing(false);
            setCopy("Saved version " + revision + ".");
            setLibrary(undefined);
            setReload((n) => n + 1);
            refresh();
          }}
        />
      </section>
    );
  return (
    <section className="mail-studio" aria-label="Email templates">
      <header className="mail-heading">
        <div>
          <div className="staff-eyebrow">
            RESEND · {library.items.length} TEMPLATES
          </div>
          <h3>Email library</h3>
        </div>
        <div className="staff-actions">
          <span
            className={"staff-status " + (configured ? "active" : "pending")}
          >
            {configured ? "Resend configured" : "Setup needed"}
          </span>
          {staff && (
            <button disabled={!configured} onClick={() => test(selected.key)}>
              Send test to me
            </button>
          )}
        </div>
      </header>
      <details className="mail-help">
        <summary className="mail-sender">
          From ·{" "}
          {sender
            ? "SRU Buddy <" + sender + ">"
            : "Set RESEND_FROM_EMAIL in Render"}
        </summary>
        <p>
          The backend supplies the email HTML, text and inline images. In
          Render, set RESEND_API_KEY and RESEND_FROM_EMAIL on the Web Service.
          Use an address on your verified domain.
        </p>
        <p>
          A test sends the saved staff template only to your own account. It
          contains no working account ticket. Check your inbox and Resend for
          delivery.
        </p>
      </details>
      {!library.editable && (
        <p className="mail-caution">
          Apply the CRM email library SQL upgrade to enable editing and version
          history.
        </p>
      )}
      <div className="mail-grid">
        <aside className="mail-index">
          <input
            type="search"
            aria-label="Search templates"
            placeholder="Search all templates"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setCategory("");
              choose("");
            }}
          />
          <select
            value={category}
            aria-label="Template category"
            onChange={(e) => {
              setCategory(e.target.value);
              setQuery("");
              choose("");
            }}
          >
            <option value="">All templates ({library.items.length})</option>
            {groups.map((g) => (
              <option key={g} value={g}>
                {g} ({library.items.filter((t) => t.group === g).length})
              </option>
            ))}
          </select>
          <div className="mail-list">
            {filtered.map((t, i) => (
              <button
                key={t.key}
                type="button"
                aria-pressed={selected?.key === t.key}
                onClick={() => choose(t.key)}
              >
                <span>{String(i + 1).padStart(2, "0")}</span> {t.label}
              </button>
            ))}
          </div>
          {!!filtered.length && (
            <select
              className="mail-compact"
              aria-label="Choose template"
              value={selected.key}
              onChange={(e) => choose(e.target.value)}
            >
              {filtered.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.label}
                </option>
              ))}
            </select>
          )}
        </aside>
        {!selected ? (
          <p role="status">No matching templates. Try a different search.</p>
        ) : (
          <article className="mail-detail">
            <div className="mail-heading">
              <div>
                <div className="staff-eyebrow">
                  {staff
                    ? manual
                      ? "STAFF · SEND ON REQUEST"
                      : "STAFF · EVENT NOTIFICATION"
                    : "ADMISSIONS · PREVIEW ONLY"}
                </div>
                <h3>{selected.label}</h3>
              </div>
              <div className="staff-actions">
                {library.editable && (
                  <button
                    className="staff-primary"
                    onClick={() => setEditing(true)}
                  >
                    Edit template
                  </button>
                )}
                <button onClick={() => download(selected.file, source)}>
                  Download HTML
                </button>
                <button
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(source);
                      setCopy("HTML copied.");
                    } catch {
                      setCopy("Use the HTML download to copy this template.");
                    }
                  }}
                >
                  Copy HTML
                </button>
              </div>
            </div>
            {copy && <p role="status">{copy}</p>}
            <p>{selected.trigger}</p>
            <small>
              {selected.revision
                ? "Version " + selected.revision
                : "Code default"}{" "}
              · {selected.subject}
            </small>
            {selected.optional && !selected.content.enabled && (
              <p className="mail-caution">
                Automatic delivery paused. Edit this template to turn it back
                on.
              </p>
            )}
            {!staff && (
              <p className="mail-caution">
                Sample student data only. Sending requires verified records and
                the checks above.
              </p>
            )}
            {manual && (
              <div className="mail-compose">
                {kind === "invite" && (
                  <button
                    className="staff-primary"
                    disabled={!configured}
                    onClick={() => open("invite")}
                  >
                    Invite new staff
                  </button>
                )}
                {(kind !== "invite" || recipients.length > 0) && (
                  <>
                    <select
                      value={recipient}
                      aria-label="Staff recipient"
                      onChange={(e) => setRecipient(e.target.value)}
                    >
                      <option value="">
                        {kind === "invite"
                          ? "Choose pending invitation"
                          : "Choose active staff"}
                      </option>
                      {recipients.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.name} · {u.email}
                        </option>
                      ))}
                    </select>
                    <button
                      disabled={!target || !configured}
                      onClick={() =>
                        open(kind === "invite" ? "resend" : kind, target)
                      }
                    >
                      {kind === "invite"
                        ? "Resend invitation"
                        : kind === "reset"
                          ? "Send reset"
                          : kind === "details"
                            ? "Send details"
                            : "Write update"}
                    </button>
                  </>
                )}
              </div>
            )}
            <details className="mail-vars" key={selected.key}>
              <summary>
                {selected.fields.length} placeholders ·{" "}
                {staff ? "Staff email" : "Admissions draft"}
              </summary>
              <p>Subject · {selected.subject}</p>
              <div>
                {selected.fields.map((field) => (
                  <code key={field}>{field}</code>
                ))}
              </div>
            </details>
            <div className="mail-heading">
              <small>Sample preview · Links disabled</small>
              <div className="staff-actions">
                <button aria-pressed={!phone} onClick={() => setPhone(false)}>
                  Desktop
                </button>
                <button aria-pressed={phone} onClick={() => setPhone(true)}>
                  Phone
                </button>
              </div>
            </div>
            <div className="mail-paper">
              <iframe
                title="Email preview"
                key={selected.key}
                sandbox=""
                referrerPolicy="no-referrer"
                style={{ maxWidth: phone ? 375 : 640 }}
                srcDoc={embedImages(selected.preview, library.images)}
              />
            </div>
          </article>
        )}
      </div>
    </section>
  );
}
