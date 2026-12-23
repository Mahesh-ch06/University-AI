import { API_BASE } from "./api";

export type Action = "assign" | "wait" | "reply" | "reach" | "resolve" | "topic" | "note";

export interface FollowUpEvent {
  action: string;
  staff: string | null;
  old_value: string | null;
  new_value: string | null;
  note: string | null;
  created_at: string;
}

export interface FollowUp {
  id: string;
  version: number;
  name: string;
  phone: string;
  language: string | null;
  topic: string;
  question: string;
  /** What SR University has not confirmed. */
  detail?: string | null;
  /** The question before it, when this one makes no sense alone ("What about Sunday?"). */
  context?: string | null;
  owner: string | null;
  created_at: string;
  assigned_at: string | null;
  waiting_at: string | null;
  replied_at: string | null;
  reached_at: string | null;
  resolved_at: string | null;
  history?: FollowUpEvent[];
}

export interface Dashboard {
  items: FollowUp[];
  owners: string[];
  as_of: string;
  counts: Record<string, number>;
  total: number;
  topics: { topic: string; gaps?: number; offers: number; requests: number; reached?: number }[];
  topic_names?: string[];
}

export interface ReviewedAnswer {
  id: string;
  task_id: string | null;
  topic: string;
  question: string;
  answer: string;
  source: string;
  scope: string;
  owner: string;
  effective_from: string;
  expires_on: string;
  status: "draft" | "approved" | "withdrawn";
  /** Students can see it today. */
  live: boolean;
  version: number;
  created_by: string;
  created_at: string;
  approved_by: string | null;
  approved_at: string | null;
  withdrawn_by: string | null;
  withdrawn_at: string | null;
}

export interface AnswerDraft {
  task_id?: string;
  topic: string;
  question: string;
  answer: string;
  source: string;
  scope: string;
  owner: string;
  effective_from: string;
  expires_on: string;
  staff: string;
}

const tasks = API_BASE + "/api/v1/admin/follow-ups";
const answers = API_BASE + "/api/v1/admin/reviewed-answers";

/** Errors name the step that failed and never repeat what was sent: it can hold a student's details. */
async function send(key: string, url: string, method: "POST" | "PATCH", body: object, failed: Record<number, string>) {
  const res = await fetch(url, {
    method,
    headers: { "X-Admin-Key": key, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(failed[res.status] || "Couldn’t save this. Check the page and try again.");
  return res.json();
}

async function load(key: string, url: string, signal: AbortSignal) {
  const res = await fetch(url, { signal, headers: { "X-Admin-Key": key }, cache: "no-store" });
  if (!res.ok) throw new Error("Unable to load.");
  return res.json();
}

export const loadQueue = (key: string, query: string, signal: AbortSignal): Promise<Dashboard> =>
  load(key, tasks + "?" + query, signal);

export function record(key: string, task: FollowUp, change: { action: Action; owner?: string; topic?: string; note?: string; staff?: string }) {
  return send(key, tasks + "/" + task.id, "PATCH", { ...change, version: task.version }, {
    404: "This request is no longer available.",
    409: "The request changed. Check its latest status.",
    422: "Check the name and the reason, then try again.",
  });
}

export const loadAnswers = (key: string, signal: AbortSignal): Promise<ReviewedAnswer[]> => load(key, answers, signal);

export const draftAnswer = (key: string, draft: AnswerDraft): Promise<ReviewedAnswer> =>
  send(key, answers, "POST", draft, { 422: "Check the names and dates, then try again." });

export const changeAnswer = (key: string, item: ReviewedAnswer, action: "approve" | "withdraw", staff: string): Promise<ReviewedAnswer> =>
  send(key, answers + "/" + item.id, "PATCH", { action, version: item.version, staff }, {
    404: "This answer is no longer available.",
    409: "This answer changed or has expired. Check its latest status.",
    422: "Enter your name first.",
  });
