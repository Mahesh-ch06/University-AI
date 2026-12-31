import { StudentDetails } from "./StudentDetails";
import { Admissions, Dates, type Navigate } from "./Admissions";
import { SitePicker } from "./SitePicker";
import { period, SITE_NOTES } from "../../services/crm";
import {
  DEFAULT_LEAD_HOSTEL_FILTERS,
  type LeadHostelFilters,
  type LeadListResponse,
  type ProspectiveLeadItem,
} from "../../services/api";
import { HOME_STATE_NAMES } from "../../data/homeStates";
import { HostelInsightsPanel } from "./HostelInsightsPanel";
import { LanguageInsightsPanel } from "./LanguageInsightsPanel";
import { LANGUAGES, SCRIPTS, languageByCode } from "../../i18n";
import { useState } from "react";
import { safeSession } from "../../utils/safeStorage";
import "./LeadsTab.css";
import { formatAdminDate, formatAdminShortDateTime, formatAdminTime } from "./adminFormat";
import { capturedFrom, requestLabel, shortLink, consent, noContactLabel, programme } from "./leadSource";
import { LoadError, RefreshButton, Skeleton } from "./Refresh";
import { changedRows, foundText, type Fresh } from "./useFresh";

type LeadsView = "list" | "hostel" | "language";
const STATUS_OPTIONS: [string, string][] = [
  ["new", "New"],
  ["contacted", "Contacted"],
  ["counselled", "Counselled"],
  ["applied", "Applied"],
  ["enrolled", "Enrolled"],
  ["lost", "Lost"],
  ["do_not_contact", "Do not contact"],
];
const LEAD_VIEWS: { key: LeadsView; label: string }[] = [
  { key: "list", label: "Leads" },
  { key: "hostel", label: "Hostel & regions" },
  { key: "language", label: "Languages" },
];

interface LeadsTabProps {
  adminKey: string;
  actor: string;
  list: Fresh<LeadListResponse>;
  go: Navigate;
  leadSearch: string;
  setLeadSearch: (v: string) => void;
  leadProgramFilter: string;
  setLeadProgramFilter: (v: string) => void;
  leadSourceFilter: string;
  setLeadSourceFilter: (v: string) => void;
  leadStatusFilter: string;
  setLeadStatusFilter: (v: string) => void;
  leadHostelFilters?: LeadHostelFilters;
  setLeadHostelFilters?: (v: LeadHostelFilters) => void;
  leadPage: number;
  setLeadPage: (fn: number | ((p: number) => number)) => void;
  leadPageSize: number;
  isExportingLeads: boolean;
  updatingLeadId: string | null;
  onExportLeads?: () => void;
  showReport?: boolean;
  onUpdateLeadStatus: (leadId: string, status: string) => void;
  onViewLeadChat: (lead: ProspectiveLeadItem) => void;
  onOpenLiveStudentChat: (convId: string) => void;
}

const shortDate = formatAdminShortDateTime;

