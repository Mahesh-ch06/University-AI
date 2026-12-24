import { useState, useEffect, type FormEvent } from "react";
import { LoadError, RefreshButton, Skeleton } from "./Refresh";
import { changedRows, foundText, useFresh } from "./useFresh";
import { crm, type Permissions } from "../../services/crm";
import { Dialog } from "./DataControls";
import MailLibrary from "./MailLibrary";
import "./Staff.css";

type Account = {
  id: string;
  email: string;
  name: string;
  handle: string;
  team: string;
  role: string;
  phone: string;
  primary_owner: boolean;
  status: string;
  last_login: string | null;
  assigned: number;
};
type Role = { name: string; permissions: string[]; built_in: boolean };
type Log = {
  actor: string;
  target: string | null;
  action: string;
  occurred_at: string;
};
type Invitation = {
  handle: string;
  kind: string;
  delivery: string;
  email_id: string | null;
  created_at: string;
  expires_at: string;
  used_at: string | null;
};
type Panel = {
  users: Account[];
  roles: Role[];
  permissions: string[];
  invitations: Invitation[];
  events: Log[];
  sender: string;
  configured: boolean;

  provider: boolean;
  cleanup: boolean;
};
type Task = {
  id: string;
  name: string;
  program_interest: string;
  status: string;
  next_action: string;
  due_at: string | null;
};
type Details = {
  timeline: { items: { kind: string; detail: string; created_at: string }[] };
  messages: { role: string; content: string; created_at: string }[];
};
const date = (v: string | null) =>
  v
    ? new Date(v).toLocaleString("en-IN", {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: "Asia/Kolkata",
      }) + " IST"
    : "Never";
const actions = {
  invite: "Invite staff",
  test: "Send test email",
  notice: "Send staff update",
  details: "Send sign-in details",
  edit: "Edit member",
  role: "Save custom role",
  transfer: "Reassign students",
  resend: "Resend invitation",
  reset: "Send reset email",
  revoke: "Revoke sessions and links",
  suspend: "Suspend access",
  restore: "Restore access",
};
type Action = keyof typeof actions;
type Props = {
  adminKey: string;
  identity: Permissions;
  logout: (all?: boolean) => void;
};
const tabs = [
  "Users & teams",
  "Roles & permissions",
  "Invitations",
  "Activity log",
  "Email & security",
  "Email templates",
];
const titles: Record<string, string> = {
  reports: "Aggregate reports",
  students: "All leads and assignments",
  chats: "All student chats",
  knowledge: "Knowledge base and reviewed answers",
  assigned: "Assigned students only",
  feedback: "Review feedback",
  settings: "Media and system settings",
  exports: "Masked exports",
};
function Events({ items }: { items: Log[] }) {
  return (
    <div>
      {items.map((x, i) => (
        <div key={i} className="staff-member">
          <b>{x.actor}</b>
          <span>
            {x.action.split(" ")[0].startsWith("mail_") ? (
              <>
                {x.action.split(" ")[0].replaceAll("_", " ")}
                <small>{x.action.split(" ")[1]}</small>
              </>
            ) : (
              x.action.replaceAll("_", " ")
            )}
          </span>
          <small>{x.target || "—"}</small>
          <small>{date(x.occurred_at)}</small>
        </div>
      ))}
      {!items.length && <p>No activity yet.</p>}
    </div>
  );
}
export function MySecurity({ adminKey, identity, logout }: Props) {
  const [events, setEvents] = useState<Log[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    crm<Log[]>(adminKey, "session/log")
      .then(setEvents)
      .catch((e) => setError(e.message));
  }, [adminKey]);
  return (
    <div className="staff-panel crm-panel">
      <h2>My security</h2>
      <div className="staff-row">
        <b>
          {identity.actor} · {identity.role}
        </b>
        <button className="staff-alert" onClick={() => logout(true)}>
          Sign out everywhere
        </button>
      </div>
      <p>
        Authenticator enabled. This tab’s session expires at{" "}
        {date(identity.expires || null)}. Use the password recovery link on the
        sign-in screen to change your password. Sign out everywhere also asks
        for your authenticator code again on every browser.
      </p>
      <h3>Recent activity</h3>
      {error && <p role="alert">{error}</p>}
      <Events items={events} />
    </div>
  );
}

