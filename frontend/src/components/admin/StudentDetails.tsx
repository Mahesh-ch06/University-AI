import { useEffect, useState, useCallback } from "react";
import { crm, sentence, readable } from "../../services/crm";
import type { ProspectiveLeadItem } from "../../services/api";
import { Dialog } from "./DataControls";
import { capturedFrom, requestLabel, consent, noContactLabel, programme } from "./leadSource";
import { formatAdminShortDateTime } from "./adminFormat";
import { languageByCode } from "../../i18n";

type Work = {
  owner: string;
  next_action: string;
  due_at: string;
  country: string;
  timezone: string;
  hours: string;
  version: number;
};
/** How a registration with the university's CRM ended (docs/126). Staff look the student up there by the number. */
type RegisteredWork = Work & {
  registration?: keyof typeof REGISTRATION | null;
  system_id?: string | null;
  course?: string | null;
  registration_reason?: string | null;
};
const REGISTRATION = {
  registered: "Registered",
  already_registered: "The CRM already had this number",
  refused: "Not accepted by the CRM",
  unclear: "No clear answer from the CRM",
  unavailable: "Not sent to the CRM",
  sending: "Being sent",
};
type Timeline = { work: RegisteredWork; items: { kind: string; detail: string; actor: string; created_at: string }[] };
const empty: Work = {
  owner: "",
  next_action: "",
  due_at: "",
  country: "",
  timezone: "",
  hours: "",
  version: 0,
};
export function StudentDetails({
  lead,
  adminKey,
  close,
  chat,
}: {
  lead: ProspectiveLeadItem;
  adminKey: string;
  close: () => void;
  chat: () => void;
}) {
  const [data, setData] = useState<Timeline>();
  const [error, setError] = useState("");
  const [team,setTeam]=useState<{handle:string;name:string}[]>([])
  useEffect(()=>{
    if(adminKey.startsWith("crm1_"))void crm<{handle:string;name:string}[]>(adminKey,"directory").then(setTeam).catch(()=>setError("Unable to load staff directory."))
  },[adminKey])
  const [form, setForm] = useState(empty);
  const [note, setNote] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [reveal, setReveal] = useState<{ phone: string; email: string }>();
  const [clock, setClock] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setClock(Date.now()), 60000);
    return () => clearInterval(id);
  }, []);
  async function showContact() {
    if (reveal) {
      setReveal(undefined);
      return;
    }
    try {
      setReveal(await crm(adminKey, path + "/contact", {}));
      setError("");
    } catch (e) {
      setError(readable(e));
    }
  }
  const path = "students/" + lead.id;
  const source = capturedFrom(lead);
  const contact = consent(lead);
  const show = useCallback(
    (d: Timeline) => {
      setData(d);
      const w = d.work;
      setForm({
        version: w.version || 0,
        owner: w.owner || "",
        country: w.country || "",
        hours: w.hours || "",
        timezone: w.timezone || "",
        next_action: contact ? w.next_action || "" : "",
        due_at: contact && w.due_at ? new Date(Date.parse(w.due_at) + 19800000).toISOString().slice(0, 16) : "",
      });
    },
    [contact],
  );
  useEffect(() => {
    const ctl = new AbortController();
    crm<Timeline>(adminKey, path, undefined, "GET", ctl.signal)
      .then(show)
      .catch((e) => {
        if (!ctl.signal.aborted) setError(readable(e));
      });
    return () => ctl.abort();
  }, [adminKey, path, show]);
  function leave(fn: () => void) {
    if (!saving && (!dirty || confirm("Discard unsaved changes?"))) fn();
  }
  async function save() {
    setSaving(true);
    setError("");
    try {
      show(
        await crm<Timeline>(
          adminKey,
          path,
          { ...form, note, due_at: form.due_at ? new Date(form.due_at + ":00+05:30").toISOString() : null },
          "PATCH",
        ),
      );
      setDirty(false);
      setNote("");
    } catch (e) {
      setError(readable(e));
    } finally {
      setSaving(false);
    }
  }
  const fields = [
    ["owner", "Lead owner"],
    ["next_action", "Next action"],
    ["due_at", "Due · IST"],
    ["country", "Country"],
    ["timezone", "Time zone · e.g. Asia/Kolkata"],
    ["hours", "Preferred contact hours"],
  ] as const;
  let local = "";
  try {
    if (form.timezone) local = new Date(clock).toLocaleString("en-IN", { timeZone: form.timezone });
  } catch {
    /* invalid until complete */
  }
  const join = (...parts: (string | null | undefined | false)[]) => parts.filter(Boolean).join(" · ");
  const placement = lead.metadata?.attribution?.placement;
  const origin = {
    stage: join("Stage: " + sentence(lead.status), placement ? "Placement: " + String(placement) : "Placement not saved"),
    page: join(source.page ? "Page " + source.page.pathname : "Page not saved", source.via || "No referral recorded"),
    student: join(
      lead.home_state,
      lead.hostel_interested && "Hostel interested",
      lead.preferred_language && (languageByCode(lead.preferred_language)?.name || lead.preferred_language),
    ),
  };
  return (
    <Dialog title={lead.name || "Name not provided"} close={() => leave(close)}>
      <div className="crm-stack">
        <div className="crm-line">
          <span>
            {programme(lead) || "Programme not given"} · {requestLabel(lead)}
          </span>
          <strong>{contact ? "Contact permitted" : noContactLabel(lead)}</strong>
        </div>
        <div className="crm-flex">
          {contact && (
            <button className="crm-quiet" onClick={showContact}>
              {reveal ? "Hide contact" : "Show contact"}
            </button>
          )}
          {reveal && contact && (
            <>
              <a href={"tel:" + reveal.phone}>{reveal.phone}</a>
              {reveal.email}
            </>
          )}
          {lead.conversation_id && (
            <button className="crm-quiet" onClick={() => leave(chat)}>
              Open student chat →
            </button>
          )}
        </div>
        <div className="crm-origin">
          <p>
            {origin.stage}
          </p>
          <b>{source.page?.hostname || lead.website || "Website not saved"}</b>
          <p>
            {origin.page}
          </p>
          {source.landing && (
            <small>
              Landing page · {source.landing.hostname}
              {source.landing.pathname}
            </small>
          )}
          {origin.student && <p>{origin.student}</p>}
        </div>
        {data?.work.registration && (
          <div className="crm-origin">
            <p>University registration</p>
            <b>{join(REGISTRATION[data.work.registration], data.work.system_id)}</b>
            <p>{join(data.work.course, data.work.registration_reason)}</p>
          </div>
        )}
        {data && (
          <>
            <div className="crm-fields">
              {fields.map(([name, title]) => (
                <label key={name}>
                  {title}
                  {name==="owner"&&adminKey.startsWith("crm1_")?
                  <select value={form.owner} disabled={saving} onChange={e=>{setDirty(true);setForm({...form,owner:e.target.value})}}>
                    <option value="">Unassigned</option>
                    {form.owner&&!team.some(u=>u.handle===form.owner)&&<option disabled value={form.owner}>{form.owner} · Select active staff</option>}
                    {team.map(u=><option key={u.handle} value={u.handle}>{u.name} · {u.handle}</option>)}
                  </select>:<input
                    type={name === "due_at" ? "datetime-local" : "text"}
                    maxLength={name === "next_action" ? 120 : 64}
                    value={form[name]}
                    disabled={saving || (!contact && (name === "next_action" || name === "due_at"))}
                    onChange={(e) => {
                      setDirty(true);
                      setForm({ ...form, [name]: e.target.value });
                    }}
                  />}
                </label>
              ))}
            </div>
            {local && <small>Student local time · {local}</small>}
            <label>
              Private note
              <textarea
                maxLength={1400}
                rows={2}
                value={note}
                disabled={saving}
                onChange={(e) => {
                  setNote(e.target.value);
                  setDirty(true);
                }}
              />
            </label>
            <button className="admin-btn-primary" disabled={!dirty || saving} onClick={save}>
              {saving ? "Saving…" : "Save changes"}
            </button>
            <h3>Activity</h3>
            {data.items.map((item, i) => (
              <div className="crm-entry" key={i}>
                <strong>{item.kind}</strong> · {item.actor}
                <p>{item.detail}</p>
                <small>{formatAdminShortDateTime(item.created_at)} IST</small>
              </div>
            ))}
          </>
        )}
        {error && <p role="alert">{error}</p>}
      </div>
    </Dialog>
  );
}
