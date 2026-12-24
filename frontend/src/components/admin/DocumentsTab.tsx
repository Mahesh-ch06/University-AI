import type { FormEvent } from "react";
import type { DocumentItem } from "../../services/api";
import { sentence } from "../../services/crm";
import { LoadError, RefreshButton, Skeleton } from "./Refresh";
import { changedRows, foundText, type Fresh } from "./useFresh";
import { formatAdminDate } from "./adminFormat";

const STATUS_LABEL: Record<string, string> = {
  active: "Active",
  inactive: "Inactive",
  processing: "Processing",
  error: "Not indexed",
  failed: "Not indexed",
  archived: "Archived",
};

interface DocumentsTabProps {
  view: Fresh<{ documents: DocumentItem[] }>;
  uploadSuccess: string | null;
  uploadTitle: string;
  setUploadTitle: (v: string) => void;
  uploadType: string;
  setUploadType: (v: string) => void;
  uploadDept: string;
  setUploadDept: (v: string) => void;
  setUploadFile: (file: File | null) => void;
  isUploading: boolean;
  onUpload: (e: FormEvent) => void;
  onDeactivate: (docId: string) => void;
}

export function DocumentsTab({
  view,
  uploadSuccess,
  uploadTitle,
  setUploadTitle,
  uploadType,
  setUploadType,
  uploadDept,
  setUploadDept,
  setUploadFile,
  isUploading,
  onUpload,
  onDeactivate,
}: DocumentsTabProps) {
  const documents = view.data?.documents || [];
  const fresh = changedRows(view.data?.documents, view.before?.documents);
  return (
    <div className="tab-pane-container">
      <div className="admin-card-panel">
        <h3 className="panel-headline">Add a document</h3>
        <p className="panel-subtext">Upload an approved university document. Its text is indexed so SRU Buddy can quote it as a source.</p>
        {uploadSuccess && (
          <div className="admin-toast toast-success doc-upload-toast" role="status">
            <span>{uploadSuccess}</span>
          </div>
        )}
        <form onSubmit={onUpload}>
          <div className="form-responsive-grid">
            <div className="form-field-group">
              <label htmlFor="doc-title">Document title *</label>
              <input
                id="doc-title"
                type="text"
                className="admin-input"
                placeholder="e.g. Examination Regulations 2026"
                value={uploadTitle}
                onChange={(e) => setUploadTitle(e.target.value)}
                required
              />
            </div>
            <div className="form-field-group">
              <label htmlFor="doc-type">Document type *</label>
              <select
                id="doc-type"
                className="admin-select"
                value={uploadType}
                onChange={(e) => setUploadType(e.target.value)}
              >
                <option value="policy">Policy</option>
                <option value="calendar">Academic Calendar</option>
                <option value="regulation">Regulations / Rules</option>
                <option value="syllabus">Syllabus / Course</option>
                <option value="circular">Notice / Circular</option>
              </select>
            </div>
            <div className="form-field-group">
              <label htmlFor="doc-dept">Department</label>
              <input
                id="doc-dept"
                type="text"
                className="admin-input"
                placeholder="e.g. Office of Academic Affairs"
                value={uploadDept}
                onChange={(e) => setUploadDept(e.target.value)}
              />
            </div>
            <div className="form-field-group">
              <label htmlFor="doc-file">File (PDF, DOCX, TXT or MD) *</label>
              <input
                id="doc-file"
                type="file"
                className="admin-input-file"
                accept=".pdf,.docx,.txt,.md"
                onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                required
              />
            </div>
          </div>
          <button
            type="submit"
            className="admin-btn-primary"
            disabled={isUploading}
            style={{ marginTop: "16px" }}
            aria-busy={isUploading}
          >
            {isUploading ? "Uploading and indexing…" : "Upload and index"}
          </button>
        </form>
      </div>

      <LoadError view={view} />
      <div className="admin-table-card">
        <div className="card-headline-row">
          <h3 className="card-headline">Documents</h3>
          {view.data && (
            <span className="card-headline-meta">{documents.length} {documents.length === 1 ? "document" : "documents"}</span>
          )}
          <RefreshButton view={view} found={foundText(fresh.size)} />
        </div>
        {!view.data ? (
          view.waiting && <Skeleton label="Loading documents…" />
        ) : documents.length === 0 ? (
          <div className="admin-empty-state">
            <p>No documents yet. Uploaded documents appear here once they are indexed.</p>
          </div>
        ) : (
          <div className="admin-table-wrapper crm-renew" data-phase={view.phase || undefined}>
            <table className="admin-clean-table">
              <thead>
                <tr>
                  <th>Title</th>
                  <th>Type</th>
                  <th>Department</th>
                  <th>Status</th>
                  <th>Date</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {documents.map((doc) => (
                  <tr key={doc.id} className={view.phase === "done" && fresh.has(doc.id) ? "crm-new" : undefined}>
                    <td data-label="Title" className="doc-title-cell">{doc.title}</td>
                    <td data-label="Type">{sentence(doc.document_type)}</td>
                    <td data-label="Department">{doc.department || "—"}</td>
                    <td data-label="Status">
                      <span className={`status-pill pill-${doc.status}`}>
                        {STATUS_LABEL[doc.status] ?? sentence(doc.status)}
                      </span>
                    </td>
                    <td data-label="Date" className="col-date"><time dateTime={doc.created_at}>{formatAdminDate(doc.created_at)}</time></td>
                    <td data-label="Action" className={doc.status === "active" ? undefined : "cell-none"}>
                      {doc.status === "active" && (
                        <button
                          type="button"
                          className="admin-btn-danger"
                          aria-label={`Deactivate ${doc.title}`}
                          onClick={() => onDeactivate(doc.id)}
                        >
                          Deactivate
                        </button>
                      )}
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
