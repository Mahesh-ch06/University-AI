import { DEFAULT_LEAD_HOSTEL_FILTERS, type LeadHostelFilters, type LeadStats, type ProspectiveLeadItem } from "../../services/api";
import { HOME_STATE_NAMES } from "../../data/homeStates";
import { HostelInsightsPanel } from "./HostelInsightsPanel";
import { LanguageInsightsPanel } from "./LanguageInsightsPanel";
import { LANGUAGES, SCRIPTS, languageByCode } from "../../i18n";
import { useState } from "react";
import "./LeadsTab.css";
import { formatAdminDate, formatAdminShortDateTime, formatAdminTime } from "./adminFormat";
import { capturedFrom, requestLabel, shortLink } from "./leadSource";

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
  leads: ProspectiveLeadItem[];
  leadsTotal: number;
  leadStats: LeadStats | null;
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
  leadsRefreshedAt?: number;
  leadPage: number;
  setLeadPage: (fn: number | ((p: number) => number)) => void;
  leadPageSize: number;
  isExportingLeads: boolean;
  updatingLeadId: string | null;
  formatProgramInterest: (programInterest: string | null | undefined, metadata?: Record<string, any> | null) => string;
  onRefresh: () => void;
  onExportLeads: () => void;
  onUpdateLeadStatus: (leadId: string, status: string) => void;
  onViewLeadChat: (lead: ProspectiveLeadItem) => void;
  onOpenLiveStudentChat: (convId: string) => void;
}

const shortDate = formatAdminShortDateTime;

