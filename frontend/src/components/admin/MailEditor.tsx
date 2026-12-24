import { useEffect, useState, type FormEvent } from "react";
import { embedImages } from "./mailImages";
import { crm } from "../../services/crm";

export type MailCopy = {
  subject: string;
  heading: string;
  message: string;
  note: string;
  button: string;
  enabled: boolean;
};
type Version = {
  revision: number;
  editor: string;
  created_at: string;
  content: MailCopy;
};
type Props = {
  adminKey: string;
  template: {
    key: string;
    label: string;
    group: string;
    fields: string[];
    content: MailCopy;
    defaults: MailCopy;
    revision: number;
    optional: boolean;
    preview: string;
  };
  images: Record<string, string>;
  close: () => void;
  saved: (revision: number) => void;
};

export default function MailEditor({
  adminKey,
  template,
  images,
  close,
  saved,
}: Props) {
  const [draft, setDraft] = useState(template.content);
  const [preview, setPreview] = useState(template.preview);
  const [versions, setVersions] = useState<Version[]>([]);
  const [phone, setPhone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [historyError, setHistoryError] = useState(false);
  const path = "mail/" + template.key;
  const isStaff = template.group === "Staff access";
  const fields = template.fields.filter(
    (field) => !field.toLowerCase().endsWith("url"),
  );
  useEffect(() => {
    const signal = new AbortController();
    crm<Version[]>(adminKey, path + "/history", undefined, "GET", signal.signal)
      .then(setVersions)
      .catch(() => {
        if (!signal.signal.aborted) setHistoryError(true);
      });
    return () => signal.abort();
  }, [adminKey, path]);
  function update(change: Partial<MailCopy>, message = "") {
    setDraft((d) => ({ ...d, ...change }));
    setPreview("");
    setError("");
    setStatus(message);
    setCode("");
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setStatus("");
    try {
      if (!preview) {
        const r = await crm<{ preview: string }>(
          adminKey,
          path + "/preview",
          draft,
        );
        setPreview(r.preview);
        setStatus("Preview updated. Review the sample before saving.");
      } else {
        const r = await crm<{ revision: number }>(
          adminKey,
          path,
          { content: draft, revision: template.revision, code },
          "PUT",
        );
        saved(r.revision);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setCode("");
    }
  }
  return (
    <div className="mail-editor">
      <header className="mail-heading">
        <div>
          <div className="staff-eyebrow">
            EDIT TEMPLATE ·{" "}
            {template.revision
              ? "VERSION " + template.revision
              : "CODE DEFAULT"}
          </div>
          <h3>{template.label}</h3>
        </div>
        <button type="button" onClick={close} disabled={busy}>
          Cancel editing
        </button>
      </header>
      <div className="mail-edit-grid">
        <form className="staff-form" onSubmit={submit}>
          <fieldset disabled={busy}>
            <div className="mail-history">
              <label>
                Version history
                <select
                  aria-label="Version history"
                  value=""
                  onChange={(e) => {
                    const v = versions.find(
                      (x) => String(x.revision) === e.target.value,
                    );
                    if (v)
                      update(
                        v.content,
                        "Version " +
                          v.revision +
                          " loaded for review. Save to restore it.",
                      );
                  }}
                >
                  <option value="">
                    {historyError
                      ? "History unavailable"
                      : versions.length
                        ? "Load a saved version"
                        : "No saved versions"}
                  </option>
                  {versions.map((v) => (
                    <option key={v.revision} value={v.revision}>
                      v{v.revision} · {v.editor} ·{" "}
                      {new Date(v.created_at).toLocaleString()}
                    </option>
                  ))}
                </select>
              </label>
              <button
                type="button"
                onClick={() =>
                  update(
                    template.defaults,
                    "Code defaults loaded for review. Save to restore them.",
                  )
                }
              >
                Restore defaults
              </button>
            </div>
            <label>
              Email subject
              <input
                required
                maxLength={150}
                value={draft.subject}
                onChange={(e) => update({ subject: e.target.value })}
              />
            </label>
            <label>
              Banner heading
              <textarea
                required
                rows={2}
                maxLength={80}
                value={draft.heading}
                onChange={(e) => update({ heading: e.target.value })}
              />
            </label>
            <label>
              Message
              <textarea
                required
                rows={4}
                maxLength={900}
                value={draft.message}
                onChange={(e) => update({ message: e.target.value })}
              />
            </label>
            <small>
              Use plain text. Available placeholders in the body are{" "}
              {fields.map((f) => "{{" + f + "}}").join(", ")}. Links and account
              fields are managed by the server.
            </small>
            <label>
              Additional note
              <textarea
                required
                rows={3}
                maxLength={700}
                value={draft.note}
                onChange={(e) => update({ note: e.target.value })}
              />
            </label>
            <label>
              Button text
              <input
                required
                maxLength={60}
                value={draft.button}
                onChange={(e) => update({ button: e.target.value })}
              />
            </label>
            {template.optional && (
              <label className="staff-check">
                <input
                  type="checkbox"
                  checked={draft.enabled}
                  onChange={(e) => update({ enabled: e.target.checked })}
                />{" "}
                Send automatically when this event occurs
              </label>
            )}
            {!isStaff && (
              <small>Admissions drafts are for preview and export only.</small>
            )}
            {status && (
              <p role="status" className="staff-inset">
                {status}
              </p>
            )}
            {error && <p role="alert">{error}</p>}
            {preview && (
              <label>
                Fresh authenticator code
                <input
                  required
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  maxLength={6}
                  autoComplete="one-time-code"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                />
              </label>
            )}
            <button className="staff-primary" disabled={busy}>
              {busy
                ? "Please wait…"
                : !preview
                  ? "Update preview"
                  : isStaff
                    ? "Save template"
                    : "Save draft"}
            </button>
          </fieldset>
        </form>
        <div className="mail-edit-preview">
          <div className="mail-heading">
            <small>Fictional sample · Links disabled</small>
            <div className="staff-actions">
              <button aria-pressed={!phone} onClick={() => setPhone(false)}>
                Desktop
              </button>
              <button aria-pressed={phone} onClick={() => setPhone(true)}>
                Phone
              </button>
            </div>
          </div>
          {preview ? (
            <div className="mail-paper">
              <iframe
                title="Draft preview"
                sandbox=""
                referrerPolicy="no-referrer"
                style={{ maxWidth: phone ? 375 : 640 }}
                srcDoc={embedImages(preview, images)}
              />
            </div>
          ) : (
            <p className="staff-inset">
              Select Update preview to check your changes before saving.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
