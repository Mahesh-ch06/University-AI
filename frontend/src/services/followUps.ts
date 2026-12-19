import { API_BASE } from "./api";

export type Action = "assign" | "wait" | "reply" | "reach" | "resolve";

export interface FollowUp {
  id: string;
  version: number;
  name: string;
  phone: string;
  language: string | null;
  topic: string;
  question: string;
  owner: string | null;
  created_at: string;
  assigned_at: string | null;
  waiting_at: string | null;
  replied_at: string | null;
  reached_at: string | null;
  resolved_at: string | null;
}

export interface Dashboard {
  items: FollowUp[];
  owners: string[];
  as_of: string;
  counts: Record<string, number>;
  total: number;
  topics: { topic: string; offers: number; requests: number }[];
}

const url = API_BASE + "/api/v1/admin/follow-ups";

export async function loadQueue(key: string, query: string, signal: AbortSignal): Promise<Dashboard> {
  const res = await fetch(url + "?" + query, { signal, headers: { "X-Admin-Key": key }, cache: "no-store" });
  if (!res.ok) throw new Error("Unable to load the queue.");
  return res.json();
}

export async function record(key: string, task: FollowUp, action: Action, owner?: string) {
  const res = await fetch(url + "/" + task.id, {
    method: "PATCH",
    headers: { "X-Admin-Key": key, "Content-Type": "application/json" },
    body: JSON.stringify({ action, owner, version: task.version }),
  });
  if (res.status === 409) throw new Error("The request changed. Check its latest status.");
  if (res.status === 404) throw new Error("This request is no longer available.");
  if (!res.ok) throw new Error("Couldn’t save this update. Check the queue and try again.");
}