export function StaffPanel({ adminKey, identity, logout }: Props) {
  const view = useFresh("access", (signal) => crm<Panel>(adminKey, "access", undefined, "GET", signal));
  const { data, at: checkedAt, reload: refresh } = view;
  const [section, setSection] = useState(tabs[0]);
  const [query, setQuery] = useState("");
  const [roleFilter, setRoleFilter] = useState("");
  const [team, setTeam] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [testTemplate, setTestTemplate] = useState("details");
  const [action, setAction] = useState<Action>();
  const [target, setTarget] = useState<Account>();
  const [custom, setCustom] = useState<Role>();
  const [code, setCode] = useState("");
  const [grants, setGrants] = useState<string[]>([]);
  function open(next: Action, member?: Account, role?: Role) {
    setAction(next);
    setTarget(member);
    setCustom(role);
    setCode("");
    setError("");
    setMessage("");
    setGrants(role?.permissions || []);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!action || busy) return;
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    setError("");
    try {
      const r = await crm<{ status: string }>(adminKey, "access", {
        action,
        user_id: target?.id,
        ...(action === "test" ? { test_template: testTemplate } : {}),
        code,
        ...fields,
        ...(action === "role" ? { permissions: grants } : {}),
      });
      setAction(undefined);
      setMessage(
        r.status === "accepted"
          ? "Resend accepted the email. Check delivery in Resend."
          : r.status === "failed"
            ? "Email failed. Check the verified sender and API key before resending."
            : r.status === "saved"
              ? "Changes saved."
              : r.status,
      );
      if (
        target?.handle === identity.actor &&
        (action === "edit" || action === "revoke")
      ) {
        logout();
        return;
      }
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      setCode("");
    }
  }
  if (!data)
    return (
      <div className="crm-panel">
        <LoadError view={view} />
        {view.waiting && <Skeleton label="Loading staff access…" tiles={4} rows={5} />}
      </div>
    );
  const users = data.users.filter(
    (x) =>
      (!team || team === x.team) &&
      (!roleFilter || roleFilter === x.role) &&
      [x.name, x.handle, x.email]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const teams = [...new Set(data.users.map((u) => u.team).filter(Boolean))];
  const metrics = [
    ["Staff", data.users.length],
    ["Active", data.users.filter((x) => x.status === "active").length],
    ["Pending", data.users.filter((x) => x.status === "pending").length],
    ["Teams", teams.length],
  ];
  const canReceive = (u: Account) =>
    u.status === "active" &&
    u.id !== target?.id &&
    data.roles
      .find((r) => r.name === u.role)
      ?.permissions.some((x) => x === "assigned" || x === "students");
  return (
    <div className="staff-panel">
      <div className="staff-row">
        <div>
          <div className="staff-eyebrow">SUPER ADMIN</div>
          <h2>Staff access</h2>
        </div>
        <div className="staff-actions">
          <RefreshButton view={view} className="" />
          <button className="staff-primary" onClick={() => open("invite")}>
            + Invite staff
          </button>
        </div>
      </div>
      <LoadError view={view} />
      <div className="staff-metrics">
        {metrics.map(([title, value]) => (
          <div className="crm-panel" key={title}>
            <small>{title}</small>
            <b>{value}</b>
          </div>
        ))}
      </div>
      <div className="staff-tabs">
        {tabs.map((t) => (
          <button
            key={t}
            aria-pressed={section === t}
            onClick={() => setSection(t)}
          >
            {t}
          </button>
        ))}
      </div>
      {message && (
        <p className="staff-inset" role="status">
          {message}
        </p>
      )}
      {!action && error && <p role="alert">{error}</p>}
      <div className="crm-panel staff-panel crm-renew" data-phase={view.phase || undefined}>
        {section === tabs[5] && (
          <MailLibrary
            adminKey={adminKey}
            configured={data.configured}
            sender={data.sender}
            refresh={refresh}
            test={(key) => {
              setTestTemplate(key);
              open("test");
            }}
            users={data.users}
            open={open}
          />
        )}
        {section === tabs[0] && (
          <>
            <div className="staff-filters">
              <input
                type="search"
                aria-label="Search team"
                placeholder="Search name, email or handle"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <select
                aria-label="Filter role"
                value={roleFilter}
                onChange={(e) => setRoleFilter(e.target.value)}
              >
                <option value="">All roles</option>
                {data.roles.map((r) => (
                  <option key={r.name}>{r.name}</option>
                ))}
              </select>
              <select
                aria-label="Filter team"
                value={team}
                onChange={(e) => setTeam(e.target.value)}
              >
                <option value="">All teams</option>
                {teams.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </div>
            {!users.length && <p>No matching team members.</p>}
            {users.map((u) => (
              <article key={u.id} className="staff-member">
                <div>
                  <b>{u.name}</b>
                  <small>{u.email}</small>
                  <small>
                    @{u.handle} · {u.assigned} assigned
                  </small>
                </div>
                <div>
                  {u.role}
                  <small>
                    {u.primary_owner ? "Primary owner" : u.team || "No team"}
                  </small>
                </div>
                <div>
                  <span className={"staff-status " + u.status}>{u.status}</span>
                  <small>
                    Last login
                    <br />
                    {date(u.last_login)}
                  </small>
                </div>
                <div className="staff-actions">
                  <button onClick={() => open("edit", u)}>Edit</button>
                  {u.status === "pending" && (
                    <button onClick={() => open("resend", u)}>Resend</button>
                  )}
                  {u.status === "active" && (
                    <button onClick={() => open("reset", u)}>Send reset</button>
                  )}
                  {u.assigned > 0 && (
                    <button onClick={() => open("transfer", u)}>
                      Reassign
                    </button>
                  )}
                  {u.status !== "suspended" && (
                    <button onClick={() => open("revoke", u)}>Revoke</button>
                  )}
                  {!u.primary_owner && u.handle !== identity.actor && (
                    <button
                      className="staff-alert"
                      onClick={() =>
                        open(
                          u.status === "suspended" ? "restore" : "suspend",
                          u,
                        )
                      }
                    >
                      {u.status === "suspended" ? "Restore" : "Suspend"}
                    </button>
                  )}
                </div>
              </article>
            ))}
          </>
        )}
        {section === tabs[1] && (
          <>
            <div className="staff-row">
              <h3>Access by role</h3>
              <button className="staff-primary" onClick={() => open("role")}>
                + Custom role
              </button>
            </div>
            <p>
              Only Super Admins can manage accounts, read security logs, export
              private data or confirm cleanup.
            </p>
            {data.roles.map((r) => (
              <div key={r.name} className="staff-inset">
                <div className="staff-row">
                  <b>{r.name}</b>
                  {r.built_in ? (
                    <small>Built-in</small>
                  ) : (
                    <button onClick={() => open("role", undefined, r)}>
                      Edit permissions
                    </button>
                  )}
                </div>
                <p>{r.permissions.map((x) => titles[x]).join(" · ")}</p>
              </div>
            ))}
          </>
        )}
        {section === tabs[2] && (
          <>
            <h3>Invitations & password recovery</h3>
            <p>
              Accepted means Resend received the request. Check the email ID in
              Resend for delivery or bounces.
            </p>
            {data.invitations.map((i, n) => (
              <div key={n} className="staff-member">
                <b>
                  {i.handle} · {i.kind}
                </b>
                <div>
                  <span className={"staff-status " + i.delivery}>
                    {i.delivery}
                  </span>
                  <small>{date(i.created_at)}</small>
                </div>
                <small>
                  {i.used_at
                    ? "Used or revoked"
                    : Date.parse(i.expires_at) < checkedAt
                      ? "Expired"
                      : "Expires " + date(i.expires_at)}
                </small>
                <small>{i.email_id || "No receipt"}</small>
              </div>
            ))}
          </>
        )}
        {section === tabs[3] && (
          <>
            <h3>Recent access activity</h3>
            <Events items={data.events} />
          </>
        )}
        {section === tabs[4] && (
          <>
            <h3>Email & security</h3>
            <div className="staff-inset">
              <b>Resend · {data.configured ? "Configured" : "Needs setup"}</b>
              <p>{data.sender || "No sender configured"}</p>
              <p>
                Change the sender in the Render backend. Domain and delivery
                status are available in Resend.
              </p>
            </div>
            <div className="staff-inset">
              <b>
                Supabase Auth · {data.provider ? "Configured" : "Needs setup"}
              </b>
              <p>
                All staff require an authenticator. Invitations last 24 hours
                and recovery links last 15 minutes.
              </p>
            </div>
            <div className="staff-inset">
              <b>Permanent deletion · {data.cleanup ? "Enabled" : "Locked"}</b>
              <p>
                Requires a Super Admin, a preview, a typed confirmation and a
                fresh code.
              </p>
            </div>
          </>
        )}
      </div>
      {action && (
        <Dialog
          title={actions[action]}
          close={() => {
            if (!busy) setAction(undefined);
          }}
        >
          <form className="staff-form" onSubmit={submit}>
            {target && (
              <p>
                {target.email} · {target.role}
              </p>
            )}
            {(action === "invite" || action === "edit") && (
              <>
                <label>
                  Full name
                  <input
                    name="name"
                    required
                    maxLength={64}
                    defaultValue={target?.name}
                  />
                </label>
                {action === "invite" && (
                  <>
                    <label>
                      Staff email
                      <input type="email" name="email" required />
                    </label>
                    <label>
                      Staff handle
                      <input
                        name="handle"
                        required
                        pattern="[a-z0-9][a-z0-9._\-]{1,47}"
                        placeholder="e.g. priya"
                      />
                    </label>
                  </>
                )}
                <div className="crm-fields">
                  <label>
                    Team
                    <input
                      name="team"
                      list="staffTeams"
                      defaultValue={target?.team}
                      maxLength={64}
                    />
                  </label>
                  <datalist id="staffTeams">
                    {teams.map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </datalist>
                  <label>
                    Mobile (optional)
                    <input
                      name="phone"
                      type="tel"
                      defaultValue={target?.phone}
                      maxLength={32}
                    />
                  </label>
                </div>
                <label>
                  Role
                  <select
                    name="role"
                    defaultValue={target?.role || "Counsellor"}
                  >
                    {data.roles
                      .filter(
                        (r) =>
                          (!target?.primary_owner &&
                            target?.handle !== identity.actor) ||
                          r.name === target?.role,
                      )
                      .map((r) => (
                        <option key={r.name}>{r.name}</option>
                      ))}
                  </select>
                </label>
                <small>
                  {action === "invite"
                    ? "A one-time link lets this person set a password and authenticator."
                    : "Saving revokes existing sessions and setup links. Resend pending invites after editing."}
                </small>
              </>
            )}
            {action === "role" && (
              <>
                <label>
                  Role name
                  <input
                    required
                    name="role"
                    readOnly={!!custom}
                    defaultValue={custom?.name}
                    maxLength={40}
                  />
                </label>
                <small>
                  Choose assigned students alone for restricted access. Masked
                  exports require leads or chats.
                </small>
                {data.permissions.map((p) => (
                  <label className="staff-check" key={p}>
                    <input
                      type="checkbox"
                      checked={grants.includes(p)}
                      onChange={(e) =>
                        setGrants(
                          e.target.checked
                            ? [...grants, p]
                            : grants.filter((x) => x !== p),
                        )
                      }
                    />
                    {titles[p]}
                  </label>
                ))}
              </>
            )}
            {action === "transfer" && (
              <label>
                Transfer all {target?.assigned} students to
                <select name="recipient_id" required defaultValue="">
                  <option value="">Select active staff</option>
                  {data.users.filter(canReceive).map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} · {u.handle}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {action === "test" && (
              <p>
                This sends the selected staff email as a test to your own
                account,{" "}
                {data.users.find((u) => u.handle === identity.actor)?.email}. It
                will not create a setup or reset link.
              </p>
            )}
            {action === "details" && (
              <p>
                The member will receive their sign-in email, current role and a
                link to the staff portal. Their password stays private.
              </p>
            )}
            {action === "notice" && (
              <>
                <label>
                  Team update
                  <textarea
                    name="message"
                    required
                    minLength={1}
                    maxLength={500}
                    placeholder="Write a short update for this staff member."
                  />
                </label>
                <small>
                  Plain text only. Leave out student details, links, passwords
                  and one-time codes. The email includes the official portal
                  link.
                </small>
              </>
            )}
            {action === "reset" && (
              <p>
                The member will need their existing authenticator and the link
                emailed to them. The link expires in 15 minutes.
              </p>
            )}
            {action === "suspend" && (
              <p>
                This immediately revokes sessions and setup links. You can
                restore access later.
              </p>
            )}
            <label>
              Fresh authenticator code
              <input
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                autoComplete="one-time-code"
                required
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            {error && (
              <p className="staff-alert" role="alert">
                {error}
              </p>
            )}
            <button className="staff-primary" disabled={busy}>
              {busy ? "Saving…" : actions[action]}
            </button>
          </form>
        </Dialog>
      )}
    </div>
  );
}

export function MyStudents({ adminKey }: { adminKey: string }) {
  const view = useFresh("assigned", (signal) => crm<Task[]>(adminKey, "assigned", undefined, "GET", signal));
  const items = view.data || [];
  const fresh = changedRows(view.data, view.before);
  const [open, setOpen] = useState<Task>();
  const [details, setDetails] = useState<Details>();
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function show(task: Task, save = false) {
    if (busy) return;
    setBusy(true);
    setOpen(task);
    setError("");
    try {
      setDetails(
        await crm<Details>(
          adminKey,
          "assigned/" + task.id,
          save ? { note } : undefined,
        ),
      );
      setNote("");
    } catch (e) {
      setDetails(undefined);
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="staff-panel crm-panel">
      <div className="staff-row">
        <h2>My students{view.data && " · " + items.length}</h2>
        <RefreshButton view={view} found={foundText(fresh.size)} className="" />
      </div>
      <LoadError view={view} />
      {view.waiting && <Skeleton label="Loading your students…" />}
      {error && !open && <p role="alert">{error}</p>}
      {view.data && !items.length && <p>There are no students assigned to you yet.</p>}
      {items.map((u) => (
        <div key={u.id} className={"staff-member" + (view.phase === "done" && fresh.has(u.id) ? " crm-new" : "")}>
          <b>{u.name || "Student"}</b>
          <span>
            {u.program_interest} · {u.status}
          </span>
          <small>
            {u.next_action || "No next action"}
            {u.due_at && " · " + date(u.due_at)}
          </small>
          <button onClick={() => show(u)}>Review & follow up</button>
        </div>
      ))}
      {open && (
        <Dialog
          title={open.name || "Student"}
          close={() => {
            if (!busy) {
              setOpen(undefined);
              setDetails(undefined);
              setNote("");
            }
          }}
        >
          {error && <p role="alert">{error}</p>}
          {details && (
            <>
              <form
                className="staff-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  void show(open, true);
                }}
              >
                <label>
                  Follow-up note
                  <textarea
                    required
                    maxLength={1200}
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                  />
                </label>
                <button className="staff-primary" disabled={busy}>
                  Save note
                </button>
              </form>
              <h3>Activity</h3>
              {details.timeline.items.map((x, i) => (
                <article key={i}>
                  <b>{x.kind}</b> · {x.detail}
                  <small> {date(x.created_at)}</small>
                </article>
              ))}
              <h3>Conversation</h3>
              {details.messages.map((x, i) => (
                <article key={i}>
                  <b>{x.role}</b>
                  <p>{x.content}</p>
                </article>
              ))}
            </>
          )}
        </Dialog>
      )}
    </div>
  );
}
