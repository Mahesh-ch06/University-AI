import { DEFAULT_LEAD_HOSTEL_FILTERS, type LeadHostelFilters, type LeadStats, type ProspectiveLeadItem } from "../../services/api";
import { HOME_STATE_NAMES } from "../../data/homeStates";
import { HostelInsightsPanel } from "./HostelInsightsPanel";
import { LanguageInsightsPanel } from "./LanguageInsightsPanel";
import { LANGUAGES, SCRIPTS, languageByCode } from "../../i18n";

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

function shortDate(value: string | null | undefined): string {
  if (!value) return "";
  return new Date(value).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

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
  const hostelFiltered =
    leadHostelFilters.homeState !== "all" || leadHostelFilters.hostel !== "all" ||
    (leadHostelFilters.language ?? "all") !== "all" ||
    Boolean(leadHostelFilters.dateFrom || leadHostelFilters.dateTo);
  return (
    <div className="tab-pane-container">
      <HostelInsightsPanel
        adminKey={adminKey}
        refreshToken={leadsRefreshedAt}
        onFilterState={(state) => setHostel({ homeState: state, hostel: "yes" })}
      />
      <LanguageInsightsPanel adminKey={adminKey} refreshToken={leadsRefreshedAt} />
      <div className="admin-metrics-grid">
        <div className="metric-box">
          <span className="metric-title">Total Verified Leads</span>
          <span className="metric-num num-indigo">{leadStats?.total_leads ?? leadsTotal}</span>
          <span className="metric-caption">Authenticated prospects</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">Chat Inquiries</span>
          <span className="metric-num num-green">{leadStats?.chat_leads ?? 0}</span>
          <span className="metric-caption">Admissions & fee questions</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">Calculator Submissions</span>
          <span className="metric-num num-amber">{leadStats?.calculator_leads ?? 0}</span>
          <span className="metric-caption">Scholarship & merit inquiries</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">Today's Leads</span>
          <span className="metric-num num-pink">{leadStats?.today_leads ?? 0}</span>
          <span className="metric-caption">Fresh high-intent inquiries</span>
        </div>
      </div>

      <div className="admin-toolbar-card">
        <div className="toolbar-filters">
          <div className="admin-search-wrap">
            <input
              type="text"
              className="admin-input-search"
              placeholder="Search student name or mobile number..."
              value={leadSearch}
              onChange={(e) => {
                setLeadSearch(e.target.value);
                setLeadPage(1);
              }}
            />
            {leadSearch && (
              <button
                className="search-clear-btn"
                onClick={() => {
                  setLeadSearch("");
                  setLeadPage(1);
                }}
              >
                ✕
              </button>
            )}
          </div>

          <select
            className="admin-select"
            value={leadProgramFilter}
            onChange={(e) => {
              setLeadProgramFilter(e.target.value);
              setLeadPage(1);
            }}
          >
            <option value="all">All Programs</option>
            <option value="B.Tech CSE">B.Tech CSE</option>
            <option value="B.Tech ECE">B.Tech ECE</option>
            <option value="B.Tech AI & Data Science">B.Tech AI & Data Science</option>
            <option value="B.Tech Mechanical">B.Tech Mechanical</option>
            <option value="B.Tech Civil">B.Tech Civil</option>
            <option value="B.Tech EEE">B.Tech EEE</option>
            <option value="BBA">BBA</option>
            <option value="MBA">MBA</option>
          </select>

          <select
            className="admin-select"
            value={leadSourceFilter}
            onChange={(e) => {
              setLeadSourceFilter(e.target.value);
              setLeadPage(1);
            }}
          >
            <option value="all">All Sources</option>
            <option value="chat_inquiry">Chat Inquiry</option>
            <option value="calculator">Calculator</option>
          </select>

          <select
            className="admin-select"
            value={leadStatusFilter}
            onChange={(e) => {
              setLeadStatusFilter(e.target.value);
              setLeadPage(1);
            }}
          >
            <option value="all">All Statuses</option>
            <option value="new">New</option>
            <option value="contacted">Contacted</option>
            <option value="counselled">Counselled</option>
            <option value="applied">Applied</option>
            <option value="enrolled">Enrolled</option>
            <option value="lost">Lost</option>
            <option value="do_not_contact">Do not contact</option>
          </select>

          <select
            className="admin-select"
            aria-label="Home state"
            value={leadHostelFilters.homeState}
            onChange={(e) => setHostel({ homeState: e.target.value })}
          >
            <option value="all">All Home States</option>
            <option value="not_provided">Not provided</option>
            {HOME_STATE_NAMES.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>

          <select
            className="admin-select"
            aria-label="Hostel interest"
            value={leadHostelFilters.hostel}
            onChange={(e) => setHostel({ hostel: e.target.value as LeadHostelFilters["hostel"] })}
          >
            <option value="all">Any Hostel Interest</option>
            <option value="yes">Hostel interested</option>
            <option value="no">Not hostel interested</option>
          </select>

          <select
            className="admin-select"
            aria-label="Preferred language"
            value={leadHostelFilters.language ?? "all"}
            onChange={(e) => setHostel({ language: e.target.value })}
          >
            <option value="all">Any Preferred Language</option>
            <option value="not_selected">Not selected</option>
            {LANGUAGES.map((l) => (
              <option key={l.code} value={l.code}>
                {l.name}
              </option>
            ))}
          </select>

          <label className="admin-date-filter">
            <span>From</span>
            <input
              type="date"
              className="admin-select"
              value={leadHostelFilters.dateFrom}
              max={leadHostelFilters.dateTo || undefined}
              onChange={(e) => setHostel({ dateFrom: e.target.value })}
            />
          </label>
          <label className="admin-date-filter">
            <span>To</span>
            <input
              type="date"
              className="admin-select"
              value={leadHostelFilters.dateTo}
              min={leadHostelFilters.dateFrom || undefined}
              onChange={(e) => setHostel({ dateTo: e.target.value })}
            />
          </label>
          {hostelFiltered && (
            <button type="button" className="admin-btn-secondary" onClick={() => setHostel(DEFAULT_LEAD_HOSTEL_FILTERS)}>
              Clear
            </button>
          )}
        </div>

        <div className="toolbar-actions">
          <button
            className="admin-btn-secondary"
            onClick={onRefresh}
            title="Refresh Leads Table"
          >
            ↻ Refresh
          </button>
          <button
            className="admin-btn-primary"
            onClick={onExportLeads}
            disabled={isExportingLeads}
          >
            {isExportingLeads ? "Exporting..." : "Export CSV"}
          </button>
        </div>
      </div>

      <div className="admin-table-card">
        {leads.length === 0 ? (
          <div className="admin-empty-state">
            <div className="empty-icon"></div>
            <h3>No Prospective Leads Found</h3>
            <p>
              {leadSearch || leadProgramFilter !== "all" || leadStatusFilter !== "all" || leadSourceFilter !== "all" || hostelFiltered
                ? "No leads matched your current filters. Try resetting the search or filter criteria."
                : "Leads captured via Chat Fee Inquiries or Scholarship Calculator will appear here automatically."}
            </p>
          </div>
        ) : (
          <div className="admin-table-wrapper">
            <table className="admin-clean-table">
              <thead>
                <tr>
                  <th className="col-name">Student Name</th>
                  <th className="col-phone">Mobile Number</th>
                  <th className="col-program">Program Interest</th>
                  <th className="col-score">Score / Qualifying Exam</th>
                  <th className="col-source">Lead Source</th>
                  <th className="col-state">Home State / Hostel</th>
                  <th className="col-lang">Language</th>
                  <th className="col-date">Captured On</th>
                  <th className="col-status">Admission Status</th>
                  <th className="col-actions">Actions</th>
                </tr>
              </thead>
              <tbody>
                {leads.map((lead) => {
                  const formattedDate = new Date(lead.created_at).toLocaleString("en-IN", {
                    day: "numeric",
                    month: "short",
                    year: "numeric",
                    hour: "2-digit",
                    minute: "2-digit",
                  });

                  return (
                    <tr key={lead.id} className="lead-row">
                      <td className="col-name" data-label="Student">
                        <div className="student-name-text">{lead.name}</div>
                        {Array.isArray(lead.metadata?.update_questions) && lead.metadata.update_questions.length > 0 && (
                          <details style={{ whiteSpace: "normal", overflowWrap: "anywhere", maxWidth: "21rem" }}>
                            <summary>University follow-up</summary>
                            {lead.metadata.update_questions.map((q: unknown, i: number) =>
                              typeof q === "string" ? <p key={i}>{q}</p> : null)}
                          </details>
                        )}
                        {lead.email && <div className="student-sub-email">{lead.email}</div>}
                      </td>
                      <td className="col-phone" data-label="Mobile">
                        <a href={`tel:${lead.phone}`} className="student-phone-link">
                          {lead.phone}
                        </a>
                      </td>
                      <td className="col-program" data-label="Programme">
                        <span className="program-badge">
                          {formatProgramInterest(lead.program_interest, lead.metadata)}
                        </span>
                      </td>
                      <td className="col-score" data-label="Score / exam">
                        {lead.score || lead.exam_type ? (
                          <div className="score-cell">
                            {lead.score && <span className="score-val">{lead.score}</span>}
                            {lead.exam_type && <span className="exam-type-val">({lead.exam_type})</span>}
                          </div>
                        ) : (
                          <span className="cell-muted">—</span>
                        )}
                      </td>
                      <td className="col-source" data-label="Source">
                        <span className={`source-pill source-${lead.source}`}>
                          {lead.source === "calculator" ? "Calculator" : "Chat Inquiry"}
                        </span>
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
                      <td className="col-date" data-label="Captured">{formattedDate}</td>
                      <td className="col-status" data-label="Status">
                        <select
                          className={`status-select status-${lead.status}`}
                          value={lead.status}
                          disabled={updatingLeadId === lead.id}
                          onChange={(e) => onUpdateLeadStatus(lead.id, e.target.value)}
                        >
                          <option value="new">New</option>
                          <option value="contacted">Contacted</option>
                          <option value="counselled">Counselled</option>
                          <option value="applied">Applied</option>
                          <option value="enrolled">Enrolled</option>
                          <option value="lost">Lost</option>
                          <option value="do_not_contact">Do not contact</option>
                        </select>
                      </td>
                      <td className="col-actions" data-label="Actions">
                        <div className="lead-actions-flex">
                          <button
                            className="admin-btn-action-view"
                            title={
                              lead.conversation_id
                                ? `Inspect conversation #${lead.conversation_id.slice(0, 8)} in Admin`
                                : "Search and inspect conversation in Admin"
                            }
                            onClick={() => onViewLeadChat(lead)}
                          >
                            Inspect
                          </button>
                          {lead.conversation_id ? (
                            <button
                              className="admin-btn-action-student"
                              title="Open conversation in Live Student Portal"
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
  );
}
