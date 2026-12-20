import { useState, type FormEvent } from "react";
import { promoteExemplar, type AdminStats } from "../../services/api";

interface OverviewTabProps {
  stats: AdminStats;
  adminKey: string;
}

export function OverviewTab({ stats, adminKey }: OverviewTabProps) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  async function handleAddExemplar(e: FormEvent) {
    e.preventDefault();
    const q = question.trim();
    const a = answer.trim();
    if (!q || !a) return;
    setSaving(true);
    setStatusMsg(null);
    try {
      await promoteExemplar(adminKey, {
        message_id: crypto.randomUUID(),
        question: q,
        answer: a,
      });
      setStatusMsg({ type: "ok", text: "Saved. SRU Buddy will use this answer as a reference for similar questions." });
      setQuestion("");
      setAnswer("");
    } catch (err) {
      setStatusMsg({
        type: "err",
        text: err instanceof Error ? err.message : "Could not save the approved answer",
      });
    } finally {
      setSaving(false);
    }
  }
  return (
    <div className="tab-pane-container">
      <div className="admin-metrics-grid overview-kpis">
        <div className="metric-box">
          <span className="metric-title">Student conversations</span>
          <span className="metric-num num-indigo">{stats.total_conversations}</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">Messages</span>
          <span className="metric-num">{stats.total_messages}</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">Answers rated helpful</span>
          <span className="metric-num num-green">{stats.positive_feedback}</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">Active documents</span>
          <span className="metric-num">{stats.active_documents}</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">All documents</span>
          <span className="metric-num">{stats.total_documents}</span>
        </div>
        <div className="metric-box">
          <span className="metric-title">Answers rated not helpful</span>
          <span className="metric-num num-red">{stats.negative_feedback}</span>
        </div>
      </div>

      <div className="admin-card-panel">
        <h3 className="panel-headline">How to improve SRU Buddy's answers</h3>
        <ol className="guide-steps-list">
          <li>
            <strong>Read real questions.</strong> In <strong>Student chats</strong>, filter by <strong>Not helpful</strong> to find
            answers that need work and topics the knowledge base is missing.
          </li>
          <li>
            <strong>Fix missing facts at the source.</strong> Add the approved university document in <strong>Knowledge base</strong>.
            SRU Buddy answers university questions only from these sources.
          </li>
          <li>
            <strong>Save good answers.</strong> In a conversation, select <strong>Save as approved answer</strong> under a reply, or add
            one below. When a student asks a similar question, SRU Buddy uses it as a reference for content and tone. This does
            not retrain the model.
          </li>
          <li>
            <strong>Export with care.</strong> <strong>Export all chats</strong> in Student chats downloads every conversation.
            The file contains students' personal details: store it privately and remove names and mobile numbers before
            sharing it or using it for evaluation.
          </li>
        </ol>
      </div>

      <div className="admin-card-panel">
        <h3 className="panel-headline">Add an approved answer</h3>
        <p className="panel-subtext">
          Write the question and the answer the university has approved. Check every fact against an official source first.
        </p>
        <form onSubmit={handleAddExemplar} className="exemplar-form">
          <div className="form-field-group">
            <label htmlFor="exemplar-question">Student question</label>
            <input
              id="exemplar-question"
              type="text"
              className="admin-input"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="For example: Why should I choose SR University?"
              required
            />
          </div>
          <div className="form-field-group">
            <label htmlFor="exemplar-answer">Approved answer</label>
            <textarea
              id="exemplar-answer"
              className="admin-input exemplar-answer"
              rows={5}
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              required
            />
          </div>
          <div className="exemplar-actions">
            <button type="submit" className="admin-btn-primary" disabled={saving || !question.trim() || !answer.trim()}>
              {saving ? "Saving…" : "Save approved answer"}
            </button>
            {statusMsg && (
              <span className={`exemplar-status ${statusMsg.type === "ok" ? "is-ok" : "is-err"}`} role="status">
                {statusMsg.text}
              </span>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}
