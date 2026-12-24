import { API_BASE } from "./api";

export type Span = {
  dateFrom: string;
  dateTo: string;
  preset?: string;
  website?: string;
  language?: string;
  active?: boolean;
};
export type Metric = {
  label: string;
  opened: number;
  clicked: number;
  chats: number;
  active: number;
  leads: number;
  messages: number;
  replies: number;
  conversations: number;
  opens: number;
  automatic: number;
  clicks: number;
  launcher_clicks: number;
  seen: number;
  live: number;
  callbacks: number;
  visits: number;
};
export type Report = {
  tracking_since: string | null;
  tracking: boolean;
  start: string;
  end: string;
  as_of: string;
  total: Metric;
  series: Metric[];
  sources: Metric[];
  actions: Metric[];
  funnel: Record<string, number>;
  work: Record<string, number>;
};
export type Permissions = { role?:string;owner?:boolean;permissions?:string[];expires?:string; actor: string; cleanup: boolean; private: boolean };
export const isoDay = (offset = 0, stamp = Date.now()) =>
  new Date(stamp + 19800000 + offset * 86400000).toISOString().slice(0, 10);
export function period(preset = "Today"): Span {
  const days = Number.parseInt(preset.replace(/[^0-9]/g, "")) || 1;
  return {
    preset,
    dateFrom: preset === "All records" ? "" : isoDay(preset === "Yesterday" ? -1 : 1 - days),
    dateTo: preset === "All records" ? "" : isoDay(preset === "Yesterday" ? -1 : 0),
  };
}

/** Rows without a website say what is known instead (backend services/crm_sources.py). */
export const SITE_NOTES: Record<string, string> = {
  "SRU Buddy page": "Your full chat page, such as srubuddy.in. The exact address was not saved.",
  "Website chat button": "The chat button on a website. The exact site was not saved.",
  "Before tracking started": "Saved before visits were tracked.",
  "Website not shared": "The student’s browser did not share the page.",
};

/** The browser's own words for a lost connection ("Failed to fetch") mean nothing to staff. */
export const readable = (e: unknown) =>
  e instanceof TypeError
    ? "Can’t reach the server. Check the connection and try again."
    : e instanceof Error
      ? e.message
      : "Something went wrong. Try again.";

/** "campus_visit" → "Campus visit" */
export const sentence = (value: string) => {
  const s = value.replaceAll("_", " ");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

class CrmError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}
/** The server refused this sign-in. A lost connection or a restarting server is not a refusal. */
export const signedOut = (e: unknown) =>
  e instanceof CrmError && (e.status === 401 || e.status === 403);

export async function crm<T>(
  key: string,
  path: string,
  body?: unknown,
  method = "POST",
  signal?: AbortSignal,
): Promise<T> {
  const response = await fetch(API_BASE + "/api/v1/admin/crm/" + path, {
    method: body === undefined ? "GET" : method,
    signal,
    cache: "no-store",
    headers: { "X-Admin-Key": key, "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch((e) => {
    throw e instanceof TypeError ? new Error(readable(e)) : e;
  });
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    throw new CrmError(
      typeof detail === "string"
        ? detail
        : "Unable to complete this request. Check the date, fields and connection.",
      response.status,
    );
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export function downloadCSV(filename: string, rows: (string | number)[][]) {
  const data = rows
    .map((row) =>
      row
        .map((value) => {
          let s = String(value);
          if (/^\s*[=+@-]/.test(s)) s = "'" + s;
          return '"' + s.replaceAll('"', '""') + '"';
        })
        .join(","),
    )
    .join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\uFEFF", data], { type: "text/csv;charset=utf-8" }));
  a.download = filename + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