export function LeadsTab({
  adminKey,
  actor,
  leadHostelFilters = DEFAULT_LEAD_HOSTEL_FILTERS,
  setLeadHostelFilters,
  list,
  go,
  leadSearch,
  setLeadSearch,
  leadProgramFilter,
  setLeadProgramFilter,
  leadSourceFilter,
  setLeadSourceFilter,
  leadStatusFilter,
  setLeadStatusFilter,
  leadPage,
  setLeadPage,
  leadPageSize,
  isExportingLeads,
  updatingLeadId,
  onExportLeads, showReport=true,
  onUpdateLeadStatus,
  onViewLeadChat,
  onOpenLiveStudentChat,
}: LeadsTabProps) {
  const setHostel = (patch: Partial<LeadHostelFilters>) => {
    setLeadHostelFilters?.({ ...leadHostelFilters, ...patch });
    setLeadPage(1);
  };
  // The list is the tab's daily work, so it opens first; the two insight panels are one tap away.
  const [view, setView] = useState<LeadsView>("list");
  // Keep the worklist visible until staff need more filters.
  const [filtersOpen, setFiltersOpen] = useState(false);
  // The rows of the filters before stay, faded, until the new ones are here.
  const page = list.data || list.last;
  const leads = page?.items || [];
  const leadsTotal = page?.total || 0;
  const fresh = changedRows(list.data?.items, list.before?.items);
  const flash = (id: string) => (list.phase === "done" && fresh.has(id) ? "crm-new" : undefined);
  const [profile, setProfile] = useState<ProspectiveLeadItem>();
  const [board, setBoard] = useState(false);
  const [compact, setCompact] = useState(false);
  const [saved, setSaved] = useState(() => !!safeSession.getItem("sru_admission_view"));
  function saveFilters() {
    safeSession.setItem(
      "sru_admission_view",
      JSON.stringify({
        filters: leadHostelFilters,
        program: leadProgramFilter,
        source: leadSourceFilter,
        status: leadStatusFilter,
      }),
    );
    setSaved(true);
  }
  function restoreFilters() {
    try {
      const { filters, program, source, status } = JSON.parse(safeSession.getItem("sru_admission_view") || "");
      setLeadHostelFilters?.({
        ...filters,
        ...(filters.preset && filters.preset !== "Custom" ? period(filters.preset) : {}),
      });
      setLeadProgramFilter(program);
      setLeadSourceFilter(source);
      setLeadStatusFilter(status);
      setLeadPage(1);
      setLeadSearch("");
    } catch {
      setSaved(false);
    }
  }
  const activeFilters =
    [
      leadProgramFilter,
      leadSourceFilter,
      leadStatusFilter,
      leadHostelFilters.homeState,
      leadHostelFilters.hostel,
      leadHostelFilters.language ?? "all",
    ].filter((v) => v !== "all").length +
    [
      leadHostelFilters.website,
      leadHostelFilters.owner,
      leadHostelFilters.request_type,
      leadHostelFilters.queue,
      leadHostelFilters.placement,
      leadHostelFilters.campaign,
      leadHostelFilters.consent,
    ].filter(Boolean).length;
  const clearFilters = () => {
    setLeadProgramFilter("all");
    setLeadSourceFilter("all");
    setLeadStatusFilter("all");
    setLeadSearch("");
    setLeadPage(1);
    setLeadHostelFilters?.({ ...DEFAULT_LEAD_HOSTEL_FILTERS, ...period() });
  };
  return (
    <div className="tab-pane-container">
      <div className="lead-views" role="tablist" aria-label="Leads views">
        {LEAD_VIEWS.map((v) => (
          <button
            key={v.key}
            type="button"
            role="tab"
            id={`lead-view-${v.key}`}
            aria-selected={view === v.key}
            aria-controls={`lead-panel-${v.key}`}
            className={view === v.key ? "on" : ""}
            onClick={() => setView(v.key)}
          >
            {v.label}
            {v.key === "list" && page && <span className="lead-views-count">{leadsTotal}</span>}
          </button>
        ))}
      </div>

      {view === "hostel" && (
        <div role="tabpanel" id="lead-panel-hostel" aria-labelledby="lead-view-hostel">
          <HostelInsightsPanel
            adminKey={adminKey}
            initialRange={leadHostelFilters}
            onFilterState={(state, range) => {
              setHostel({
                dateFrom: range.dateFrom,
                dateTo: range.dateTo,
                preset: range.dateFrom ? "Custom" : "All records",
                homeState: state,
                hostel: "yes",
              });
              setView("list");
            }}
          />
        </div>
      )}
      {view === "language" && (
        <div role="tabpanel" id="lead-panel-language" aria-labelledby="lead-view-language">
          <LanguageInsightsPanel
            initialRange={leadHostelFilters}
            adminKey={adminKey}
          />
        </div>
      )}

      {view === "list" && (
        <div
          role="tabpanel"
          id="lead-panel-list"
          aria-labelledby="lead-view-list"
          className="tab-pane-container"
        >
          {profile && (
            <StudentDetails
              lead={profile}
              adminKey={adminKey}
              close={() => setProfile(undefined)}
              chat={() => onViewLeadChat(profile)}
            />
          )}
          <div className="crm-line">
            <Dates value={leadHostelFilters} onChange={(r) => setHostel({ ...r, queue: undefined })} />
            <div className="crm-segment">
              <button aria-pressed={!board} onClick={() => setBoard(false)}>
                List
              </button>
              <button aria-pressed={board} onClick={() => setBoard(true)}>
                Board
              </button>
            </div>
          </div>
          {leadHostelFilters.dateFrom && (
            <details
              className="crm-trend"
              open={!!leadHostelFilters.preset && leadHostelFilters.preset !== "Custom"}
            >
              <summary>New leads by capture date · All students</summary>
              {showReport&&<Admissions mode="students" range={leadHostelFilters} go={go} adminKey={adminKey} />}
            </details>
          )}
          <div className="crm-flex">
            <button
              className="crm-quiet"
              onClick={() =>
                go("chats", {
                  span: {
                    dateFrom: leadHostelFilters.dateFrom,
                    dateTo: leadHostelFilters.dateTo,
                    preset: leadHostelFilters.preset,
                  },
                  website: leadHostelFilters.website,
                })
              }
            >
              Chat activity →
            </button>
            {actor !== "Staff" && actor !== "Shared admin" && (
              <button className="crm-quiet" onClick={() => setHostel({ owner: actor })}>
                Mine
              </button>
            )}
            <button
              className="crm-quiet"
              aria-pressed={leadHostelFilters.queue === "due"}
              onClick={() => go("leads", { queue: "due" })}
            >
              Due today
            </button>
            <button
              className="crm-quiet"
              aria-pressed={leadHostelFilters.queue === "overdue"}
              onClick={() => go("leads", { queue: "overdue" })}
            >
              Overdue
            </button>
            <button
              className="crm-quiet"
              aria-pressed={leadHostelFilters.owner === "unassigned"}
              onClick={() => go("leads", { owner: "unassigned" })}
            >
              Unassigned today
            </button>
            {leadHostelFilters.website && (
              <button className="crm-quiet" onClick={() => setHostel({ website: "" })}>
                {leadHostelFilters.website} ×
              </button>
            )}
            {leadHostelFilters.queue && (
              <button className="crm-quiet" onClick={clearFilters}>
                Clear queue ×
              </button>
            )}
          </div>
          <div className="admin-toolbar-card lead-toolbar">
            <div className="crm-line crm-tools">
              <small>{page ? leadsTotal.toLocaleString("en-IN") + (leadsTotal === 1 ? " matching lead" : " matching leads") : "Loading…"}</small>
              <div className="crm-flex">
                <button
                  className="crm-name"
                  title="Keep the filters in this tab without saving the search text"
                  onClick={saveFilters}
                >
                  {saved ? "Update saved filters" : "Save filters"}
                </button>
                {saved && (
                  <button className="crm-name" onClick={restoreFilters}>
                    Use saved filters
                  </button>
                )}
                <button
                  className="crm-name crm-density"
                  aria-pressed={compact}
                  onClick={() => setCompact(!compact)}
                >
                  {compact ? "Show details" : "Compact rows"}
                </button>
              </div>
            </div>
            <div className="lead-toolbar-top">
              <div className="admin-search-wrap">
                <input
                  type="search"
                  className="admin-input-search"
                  aria-label="Search leads by name or mobile number"
                  placeholder="Search name or mobile number"
                  value={leadSearch}
                  onChange={(e) => {
                    setLeadSearch(e.target.value);
                    setLeadPage(1);
                  }}
                />
                {leadSearch && (
                  <button
                    type="button"
                    className="search-clear-btn"
                    aria-label="Clear search"
                    onClick={() => {
                      setLeadSearch("");
                      setLeadPage(1);
                    }}
                  >
                    ✕
                  </button>
                )}
              </div>
              <button
                type="button"
                className="admin-btn-secondary lead-filter-toggle"
                aria-expanded={filtersOpen}
                aria-controls="lead-filter-panel"
                onClick={() => setFiltersOpen((v) => !v)}
              >
                {filtersOpen ? "Hide filters" : "Filters"}
                {activeFilters > 0 && (
                  <span className="lead-filter-count" aria-label={`${activeFilters} active`}>
                    {activeFilters}
                  </span>
                )}
              </button>
              <div className="toolbar-actions">
                <RefreshButton view={list} found={foundText(fresh.size)} className="admin-btn-secondary" />
                <button
                  type="button"
                  className="admin-btn-primary"
                  style={!onExportLeads?{display:"none"}:undefined} onClick={onExportLeads}
                  disabled={isExportingLeads}
                  title="Download the leads that match these filters"
                >
                  {isExportingLeads ? "Exporting..." : "Export CSV"}
                </button>
              </div>
            </div>

            <div id="lead-filter-panel" className={`lead-filters${filtersOpen ? " is-open" : ""}`}>
              <label className="lead-filter">
                <span>Programme</span>
                <select
                  className="admin-select"
                  value={leadProgramFilter}
                  onChange={(e) => {
                    setLeadProgramFilter(e.target.value);
                    setLeadPage(1);
                  }}
                >
                  <option value="all">All programmes</option>
                  <option value="B.Tech CSE">B.Tech CSE</option>
                  <option value="B.Tech ECE">B.Tech ECE</option>
                  <option value="B.Tech AI & Data Science">B.Tech AI & Data Science</option>
                  <option value="B.Tech Mechanical">B.Tech Mechanical</option>
                  <option value="B.Tech Civil">B.Tech Civil</option>
                  <option value="B.Tech EEE">B.Tech EEE</option>
                  <option value="BBA">BBA</option>
                  <option value="MBA">MBA</option>
                </select>
              </label>

              <label className="lead-filter">
                <span>Capture method</span>
                <select
                  className="admin-select"
                  value={leadSourceFilter}
                  onChange={(e) => {
                    setLeadSourceFilter(e.target.value);
                    setLeadPage(1);
                  }}
                >
                  <option value="all">All sources</option>
                  <option value="chat_inquiry">Chat</option>
                  <option value="calculator">Fee calculator</option>
                </select>
              </label>

              <label className="lead-filter">
                <span>Admission status</span>
                <select
                  className="admin-select"
                  value={leadStatusFilter}
                  onChange={(e) => {
                    setLeadStatusFilter(e.target.value);
                    setLeadPage(1);
                  }}
                >
                  <option value="all">All statuses</option>
                  {STATUS_OPTIONS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="lead-filter">
                <span>Home state</span>
                <select
                  className="admin-select"
                  value={leadHostelFilters.homeState}
                  onChange={(e) => setHostel({ homeState: e.target.value })}
                >
                  <option value="all">All states</option>
                  <option value="not_provided">Not provided</option>
                  {HOME_STATE_NAMES.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="lead-filter">
                <span>Hostel interest</span>
                <select
                  className="admin-select"
                  value={leadHostelFilters.hostel}
                  onChange={(e) => setHostel({ hostel: e.target.value as LeadHostelFilters["hostel"] })}
                >
                  <option value="all">Any</option>
                  <option value="yes">Hostel interested</option>
                  <option value="no">Not hostel interested</option>
                </select>
              </label>

              <label className="lead-filter">
                <span>Preferred language</span>
                <select
                  className="admin-select"
                  value={leadHostelFilters.language ?? "all"}
                  onChange={(e) => setHostel({ language: e.target.value })}
                >
                  <option value="all">Any</option>
                  <option value="not_selected">Not selected</option>
                  {LANGUAGES.map((l) => (
                    <option key={l.code} value={l.code}>
                      {l.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="lead-filter">
                <span>Website</span>
                <SitePicker
                  adminKey={adminKey}
                  value={leadHostelFilters.website || ""}
                  onChange={(website) => setHostel({ website })}
                />
              </label>
              <label className="lead-filter">
                <span>Lead owner</span>
                <input
                  type="search"
                  className="admin-select"
                  placeholder="Counsellor"
                  value={leadHostelFilters.owner || ""}
                  onChange={(e) => setHostel({ owner: e.target.value })}
                />
              </label>
              <label className="lead-filter">
                <span>Request type</span>
                <select
                  className="admin-select"
                  value={leadHostelFilters.request_type || ""}
                  onChange={(e) => setHostel({ request_type: e.target.value })}
                >
                  <option value="">All requests</option>
                  <option value="callback">Callback</option>
                  <option value="campus_visit">Campus visit</option>
                  <option value="registration">Registration</option>
                  <option value="fee_enquiry">Fees</option>
                  <option value="mobile_shared">Number saved</option>
                </select>
              </label>
              {(["placement", "campaign"] as const).map((key) => (
                <label className="lead-filter" key={key}>
                  <span>{key === "placement" ? "Placement" : "Campaign"}</span>
                  <input
                    type="search"
                    className="admin-select"
                    value={leadHostelFilters[key] || ""}
                    placeholder={"Exact " + key}
                    onChange={(e) => setHostel({ [key]: e.target.value })}
                  />
                </label>
              ))}
              <label className="lead-filter">
                <span>Contact permission</span>
                <select
                  className="admin-select"
                  value={leadHostelFilters.consent || ""}
                  onChange={(e) => setHostel({ consent: e.target.value })}
                >
                  <option value="">Any permission</option>
                  <option value="permitted">Contact permitted</option>
                  <option value="blocked">No permission</option>
                </select>
              </label>
              {activeFilters > 0 && (
                <button type="button" className="admin-btn-secondary lead-clear" onClick={clearFilters}>
                  Clear filters
                </button>
              )}
            </div>
          </div>

          {board && (
            <small>Board shows the current page. Change a stage with the menu on a student card.</small>
          )}
          <LoadError view={list} />
          <div className="admin-table-card crm-renew" data-phase={list.phase || undefined}
            data-old={list.data || !page ? undefined : ""}>
            {!page ? (
              list.waiting && <Skeleton rows={8} label="Loading students…" />
            ) : leads.length === 0 ? (
              <div className="admin-empty-state">
                <h3>No leads found</h3>
                <p>
                  {leadSearch || activeFilters > 0
                    ? "No leads match these filters. Clear the search or a filter to see more."
                    : "Students who share their mobile number in the chat or the fee calculator appear here."}
                </p>
              </div>
            ) : board ? (
              <div className="crm-board" aria-label="Admissions stages on current page">
                {STATUS_OPTIONS.map(([stage, label]) => {
                  const rows = leads.filter(
                    (l) =>
                      l.status === stage ||
                      (stage === "new" && l.status === "interested") ||
                      (stage === "lost" && l.status === "rejected"),
                  );
                  return (
                    <section key={stage}>
                      <h3>
                        {label} · {rows.length}
                      </h3>
                      {rows.map((l) => (
                        <div key={l.id} className={flash(l.id)}>
                          <button className="crm-quiet" onClick={() => setProfile(l)}>
                            {l.name || "Name not given"}
                          </button>
                          <p>{programme(l) || "Programme not given"}</p>
                          <small>{requestLabel(l)}</small>
                          <select
                            aria-label="Move student to stage"
                            value={stage}
                            disabled={stage === "do_not_contact" || updatingLeadId === l.id}
                            onChange={(e) => onUpdateLeadStatus(l.id, e.target.value)}
                          >
                            {STATUS_OPTIONS.map(([k, n]) => (
                              <option key={k} value={k}>
                                {n}
                              </option>
                            ))}
                          </select>
                        </div>
                      ))}
                    </section>
                  );
                })}
              </div>
            ) : (
              <div className="admin-table-wrapper">
                <table className={"admin-clean-table lead-table" + (compact ? " crm-compact" : "")}>
                  <thead>
                    <tr>
                      <th className="col-name">Student</th>
                      <th className="col-program">Programme</th>
                      <th className="col-source">Request</th>
                      <th className="col-state">Home state / hostel</th>
                      <th className="col-lang">Language</th>
                      <th className="col-date">Captured</th>
                      <th className="col-status">Status</th>
                      <th className="col-actions">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {leads.map((lead) => {
                      return (
                        <tr key={lead.id} className={"lead-row " + (flash(lead.id) || "")}>
                          <td className="col-name" data-label="Student">
                            <button className="crm-name" onClick={() => setProfile(lead)}>
                              {lead.name || "Name not given"}
                            </button>
                            <span className="lead-sub-date">
                              {consent(lead) ? "•••• " + lead.phone.slice(-4) : noContactLabel(lead)}
                            </span>
                            {Array.isArray(lead.metadata?.update_questions) &&
                              lead.metadata.update_questions.length > 0 && (
                                <details className="lead-followup">
                                  <summary>University follow-up</summary>
                                  {lead.metadata.update_questions.map((q: unknown, i: number) =>
                                    typeof q === "string" ? <p key={i}>{q}</p> : null,
                                  )}
                                </details>
                              )}
                          </td>
                          <td className="col-program" data-label="Programme">
                            {programme(lead) ? (
                              <span className={lead.program_asked ? "program-badge is-asked" : "program-badge"}>
                                {programme(lead)}
                              </span>
                            ) : (
                              <span className="cell-muted">Not given</span>
                            )}
                            {(lead.score || lead.exam_type) && (
                              <div className="score-cell">
                                {lead.score && <span className="score-val">{lead.score}</span>}
                                {lead.exam_type && <span className="exam-type-val">{lead.exam_type}</span>}
                              </div>
                            )}
                          </td>
                          <td className="col-source" data-label="Request">
                            <span className={`source-pill source-${lead.source}`}>{requestLabel(lead)}</span>
                          </td>
                          <td className="col-state" data-label="Home state / hostel">
                            <div className="lead-state-cell">
                              <span>{lead.home_state || <span className="cell-muted">Not provided</span>}</span>
                              {lead.state_captured_at && (
                                <span className="lead-sub-date">
                                  State given {shortDate(lead.state_captured_at)}
                                </span>
                              )}
                              {lead.hostel_interested ? (
                                <span className="hostel-pill">Hostel interested</span>
                              ) : (
                                <span className="lead-sub-date">Hostel not mentioned</span>
                              )}
                              {lead.hostel_interested && lead.hostel_interest_at && (
                                <span className="lead-sub-date">
                                  Since {shortDate(lead.hostel_interest_at)}
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="col-lang" data-label="Language">
                            <div className="lead-state-cell">
                              {lead.preferred_language ? (
                                <>
                                  <span title="Chosen by the student">
                                    {languageByCode(lead.preferred_language)?.name || lead.preferred_language}
                                    {lead.preferred_script && (
                                      <span className="lead-sub-date">
                                        {" "}
                                        ·{" "}
                                        {lead.preferred_script === "Latn"
                                          ? "English letters"
                                          : SCRIPTS[lead.preferred_script]?.name || lead.preferred_script}
                                      </span>
                                    )}
                                  </span>
                                  {lead.language_preference_updated_at && (
                                    <span className="lead-sub-date">
                                      Chosen {shortDate(lead.language_preference_updated_at)}
                                    </span>
                                  )}
                                </>
                              ) : (
                                <span className="cell-muted">Not selected</span>
                              )}
                              {lead.last_detected_language && (
                                <span
                                  className="lead-sub-date"
                                  title="Detected automatically from messages, not chosen"
                                >
                                  Detected:{" "}
                                  {languageByCode(lead.last_detected_language)?.name ||
                                    lead.last_detected_language}
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="col-date" data-label="Captured">
                            <time dateTime={lead.created_at} className="lead-captured">
                              <span>{formatAdminDate(lead.created_at)}</span>
                              <span className="lead-sub-date">{formatAdminTime(lead.created_at)}</span>
                            </time>
                            <CapturedFromCell lead={lead} />
                          </td>
                          <td className="col-status" data-label="Status">
                            <select
                              className={`status-select status-${lead.status}`}
                              aria-label={`Admission status for ${lead.name || lead.phone}`}
                              value={
                                lead.status === "interested"
                                  ? "new"
                                  : lead.status === "rejected"
                                    ? "lost"
                                    : lead.status
                              }
                              disabled={updatingLeadId === lead.id || lead.status === "do_not_contact"}
                              onChange={(e) => onUpdateLeadStatus(lead.id, e.target.value)}
                            >
                              {STATUS_OPTIONS.map(([value, label]) => (
                                <option key={value} value={value}>
                                  {label}
                                </option>
                              ))}
                            </select>
                          </td>
                          <td className="col-actions" data-label="Actions">
                            <div className="lead-actions-flex">
                              <button
                                type="button"
                                className="admin-btn-action-view"
                                title="Open student details"
                                onClick={() => setProfile(lead)}
                              >
                                Details
                              </button>
                              {lead.conversation_id && (
                                <button className="crm-quiet" onClick={() => onViewLeadChat(lead)}>
                                  Chat
                                </button>
                              )}
                              {lead.conversation_id ? (
                                <button
                                  type="button"
                                  className="crm-quiet"
                                  title="Open this conversation as the student sees it (new tab)"
                                  onClick={() => onOpenLiveStudentChat(lead.conversation_id!)}
                                >
                                  Live ↗
                                </button>
                              ) : null}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {leadsTotal > leadPageSize && (
              <div className="admin-pagination-footer">
                <span className="pagination-info">
                  Showing {Math.min((leadPage - 1) * leadPageSize + 1, leadsTotal)}–
                  {Math.min(leadPage * leadPageSize, leadsTotal)} of {leadsTotal} leads
                </span>
                <div className="pagination-ctrls">
                  <button
                    className="admin-btn-secondary"
                    disabled={leadPage <= 1}
                    onClick={() => setLeadPage((p) => Math.max(1, p - 1))}
                  >
                    ← Previous
                  </button>
                  <span className="pagination-page-label">
                    Page {leadPage} of {Math.ceil(leadsTotal / leadPageSize)}
                  </span>
                  <button
                    className="admin-btn-secondary"
                    disabled={leadPage >= Math.ceil(leadsTotal / leadPageSize)}
                    onClick={() => setLeadPage((p) => p + 1)}
                  >
                    Next →
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

/** Where the lead came from (Dec 2026): the page (a link staff can open) and what sent the student there. */
function CapturedFromCell({ lead }: { lead: ProspectiveLeadItem }) {
  const { page, landing, via } = capturedFrom(lead);
  const site = page ? null : lead.website;
  if (!page && !via && !site)
    return <span className="lead-sub-date lead-origin-unknown">Source page not recorded</span>;
  return (
    <div className="lead-origin">
      {site && <span title={SITE_NOTES[site]}>{site}</span>}
      {page && (
        <a
          href={page.href}
          target="_blank"
          rel="noopener noreferrer"
          className="lead-origin-link"
          title={page.href}
          aria-label={shortLink(page, 128)}
        >
          {page.hostname}
        </a>
      )}
      {landing && (
        <span className="lead-sub-date" title={landing.href}>
          Landed on {shortLink(landing, 32)}
        </span>
      )}
      {via && !(site && via in SITE_NOTES) && <span className="lead-sub-date lead-origin-via">{via}</span>}
    </div>
  );
}