export function LeadsTab({
  adminKey,
  leadHostelFilters = DEFAULT_LEAD_HOSTEL_FILTERS,
  setLeadHostelFilters,
  leadsRefreshedAt = 0,
  leads,
  leadsTotal,
  leadStats,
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
  formatProgramInterest,
  onRefresh,
  onExportLeads,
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
  // Phones fold the filters behind one button; laptops always show them (CSS decides, this only remembers the tap).
  const [filtersOpen, setFiltersOpen] = useState(false);
  const allLeads = leadStats?.total_leads ?? leadsTotal;
  const activeFilters =
    [leadProgramFilter, leadSourceFilter, leadStatusFilter, leadHostelFilters.homeState, leadHostelFilters.hostel,
      leadHostelFilters.language ?? "all"].filter((v) => v !== "all").length +
    (leadHostelFilters.dateFrom ? 1 : 0) + (leadHostelFilters.dateTo ? 1 : 0);
  const clearFilters = () => {
    setLeadProgramFilter("all");
    setLeadSourceFilter("all");
    setLeadStatusFilter("all");
    setHostel(DEFAULT_LEAD_HOSTEL_FILTERS);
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
            {v.key === "list" && <span className="lead-views-count">{allLeads}</span>}
          </button>
        ))}
      </div>

      {view === "hostel" && (
        <div role="tabpanel" id="lead-panel-hostel" aria-labelledby="lead-view-hostel">
          <HostelInsightsPanel
            adminKey={adminKey}
            refreshToken={leadsRefreshedAt}
            onFilterState={(state) => {
              setHostel({ homeState: state, hostel: "yes" });
              setView("list");
            }}
          />
        </div>
      )}
      {view === "language" && (
        <div role="tabpanel" id="lead-panel-language" aria-labelledby="lead-view-language">
          <LanguageInsightsPanel adminKey={adminKey} refreshToken={leadsRefreshedAt} />
        </div>
      )}

      {view === "list" && (
      <div role="tabpanel" id="lead-panel-list" aria-labelledby="lead-view-list" className="tab-pane-container">
      <div className="admin-metrics-grid lead-kpis">
        <div className="metric-box">
          <span className="metric-title">All leads</span>
          <span className="metric-num num-indigo">{allLeads}</span>
          <span className="metric-caption">Students who shared a mobile number</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">From the chat</span>
          <span className="metric-num num-green">{leadStats?.chat_leads ?? 0}</span>
          <span className="metric-caption">Lead source: chat</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">From the fee calculator</span>
          <span className="metric-num num-amber">{leadStats?.calculator_leads ?? 0}</span>
          <span className="metric-caption">Lead source: calculator</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">New today</span>
          <span className="metric-num num-pink">{leadStats?.today_leads ?? 0}</span>
          <span className="metric-caption">Leads captured today</span>
        </div>
      </div>

      <div className="admin-toolbar-card lead-toolbar">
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
            Filters
            {activeFilters > 0 && <span className="lead-filter-count" aria-label={`${activeFilters} active`}>{activeFilters}</span>}
          </button>
          <div className="toolbar-actions">
            <button
              type="button"
              className="admin-btn-secondary"
              onClick={onRefresh}
              title="Reload the leads list"
            >
              Refresh
            </button>
            <button
              type="button"
              className="admin-btn-primary"
              onClick={onExportLeads}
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
            <span>Lead source</span>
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
                <option key={value} value={value}>{label}</option>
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
            <span>Captured from</span>
            <input
              type="date"
              className="admin-select"
              value={leadHostelFilters.dateFrom}
              max={leadHostelFilters.dateTo || undefined}
              onChange={(e) => setHostel({ dateFrom: e.target.value })}
            />
          </label>
          <label className="lead-filter">
            <span>Captured to</span>
            <input
              type="date"
              className="admin-select"
              value={leadHostelFilters.dateTo}
              min={leadHostelFilters.dateFrom || undefined}
              onChange={(e) => setHostel({ dateTo: e.target.value })}
            />
          </label>
          {activeFilters > 0 && (
            <button type="button" className="admin-btn-secondary lead-clear" onClick={clearFilters}>
              Clear filters
            </button>
          )}
        </div>
      </div>

      <div className="admin-table-card">
        {leads.length === 0 ? (
          <div className="admin-empty-state">
            <div className="empty-icon"></div>
            <h3>No leads found</h3>
            <p>
              {leadSearch || activeFilters > 0
                ? "No leads match these filters. Clear the search or a filter to see more."
                : "Students who share their mobile number in the chat or the fee calculator appear here."}
            </p>
          </div>
        ) : (
          <div className="admin-table-wrapper">
            <table className="admin-clean-table lead-table">
              <thead>
                <tr>
                  <th className="col-name">Student</th>
                  <th className="col-program">Programme</th>
                  <th className="col-source">Source</th>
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
                    <tr key={lead.id} className="lead-row">
                      <td className="col-name" data-label="Student">
                        <div className="student-name-text">
                          {lead.name || <span className="cell-muted">Name not given</span>}
                        </div>
                        <a href={`tel:${lead.phone}`} className="student-phone-link">
                          {lead.phone}
                        </a>
                        {lead.email && <div className="student-sub-email">{lead.email}</div>}
                        {Array.isArray(lead.metadata?.update_questions) && lead.metadata.update_questions.length > 0 && (
                          <details className="lead-followup">
                            <summary>University follow-up</summary>
                            {lead.metadata.update_questions.map((q: unknown, i: number) =>
                              typeof q === "string" ? <p key={i}>{q}</p> : null)}
                          </details>
                        )}
                      </td>
                      <td className="col-program" data-label="Programme">
                        <span className="program-badge">
                          {formatProgramInterest(lead.program_interest, lead.metadata)}
                        </span>
                        {(lead.score || lead.exam_type) && (
                          <div className="score-cell">
                            {lead.score && <span className="score-val">{lead.score}</span>}
                            {lead.exam_type && <span className="exam-type-val">{lead.exam_type}</span>}
                          </div>
                        )}
                      </td>
                      <td className="col-source" data-label="Source">
                        <span className={`source-pill source-${lead.source}`}>{requestLabel(lead)}</span>
                      </td>
                      <td className="col-state" data-label="Home state / hostel">
                        <div className="lead-state-cell">
                          <span>{lead.home_state || <span className="cell-muted">Not provided</span>}</span>
                          {lead.state_captured_at && (
                            <span className="lead-sub-date">State given {shortDate(lead.state_captured_at)}</span>
                          )}
                          <span className={`hostel-pill ${lead.hostel_interested ? "" : "is-no"}`}>
                            {lead.hostel_interested ? "Hostel interested" : "No hostel interest"}
                          </span>
                          {lead.hostel_interested && lead.hostel_interest_at && (
                            <span className="lead-sub-date">Since {shortDate(lead.hostel_interest_at)}</span>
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
                                    {" "}· {lead.preferred_script === "Latn" ? "English letters" : SCRIPTS[lead.preferred_script]?.name || lead.preferred_script}
                                  </span>
                                )}
                              </span>
                              {lead.language_preference_updated_at && (
                                <span className="lead-sub-date">Chosen {shortDate(lead.language_preference_updated_at)}</span>
                              )}
                            </>
                          ) : (
                            <span className="cell-muted">Not selected</span>
                          )}
                          {lead.last_detected_language && (
                            <span className="lead-sub-date" title="Detected automatically from messages, not chosen">
                              Detected: {languageByCode(lead.last_detected_language)?.name || lead.last_detected_language}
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
                          value={lead.status}
                          disabled={updatingLeadId === lead.id}
                          onChange={(e) => onUpdateLeadStatus(lead.id, e.target.value)}
                        >
                          {STATUS_OPTIONS.map(([value, label]) => (
                            <option key={value} value={value}>{label}</option>
                          ))}
                        </select>
                      </td>
                      <td className="col-actions" data-label="Actions">
                        <div className="lead-actions-flex">
                          <button
                            type="button"
                            className="admin-btn-action-view"
                            title={
                              lead.conversation_id
                                ? `Open conversation #${lead.conversation_id.slice(0, 8)} in Student chats`
                                : "Search this student's chats in Student chats"
                            }
                            onClick={() => onViewLeadChat(lead)}
                          >
                            Inspect
                          </button>
                          {lead.conversation_id ? (
                            <button
                              type="button"
                              className="admin-btn-action-student"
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
  if (!page && !via) return <span className="lead-sub-date lead-origin-unknown">Source page not recorded</span>;
  return (
    <div className="lead-origin">
      {page && (
        <a href={page.href} target="_blank" rel="noopener noreferrer" className="lead-origin-link" title={page.href}>
          {shortLink(page)}
        </a>
      )}
      {landing && (
        <span className="lead-sub-date" title={landing.href}>
          Landed on {shortLink(landing, 32)}
        </span>
      )}
      {via && <span className="lead-sub-date lead-origin-via">{via}</span>}
    </div>
  );
}
