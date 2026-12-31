import type {Span} from "./crm";
import { getSessionId } from "../hooks/useSession";
import { safeSession } from "../utils/safeStorage";
import { fetchWithin, readOrStall, ResponseWaitTimeout, RESPONSE_WAIT_MS, STREAM_IDLE_MS, STREAM_STALLED } from "../utils/streamWatchdog";
import { currentAttribution, type LeadAttribution } from "../utils/attribution";
export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== "undefined" && window.location.hostname !== "localhost" && window.location.hostname !== "127.0.0.1"
    ? `${window.location.protocol}//${window.location.hostname}:8080`
    : "http://localhost:8080")
).replace(/\/$/, "");

/** The student's session id goes in a header, never in the URL: addresses end up in server, proxy and CDN logs
 * and in browser history, so an id in a URL could be copied from there and used to read that student's details. */
export function sessionHeader(sessionId: string): Record<string, string> {
  return { "X-Session-Id": sessionId };
}

/** Where the chat runs: the full website ("web") or the embeddable widget ("widget").
 * Sent with each message so the admin console can tell them apart. */
let CHANNEL: "web" | "widget" = "web";
export function setChannel(channel: "web" | "widget") {
  CHANNEL = channel;
}

/**
 * API client for the University AI Companion backend.
 * No authentication — all requests use session_id for tracking.
 */

export interface SourceReference {
  document_id: string;
  title: string;
  section?: string;
  page?: number;
  page_url?: string;
  department?: string;
  effective_date?: string;
}

export interface ChatResponse {
  name_invitation?: { reason: "introduction"; prompt: string };
  conversation_id: string;
  /** The saved id of this answer (v4.17.1: also sent by the agent, so Reply / Edit can refer to it). */
  message_id?: string;
  /** v4.17.1: the saved id of the student's message of this turn, and how it was saved. */
  user_message_id?: string;
  user_metadata?: { source?: string; edited?: boolean; reply_to?: string; action_done?: boolean };
  /** What the agent now knows about the student (name, mobile number...), sent with every agent reply. */
  profile?: Record<string, unknown>;
  answer: string;
  sources: SourceReference[];
  suggestions?: string[];
  /** docs/75: the label shown for a chip (its value, the key, is what is sent back when it is tapped). */
  suggestion_labels?: Record<string, string>;
  /** docs/75: the language and script this reply used. */
  language?: TurnLanguage | null;
  cards?: any[];
  flow?: any;
  model?: string;
  /** docs/116: an answer the university approved word for word ("why_sru"). Only the campus tour video may follow it. */
  protected?: string | null;
  /** The open mobile number form stays as it is under this reply (the student asked about it). */
  keep_form?: boolean;
}

export interface TurnLanguage {
  language: string;
  script: string;
  source: string;
  detected?: string | null;
  confidence?: number;
  mixed?: boolean;
  status?: string;
}

export interface MessageData {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources?: SourceReference[];
  suggestions?: string[];
  suggestion_labels?: Record<string, string>;
  cards?: any[];
  flow?: any;
  model?: string;
  created_at: string;
  /** v4.17.1: how the student sent it ("typed" / "button"), whether it was edited, which message it replies to,
   * and whether it started an admissions request (then it cannot be edited). */
  source?: string | null;
  edited?: boolean;
  reply_to?: string | null;
  action_done?: boolean;
  /** docs/116: an approved answer, shown the same way when the chat is reopened. */
  protected?: string | null;
}

/** An agent error with a reason code (e.g. "message_action": a reply / edit the server refused). */
export class ChatStreamError extends Error {
  code?: string;
  constructor(message: string, code?: string) {
    super(message);
    this.name = "ChatStreamError";
    this.code = code;
  }
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail {
  id: string;
  title: string;
  messages: MessageData[];
  created_at: string;
}

/**
 * Send a chat message to the backend.
 */
async function handleResponse<T>(res: Response, fallbackError: string): Promise<T> {
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || fallbackError);
  }
  return res.json();
}

function handleNetworkError(err: unknown, fallback: string): never {
  if (err instanceof TypeError && err.message.toLowerCase().includes("fetch")) {
    throw new Error(`Cannot connect to backend server at ${API_BASE}. Make sure the backend is running.`);
  }
  throw err instanceof Error ? err : new Error(fallback);
}

export async function sendMessage(
  sessionId: string,
  message: string,
  conversationId?: string | null
): Promise<ChatResponse> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        message,
        conversation_id: conversationId || null,
      }),
    });
    return await handleResponse<ChatResponse>(res, "Failed to send message");
  } catch (err) {
    handleNetworkError(err, "Failed to send message");
  }
}

export interface AgentFeeParams {
  program: string;
  percent?: number;
  board?: string;
  eapcet_rank?: number;
  jee_percentile?: number;
  ib_score?: number;
  hostel?: string;
  specialization?: boolean;
  transport?: boolean;
}

export interface AgentFeeResult {
  status: string;
  academic_year: string;
  source: string;
  data_status: string;
  program: string;
  program_key?: string;
  scholarship_percent: number;
  scholarship_basis?: string;
  tuition_first_year: string;
  tuition_first_year_after_scholarship: string;
  per_semester_after_scholarship: string;
  saving_first_year: string;
  one_time_enrollment_fee: string;
  other_fee_per_year?: string;
  hostel?: { type?: string; per_year?: string; electricity_deposit?: string; status?: string } | null;
  transport_per_year?: string | null;
  semester_1?: { items: Array<{ key: string; item: string; amount: string; kind: string }>; total: string };
  semester_2?: { items: Array<{ key: string; item: string; amount: string; kind: string }>; total: string };
  total_per_semester?: string;
  sem1_total_payable?: string;
  sem2_total_payable?: string;
  next_scholarship_slab?: { scholarship_percent: number; requires: string; extra_saving_first_year: string } | null;
  first_year_total_payable: string;
  yearly_increase: string;
  duration_years?: number;
  year_by_year?: Array<{ year: number; tuition: string; after_scholarship: string; per_semester: string; total_payable: string }>;
  full_course_total?: string;
  specialization_fee_per_year?: string | null;
  flags?: string[];
  notes: string[];
}

const numberOrNull = (value: number | undefined): number | null =>
  value !== undefined && value !== null && !isNaN(value) ? value : null;

/**
 * The same fee calculation the chat agent uses (backend/app/sru_agent/fees.py).
 * The calculator shows these numbers, so the chat and the calculator can never disagree.
 */
export async function calculateAgentFee(params: AgentFeeParams, signal?: AbortSignal): Promise<AgentFeeResult> {
  const res = await fetch(`${API_BASE}/api/v1/agent/calculate`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...sessionHeader(getSessionId()) },
    signal,
    body: JSON.stringify({
      program: params.program,
      percent: numberOrNull(params.percent),
      board: params.board || "state_board",
      eapcet_rank: numberOrNull(params.eapcet_rank),
      jee_percentile: numberOrNull(params.jee_percentile),
      ib_score: numberOrNull(params.ib_score),
      hostel: params.hostel || "none",
      specialization: Boolean(params.specialization),
      transport: Boolean(params.transport),
    }),
  });
  return await handleResponse<AgentFeeResult>(res, "Failed to calculate fee");
}

/**
 * Programs, scholarship slabs, hostel and one-time fees for the Fee & Scholarship Calculator,
 * read live from the official fee file on the backend.
 */
export async function fetchFeeConfig<T = unknown>(signal?: AbortSignal): Promise<T> {
  // Eligibility for a full table is session-specific. Never reuse a response after a reset.
  const response = await fetch(`${API_BASE}/api/v1/agent/fee-config`, {
    headers: sessionHeader(getSessionId()), cache: "no-store", signal,
  });
  return handleResponse<T>(response, "Failed to load fee table");
}

/**
 * Send a chat message with Server-Sent Events (SSE) streaming tokens in real time.
 */
export function sendMessageStream(
  sessionId: string,
  message: string,
  conversationId: string | null | undefined,
  // A submitted academic details form (structured); only the agent endpoint reads it.
  form: Record<string, unknown> | undefined,
  callbacks: {
    onStart?: (conversationId: string) => void;
    onToken?: (delta: string) => void;
    onTool?: (tool: { name: string; status: string; label?: string; result?: any }) => void;
    onCard?: (card: { type: string; data: any }) => void;
    onDone?: (data: ChatResponse) => void;
    onError?: (error: Error) => void;
  },
  // "typed": the student typed it (the model understands it); "button": a chip / card option / tile the bot
  // offered (its fixed flow runs on the server).
  source: "typed" | "button" = "typed",
  // v4.17.1: the saved message this one replies to, or the latest typed message it replaces (Edit)
  // docs/116 turnKey: the key of this send, the same one each time the same send is tried again
  action: { replyTo?: string; editOf?: string; turnKey?: string;
    contactAction?: "name_saved" | "name_skipped" | "phone_saved" | "phone_skipped" } = {}
): () => void {
  const controller = new AbortController();

  (async () => {
    let tokensStreamed = 0;

    const streamFromEndpoint = async (url: string, strict = false): Promise<boolean> => {
      const post = (signal: AbortSignal) =>
        fetch(url, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            session_id: sessionId,
            message,
            conversation_id: conversationId || null,
            channel: CHANNEL,
            ...(url.includes("/agent/") ? { source } : {}),
            ...(form && url.includes("/agent/") ? (
              "counsellor_update" in form ? { counsellor_update: form.counsellor_update } :
              "home_state" in form ? { home_state: form.home_state } : { form }
            ) : {}),
            ...(action.contactAction && url.includes("/agent/") ? { contact_action: action.contactAction } : {}),
            ...(action.replyTo && url.includes("/agent/") ? { reply_to: action.replyTo } : {}),
            ...(action.editOf && url.includes("/agent/") ? { edit_of: action.editOf } : {}),
            ...(action.turnKey && !action.editOf && url.includes("/agent/") ? { turn_key: action.turnKey } : {}),
            // where the student is, for a lead saved in this turn (utils/attribution.ts)
            ...(url.includes("/agent/") && currentAttribution() ? { attribution: currentAttribution() } : {}),
          }),
          signal,
        });
      let res: Response;
      try {
        // Dec 2026: a server that never answers (not even after a cold start) is given up after RESPONSE_WAIT_MS.
        res = await fetchWithin(post, RESPONSE_WAIT_MS, controller.signal);
      } catch (fetchErr: unknown) {
        if (controller.signal.aborted) throw fetchErr;
        if (fetchErr instanceof ResponseWaitTimeout) {
          throw new Error("The server did not answer in time. Please tap Retry.");
        }
        // A dropped connection (network change, server restart during a deploy): retry once after a short wait
        await new Promise((r) => setTimeout(r, 2000));
        res = await fetchWithin(post, RESPONSE_WAIT_MS, controller.signal);
      }

      if (!res.ok || !res.body) {
        if (strict) {
          // v4.17.1: the agent answered with an error (a limit, a validation problem): say it, do not resend the
          // message to a different pipeline that has neither this conversation's state nor its rules.
          let detail = "";
          try {
            const body = await res.json();
            detail = typeof body?.detail === "string" ? body.detail : "";
          } catch {
            /* not JSON */
          }
          throw new Error(detail || `SRU Buddy could not answer just now (error ${res.status}). Please tap Retry.`);
        }
        return false;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      let stalled = false;
      while (true) {
        // Dec 2026: the server sends a keep-alive while a turn is working; a stream silent for STREAM_IDLE_MS is
        // dead (a stalled model call, a restarted server) and ends like a cut-off answer, with Retry.
        const chunk = await readOrStall(reader, STREAM_IDLE_MS);
        if (chunk === STREAM_STALLED) {
          stalled = true;
          reader.cancel().catch(() => {});
          break;
        }
        const { value, done } = chunk;
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";

        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed || !trimmed.startsWith("data: ")) continue;
          const jsonStr = trimmed.slice(6);
          let parsed: any;
          try {
            parsed = JSON.parse(jsonStr);
          } catch {
            continue;
          }

          if (parsed.type === "start") {
            callbacks.onStart?.(parsed.conversation_id);
          } else if (parsed.type === "token") {
            tokensStreamed++;
            callbacks.onToken?.(parsed.delta);
          } else if (parsed.type === "tool") {
            callbacks.onTool?.(parsed);
            // Tool results have not passed the server's presentation and privacy checks.
            // Only explicit card events and the final card list are displayable.
          } else if (parsed.type === "card") {
            callbacks.onCard?.(parsed.card || { type: parsed.name, data: parsed.result });
          } else if (parsed.type === "done") {
            callbacks.onDone?.(parsed);
            return true;
          } else if (parsed.type === "error") {
            // The agent's own honest error (model unavailable, a limit...): shown as it is. Only the legacy mode
            // (VITE_USE_AGENT=false) may try another endpoint before any token arrived.
            if (tokensStreamed === 0 && !strict) {
              return false;
            }
            throw new ChatStreamError(parsed.detail || "Error streaming response", parsed.code);
          }
        }
      }
      // v4.19.3 audit: the connection ended without the final "done" event (a proxy or the server cut it). In the
      // strict agent path that is an error, never a silent success: the chat's send lock is released only by
      // onDone / onError, so a silent end would block every later message.
      if (strict) {
        cutOff = tokensStreamed > 0;
        timedOut = stalled && !cutOff;
        return false;
      }
      return tokensStreamed > 0;
    };

    let cutOff = false;
    let timedOut = false;
    try {
      // Strict /api/v1/agent/stream path: no silent fallback to legacy /api/v1/chat/stream.
      const success = await streamFromEndpoint(`${API_BASE}/api/v1/agent/stream`, true);
      if (!success && !controller.signal.aborted) {
        throw new Error(cutOff ? "The answer was cut off. Please tap Retry."
                        : timedOut ? "SRU Buddy is taking too long to answer. Please tap Retry."
                        : "SRU Buddy could not answer just now. Please tap Retry.");
      }
    } catch (err: unknown) {
      if ((err as Error)?.name === "AbortError") return;
      let errorObj = err instanceof Error ? err : new Error(String(err));
      if (errorObj.message.includes("Failed to fetch")) {
        errorObj = new Error("The server did not answer in time. Please tap Retry.");
      }
      callbacks.onError?.(errorObj);
    }
  })();

  return () => controller.abort();
}

/** "Not now" on a callback offer: kept with the chat, so the offer stays away after a reload and on other pages. */
export async function declineCallbackOffer(sessionId: string, conversationId: string | null, offerId: string): Promise<void> {
  if (!conversationId) return;
  const send = () => fetch(`${API_BASE}/api/v1/agent/callback-offer/decline`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, conversation_id: conversationId, offer_id: offerId }),
    keepalive: true,   // it still arrives when the student closes the chat right after
  });
  try {
    const res = await send();
    if (res.status >= 500) await send();
  } catch {
    await new Promise((r) => setTimeout(r, 2000));
    await send().catch(() => undefined);   // the card is hidden here, and an unanswered offer expires by itself
  }
}

const CONV_CACHE_TTL_MS = 30_000; // 30 seconds

export function invalidateConversationCache(sessionId: string): void {
  try {
    safeSession.removeItem(`conv_list_${sessionId}`);
  } catch {
    // Ignore storage quota / privacy mode exceptions
  }
}

/**
 * List all conversations for a session with sessionStorage caching (30s TTL)
 * to avoid duplicate network latency on sidebar navigation.
 */
export async function listConversations(
  sessionId: string
): Promise<ConversationSummary[]> {
  const cacheKey = `conv_list_${sessionId}`;
  try {
    const raw = safeSession.getItem(cacheKey);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.data) && Date.now() - parsed.timestamp < CONV_CACHE_TTL_MS) {
        return parsed.data as ConversationSummary[];
      }
    }
  } catch {
    // sessionStorage not available or parsing failed, proceed to network fetch
  }

  try {
    const res = await fetch(`${API_BASE}/api/v1/conversations`, {
      headers: { "X-Session-Id": sessionId },
    });
    const data = await handleResponse<ConversationSummary[]>(res, "Failed to load conversations");
    try {
      safeSession.setItem(cacheKey, JSON.stringify({ data, timestamp: Date.now() }));
    } catch {
      // sessionStorage quota exceeded, silent ignore
    }
    return data;
  } catch (err) {
    handleNetworkError(err, "Failed to load conversations");
  }
}

/**
 * Get a conversation with all messages.
 */
export async function getConversation(
  conversationId: string,
  sessionId: string,
  adminKey?: string
): Promise<ConversationDetail> {
  try {
    const headers: Record<string, string> = { "X-Session-Id": sessionId };
    if (adminKey) {
      headers["X-Admin-Key"] = adminKey;
    }
    const res = await fetch(
      // Both session and admin keys travel in headers, never in the URL.
      `${API_BASE}/api/v1/conversations/${conversationId}`,
      { headers }
    );
    return await handleResponse<ConversationDetail>(res, "Failed to load conversation");
  } catch (err) {
    handleNetworkError(err, "Failed to load conversation");
  }
}

/**
 * Load a public shared conversation snapshot without requiring session_id.
 */
export async function getSharedConversation(
  conversationId: string,
  sessionId: string
): Promise<ConversationDetail> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/shared/${conversationId}`, {
      headers: { "X-Session-Id": sessionId },
    });
    return await handleResponse<ConversationDetail>(res, "Failed to load shared conversation");
  } catch (err) {
    handleNetworkError(err, "Failed to load shared conversation");
  }
}

/**
 * Delete a conversation.
 */
export async function deleteConversation(
  conversationId: string,
  sessionId: string
): Promise<void> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/conversations/${conversationId}`, {
      method: "DELETE",
      headers: { "X-Session-Id": sessionId },
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Failed to delete conversation");
    }
    invalidateConversationCache(sessionId);
  } catch (err) {
    handleNetworkError(err, "Failed to delete conversation");
  }
}

export interface ConversationRecoveryContext {
  has_resumable_conversation: boolean;
  conversation_id?: string | null;
  title?: string | null;
  last_active_at?: string | null;
  student_name?: string | null;
  topic?: string | null;
  program_name?: string | null;
  board_name?: string | null;
  academic_stage?: string | null;
  score_text?: string | null;
  assessment_status: "completed" | "in_progress" | "none";
  scholarship_percent?: number | null;
  scholarship_label?: string | null;
  is_projected?: boolean;
  welcome_message?: string | null;
  total_messages?: number;
  workflow_step?: string | null;
  inactive_minutes?: number | null;
  resume_after_minutes?: number;
  offer_choice?: boolean;
  last_user_message?: string | null;
}

/**
 * Fetch structured recovery context for returning students.
 */
export async function fetchRecoveryContext(sessionId: string): Promise<ConversationRecoveryContext> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/agent/recovery-context`, { headers: sessionHeader(sessionId) });
    return await handleResponse<ConversationRecoveryContext>(res, "Failed to load recovery context");
  } catch {
    return { has_resumable_conversation: false, assessment_status: "none" };
  }
}

/**
 * Reset active conversation state for a fresh start while preserving verified identity & database records.
 */
export async function resetSessionConversation(sessionId: string, conversationId?: string | null): Promise<boolean> {
  // Starts a new conversation on the server: the previous one is kept (and its details filed with it).
  // Returns false when the server could not be reached, so the caller can say so instead of pretending.
  try {
    const res = await fetch(`${API_BASE}/api/v1/agent/reset-session`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        conversation_id: conversationId || null,
      }),
    });
    invalidateConversationCache(sessionId);
    return res.ok;
  } catch {
    return false;
  }
}


// ---- Admin API ----

export interface DocumentItem {
  id: string;
  title: string;
  document_type: string;
  department: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface AdminStats {
  total_documents: number;
  active_documents: number;
  total_conversations: number;
  total_messages: number;
  positive_feedback: number;
  negative_feedback: number;
}

export interface FeedbackPayload {
  session_id: string;
  conversation_id: string;
  message_id: string;
  rating: number;
  comment?: string;
}

export async function submitFeedback(
  payload: FeedbackPayload
): Promise<{ id: string; status: string }> {
  const res = await fetch(`${API_BASE}/api/v1/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to submit feedback");
  }
  return res.json();
}

export interface FeedbackItem {
  reviewed?: boolean;
  id: string;
  session_id: string;
  conversation_id: string;
  message_id: string;
  rating: number;
  comment: string | null;
  question?: string | null;
  answer?: string | null;
  created_at: string;
}

export async function fetchAdminStats(adminKey: string, signal?: AbortSignal): Promise<AdminStats> {
  const res = await fetch(`${API_BASE}/api/v1/admin/stats`, {
    signal,
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Invalid admin key or server error");
  return res.json();
}

export async function fetchAdminDocuments(adminKey: string, signal?: AbortSignal): Promise<{ documents: DocumentItem[]; total: number }> {
  const res = await fetch(`${API_BASE}/api/v1/admin/documents`, {
    signal,
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to fetch documents");
  return res.json();
}

export async function uploadDocument(adminKey: string, formData: FormData): Promise<DocumentItem> {
  const res = await fetch(`${API_BASE}/api/v1/admin/documents`, {
    method: "POST",
    headers: { "X-Admin-Key": adminKey },
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to upload document");
  }
  return res.json();
}

export async function deactivateDocument(adminKey: string, documentId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/admin/documents/${documentId}`, {
    method: "DELETE",
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to deactivate document");
}

export async function fetchAdminFeedback(adminKey: string, signal?: AbortSignal): Promise<{ items: FeedbackItem[]; total: number }> {
  const res = await fetch(`${API_BASE}/api/v1/admin/feedback`, {
    signal,
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to fetch feedback");
  return res.json();
}

export interface AdminStudentSummary {
  name?: string | null;
  phone?: string | null;
  program?: string | null;
  marks?: string | null;
  scholarship_percent?: number | null;
  request?: string | null;
  lead_status?: string | null;
  lead_id?: string | null;
  language?: string | null;
  is_parent?: boolean | null;
}

export interface AdminConversationItem {
  website?: string;
  id: string;
  session_id: string;
  title: string;
  message_count: number;
  user_message_count: number;
  assistant_message_count: number;
  positive_feedback_count: number;
  negative_feedback_count: number;
  created_at: string;
  updated_at: string;
  last_message_preview: string | null;
  student?: AdminStudentSummary | null;
}

export interface AdminMessageFeedback {
  id: string;
  rating: number;
  comment: string | null;
  created_at: string;
}

export interface AdminMessageDetail {
  id: string;
  role: "user" | "assistant";
  content: string;
  model: string | null;
  sources: Array<{
    document_id: string;
    title: string;
    section?: string | null;
    page?: number | null;
    page_url?: string | null;
    department?: string | null;
  }> | null;
  feedback: AdminMessageFeedback | null;
  cards?: any[] | null;
  suggestions?: string[] | null;
  metadata?: Record<string, any> | null;
  created_at: string;
}

export interface AdminConversationDetail {
  id: string;
  session_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: AdminMessageDetail[];
  student?: AdminStudentSummary | null;
  /** The website of the latest question, or why none is known. */
  website?: string | null;
}

export interface AdminConversationsResponse {
  conversations: AdminConversationItem[];
  total: number;
  page: number;
  page_size: number;
}

function adminSearchHeaders(key:string,search?:string) {
  const headers: Record<string,string> = {"X-Admin-Key":key};
  if (search) headers["X-CRM-Search"]=encodeURIComponent(search);
  return headers;
}

export async function fetchAdminConversations(
  adminKey: string,
  params: {
    page?: number;
    pageSize?: number;
    search?: string;
    feedbackFilter?: string;
    range?: Span;
  } = {},
  signal?: AbortSignal,
): Promise<AdminConversationsResponse> {
  const query = new URLSearchParams();
  if (params.page) query.set("page", String(params.page));
  if (params.pageSize) query.set("page_size", String(params.pageSize));
  if (params.feedbackFilter) query.set("feedback_filter", params.feedbackFilter);
  applySpan(query,params.range);

  const res = await fetch(`${API_BASE}/api/v1/admin/conversations?${query.toString()}`, {
    signal,
    headers: adminSearchHeaders(adminKey,params.search),
  });
  if (!res.ok) throw new Error("Failed to fetch conversations");
  return res.json();
}

export async function fetchAdminConversationDetail(
  adminKey: string,
  conversationId: string,
  signal?: AbortSignal,
): Promise<AdminConversationDetail> {
  const res = await fetch(`${API_BASE}/api/v1/admin/conversations/${conversationId}`, {
    signal,
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to fetch conversation details");
  return res.json();
}

export async function deleteAdminConversation(
  adminKey: string,
  conversationId: string
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/admin/conversations/${conversationId}`, {
    method: "DELETE",
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to delete conversation");
}

export async function promoteExemplar(
  adminKey: string,
  payload: { message_id: string; question: string; answer: string }
): Promise<{ success: boolean; message: string }> {
  const res = await fetch(`${API_BASE}/api/v1/admin/exemplars/promote`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Admin-Key": adminKey,
    },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to promote exemplar");
  }
  return res.json();
}

export async function downloadAllConversations(
  adminKey: string,
  format: "markdown" | "json" | "csv" = "markdown",
  filters?: { search?: string; feedbackFilter?: string; range?:Span; masked?:boolean; conversationId?:string }
): Promise<void> {
  const query = new URLSearchParams();
  query.set("format", format);
  if(filters?.conversationId)query.set("conversation_id",filters.conversationId);
  applySpan(query,filters?.range);
  query.set("masked",String(filters?.masked!==false));
  if (filters?.feedbackFilter && filters.feedbackFilter !== "all") {
    query.set("feedback_filter", filters.feedbackFilter);
  }

  const res = await fetch(`${API_BASE}/api/v1/admin/conversations/export?${query.toString()}`, {
    headers: adminSearchHeaders(adminKey,filters?.search),
  });
  if (!res.ok) throw new Error("Failed to export conversations dataset");

  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  const ext = format === "markdown" ? "md" : format;
  a.download = `sru-buddy-chats_${filters?.range?.dateFrom||"all"}_${filters?.range?.dateTo||""}_IST.${ext}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);
}

export interface EvaluationRecordItem {
  id: string;
  test_id: string | null;
  category: string | null;
  question: string;
  expected_answer: string | null;
  actual_answer: string;
  groundedness_score: number;
  latency_ms: number | null;
  passed: boolean;
  created_at: string | null;
}

export interface EvaluationListResponse {
  total: number;
  page: number;
  page_size: number;
  records: EvaluationRecordItem[];
}

export async function fetchAdminEvaluations(
  adminKey: string,
  page: number = 1,
  pageSize: number = 50
): Promise<EvaluationListResponse> {
  const res = await fetch(
    `${API_BASE}/api/v1/admin/evaluations?page=${page}&page_size=${pageSize}`,
    {
      headers: { "X-Admin-Key": adminKey },
    }
  );
  if (!res.ok) throw new Error("Failed to load evaluation records");
  return res.json();
}

export interface AdminJobItem {
  job_id: string;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed" | string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  result: Record<string, unknown> | unknown[] | string | number | boolean | null;
  error: string | null;
}

export async function enqueueDocumentUploadJob(adminKey: string, formData: FormData): Promise<AdminJobItem> {
  const res = await fetch(`${API_BASE}/api/v1/admin/jobs/documents`, {
    method: "POST",
    headers: { "X-Admin-Key": adminKey },
    body: formData,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to queue document upload");
  }
  return res.json();
}

export async function enqueueEvaluationJob(adminKey: string): Promise<AdminJobItem> {
  const res = await fetch(`${API_BASE}/api/v1/admin/jobs/evaluations`, {
    method: "POST",
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to queue evaluation job");
  }
  return res.json();
}

export async function fetchAdminJob(adminKey: string, jobId: string): Promise<AdminJobItem> {
  const res = await fetch(`${API_BASE}/api/v1/admin/jobs/${encodeURIComponent(jobId)}`, {
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to fetch background job status");
  return res.json();
}

export async function pollAdminJob(
  adminKey: string,
  jobId: string,
  intervalMs: number = 1200,
  timeoutMs: number = 120000
): Promise<AdminJobItem> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const job = await fetchAdminJob(adminKey, jobId);
    if (job.status === "completed") return job;
    if (job.status === "failed") {
      throw new Error(job.error || "Background job failed");
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new Error("Background job timed out");
}

export async function runAdminBenchmark(adminKey: string): Promise<any> {
  const res = await fetch(`${API_BASE}/api/v1/admin/evaluations/run`, {
    method: "POST",
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to run benchmark suite");
  return res.json();
}

// ---- Prospective Leads API ----

export interface ProspectiveLeadItem {
  id: string;
  name: string;
  phone: string;
  email: string | null;
  program_interest: string | null;
  score: string | null;
  exam_type: string | null;
  source: string;
  conversation_id: string | null;
  status: string;
  created_at: string;
  metadata?: any;
  /** Lists only: the website the lead came from, or why none is known. */
  website?: string | null;
  /** Lists only: the programme was only asked about in the chat; the student has not chosen one. */
  program_asked?: boolean;
  // hostel interest and regional personalization (docs/74)
  home_state?: string | null;
  hostel_interested?: boolean;
  hostel_interest_at?: string | null;
  state_captured_at?: string | null;
  // adaptive language (docs/75): preferred_* were chosen by the student; last_detected_language is automatic
  preferred_language?: string | null;
  preferred_script?: string | null;
  last_detected_language?: string | null;
  language_preference_updated_at?: string | null;
}

/** Lead filters added with the hostel insights (docs/74). Dates are YYYY-MM-DD (whole days, local time). */
export interface LeadHostelFilters {
  preset?:string;
  owner?:string;
  request_type?:string;
  website?:string;
  queue?:string;
  placement?:string;
  campaign?:string;
  consent?:string;
  homeState: string; // "all", "not_provided" or a state name
  hostel: "all" | "yes" | "no";
  dateFrom: string;
  dateTo: string;
  /** Chosen language: "all", "not_selected" or a language code (docs/75). */
  language?: string;
}

export const DEFAULT_LEAD_HOSTEL_FILTERS: LeadHostelFilters = { homeState: "all", hostel: "all", dateFrom: "", dateTo: "", language: "all" };

function dayBound(day:string,end:boolean):string|undefined {
  if(!day) return;
  const stamp=Date.parse(day+"T00:00:00+05:30");
  return Number.isFinite(stamp)?new Date(stamp+(end?86399999:0)).toISOString():undefined;
}

function applySpan(q:URLSearchParams,span?:Span,leads=false){
  if(!span)return;
  if(span.dateFrom) q.set("date_from",dayBound(span.dateFrom,false)!);
  if(span.active) q.set("date_from",new Date(Math.max(Date.parse(dayBound(span.dateFrom,false)!),Date.now()-300000)).toISOString());
  if(span.dateTo) q.set("until",new Date(Date.parse(dayBound(span.dateTo,true)!)+1).toISOString());
  if(span.website) q.set("website",span.website);
  if(!leads && span.language) q.set("language",span.language);
}

function hostelFilterParams(f: LeadHostelFilters | undefined, out: URLSearchParams): URLSearchParams {
  if (!f) return out;
  if (f.homeState && f.homeState !== "all") out.set("home_state", f.homeState);
  if (f.hostel !== "all") out.set("hostel_interested", f.hostel === "yes" ? "true" : "false");
  if (f.language && f.language !== "all") out.set("preferred_language", f.language);
  applySpan(out,f,true);
  for (const name of ["owner","queue","request_type","placement","campaign","consent"] as const) if (f[name]) out.set(name,f[name]!);
  return out;
}

export interface HostelInsights {
  total_interested: number;
  telangana: number;
  other_states: number;
  outside_india: number;
  not_provided: number;
  states_represented: number;
  completion_rate: number;
  by_state: { state: string; code: string; count: number }[];
}

export async function fetchHostelInsights(
  adminKey: string,
  range: { dateFrom: string; dateTo: string },
  signal?: AbortSignal,
): Promise<HostelInsights> {
  const q = new URLSearchParams();
  const from = dayBound(range.dateFrom, false);
  const to = dayBound(range.dateTo, true);
  if (from) q.set("date_from", from);
  if (to) q.set("date_to", to);
  return adminJson<HostelInsights>(adminKey, `/leads/hostel-insights${q.toString() ? `?${q}` : ""}`, { signal });
}

export interface LeadListResponse {
  total: number;
  items: ProspectiveLeadItem[];
}

export interface LeadStats {
  total_leads: number;
  chat_leads: number;
  calculator_leads: number;
  today_leads: number;
  enrolled_leads: number;
}

export interface CreateLeadPayload {
  name: string;
  phone: string;
  email?: string;
  program_interest?: string;
  score?: string;
  exam_type?: string;
  source?: string;
  conversation_id?: string;
  metadata?: any;
  /** Where the student is (filled in by createLead when left out). */
  attribution?: LeadAttribution;
}

/** The public lead form only learns that the request was saved, never the saved record (security review, Dec 2026). */
export interface LeadCreated {
  id: string;
  received: boolean;
}

export async function createLead(payload: CreateLeadPayload): Promise<LeadCreated> {
  const res = await fetch(`${API_BASE}/api/v1/leads`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...payload, attribution: payload.attribution ?? currentAttribution() }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || "Failed to register lead");
  }
  return res.json();
}

export async function fetchAdminLeads(
  adminKey: string,
  params: {
    page?: number;
    pageSize?: number;
    search?: string;
    program?: string;
    source?: string;
    status?: string;
    hostel?: LeadHostelFilters;
  } = {},
  signal?: AbortSignal,
): Promise<LeadListResponse> {
  const searchParams = hostelFilterParams(params.hostel, new URLSearchParams());
  if (params.page) searchParams.set("page", String(params.page));
  if (params.pageSize) searchParams.set("page_size", String(params.pageSize));
  if (params.program) searchParams.set("program", params.program);
  if (params.source) searchParams.set("source", params.source);
  if (params.status) searchParams.set("status", params.status);

  const res = await fetch(`${API_BASE}/api/v1/admin/leads?${searchParams.toString()}`, {
    signal,
    headers: adminSearchHeaders(adminKey,params.search),
  });
  if (!res.ok) throw new Error("Failed to load prospective leads");
  return res.json();
}

export async function fetchAdminLeadStats(adminKey: string): Promise<LeadStats> {
  const res = await fetch(`${API_BASE}/api/v1/admin/leads/stats`, {
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Failed to load lead statistics");
  return res.json();
}

export async function updateLeadStatus(
  adminKey: string,
  leadId: string,
  status: string, previous?:string
): Promise<ProspectiveLeadItem> {
  const res = await fetch(`${API_BASE}/api/v1/admin/leads/${leadId}/status`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      "X-Admin-Key": adminKey,
    },
    body: JSON.stringify({ status, previous }),
  });
  if (!res.ok) throw new Error("Failed to update lead status");
  return res.json();
}

export async function exportAdminLeads(
  adminKey: string,
  params: { search?: string; program?: string; source?: string; status?: string; hostel?: LeadHostelFilters; masked?:boolean } = {}
): Promise<void> {
  const q = hostelFilterParams(params.hostel, new URLSearchParams());
  q.set("masked",String(params.masked!==false));
  for (const k of ["program", "source", "status"] as const) {
    const v = params[k];
    if (v && v !== "all") q.set(k, v);
  }
  const res = await fetch(`${API_BASE}/api/v1/admin/leads/export${q.toString() ? `?${q}` : ""}`, {
    headers: adminSearchHeaders(adminKey,params.search),
  });
  if (!res.ok) throw new Error("Failed to export leads");
  const blob = await res.blob();
  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `sru-buddy-leads_${params.hostel?.dateFrom||"all"}${params.hostel?.dateTo&&params.hostel.dateFrom!==params.hostel.dateTo?"_"+params.hostel.dateTo:""}_IST.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.URL.revokeObjectURL(url);
}






// ---- v4.12.0: agent features ---------------------------------------------------------------------------

export interface CounsellorConnectStatus {
  request_id: string;
  status: "waiting" | "accepted" | "busy";
  seconds_left: number;
  wait_seconds: number;
  phone_last4: string;
  first_name?: string;
  counsellor?: string | null;
}

/** "Talk to a counsellor": the student's card polls its request. */
export async function fetchConnectStatus(requestId: string, sessionId: string): Promise<CounsellorConnectStatus> {
  const res = await fetch(
    `${API_BASE}/api/v1/agent/connect/${encodeURIComponent(requestId)}`,
    { headers: sessionHeader(sessionId) }
  );
  if (!res.ok) throw new Error(res.status === 404 ? "not_found" : "failed");
  return res.json();
}

/** One Quick Start tile under the opening welcome message (Admin -> Agent -> Quick Start tiles). */
export interface WelcomeTile {
  id: string;
  title: string;
  badge: string;
  icon: string;
  prompt: string;
  subtitle?: string;
  enabled?: boolean;
}

let welcomeActionsRequest: Promise<{ heading: string; items: WelcomeTile[] }> | null = null;

/** The Quick Start tiles set in the admin panel (public; cached for the page). */
export function fetchWelcomeActions(): Promise<{ heading: string; items: WelcomeTile[] }> {
  if (!welcomeActionsRequest) {
    welcomeActionsRequest = fetch(`${API_BASE}/api/v1/agent/welcome-actions`)
      .then((res) => handleResponse<{ heading: string; items: WelcomeTile[] }>(res, "Failed to load quick start"))
      .catch((error) => {
        welcomeActionsRequest = null;
        throw error;
      });
  }
  return welcomeActionsRequest;
}

export interface EventHighlight {
  id: string;
  title: string;
  when: string;
  summary: string;
  image_url: string;
  video_id: string;
  keywords: string;
  enabled?: boolean;
}

export interface ChatAd {
  id: string;
  title: string;
  subtitle: string;
  tag: string;
  image_url: string;
  cta_text: string;
  link_url: string;
  enabled?: boolean;
}

export interface AddedVideo {
  id: string;
  title: string;
  category: string;
  type: "video" | "short";
  keywords: string;
}

export interface VideoChanges {
  hidden: string[];
  topics: Record<string, string>;
  added: AddedVideo[];
}

export interface BuiltinVideo {
  id: string;
  title: string;
  category: string;
  type: string;
  url: string;
  thumbnail_url: string;
}

let chatAdsRequest: Promise<{ rotate_seconds: number; items: ChatAd[] }> | null = null;

/** The small ads at the bottom of the chat (Admin -> Campus media -> Ads). Loaded once per page. */
export function fetchChatAds(): Promise<{ rotate_seconds: number; items: ChatAd[] }> {
  if (!chatAdsRequest) {
    chatAdsRequest = fetch(`${API_BASE}/api/v1/agent/chat-ads`)
      .then((res) => handleResponse<{ rotate_seconds: number; items: ChatAd[] }>(res, "Failed to load ads"))
      .catch((error) => {
        chatAdsRequest = null;
        throw error;
      });
  }
  return chatAdsRequest;
}

export interface ChatSettings {
  concession_picker: "grouped" | "table";
  connect_enabled: boolean;
  /** Ring every time (24x7); off: only during office hours. */
  connect_any_time: boolean;
  ai_answers: boolean;
  /** Students can register with SR University in the chat (docs/126). */
  registration_enabled: boolean;
  suggestion_chips: "next_steps" | "questions_only" | "always";
  fee_questions: "evaluate_first" | "fee_card";
  welcome_tiles: WelcomeTile[];
  event_highlights: EventHighlight[];
  campus_social_suggestions: boolean;
  chat_ads: ChatAd[];
  ads_rotate_seconds: number;
  videos: VideoChanges;
  connect_wait_seconds: number;
  office_hours_start: string;
  office_hours_end: string;
  office_days: number[];
}

export interface ChatSettingsResponse {
  settings: ChatSettings;
  descriptions: Record<string, string>;
  updated_at?: string | null;
}

async function adminJson<T>(adminKey: string, path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE}/api/v1/admin${path}`, {
    ...init,
    headers: { "X-Admin-Key": adminKey, ...(init.body ? { "Content-Type": "application/json" } : {}), ...(init.headers || {}) },
  });
  if (!res.ok) {
    let detail = "";
    try {
      const body = await res.json();
      detail = typeof body?.detail === "string" ? body.detail : "";
    } catch {}
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return res.json();
}

// Images uploaded in Admin -> Campus media (v4.15.1): stored in the database, served at /api/v1/agent/media/<id>.
export function isImageSource(u: string) {
  const v = (u || "").trim();
  return !v || /^https:\/\/\S+$/i.test(v) || MEDIA_PATH.test(v);
}

export const MEDIA_PATH = /^\/api\/v1\/agent\/media\/[a-f0-9]{20}$/;

/** A usable image address: an https:// link, or an uploaded image (made absolute against the API). */
export function mediaUrl(u?: string | null): string {
  const v = (u || "").trim();
  if (MEDIA_PATH.test(v)) return `${API_BASE}${v}`;
  return /^https:\/\/\S+$/i.test(v) ? v : "";
}

export async function uploadAdminImage(adminKey: string, file: Blob, name: string)
  : Promise<{ id: string; url: string; type: string; size: number }> {
  const form = new FormData();
  form.append("file", file, name);
  const res = await fetch(`${API_BASE}/api/v1/admin/media`, { method: "POST", headers: { "X-Admin-Key": adminKey }, body: form });
  if (!res.ok) {
    let detail = "";
    try {
      const body = await res.json();
      detail = typeof body?.detail === "string" ? body.detail : "";
    } catch {}
    throw new Error(detail || `Upload failed (${res.status})`);
  }
  return res.json();
}

export function fetchChatSettings(adminKey: string) {
  return adminJson<ChatSettingsResponse>(adminKey, "/settings");
}

export function saveChatSettings(adminKey: string, changes: Partial<ChatSettings>) {
  return adminJson<ChatSettingsResponse>(adminKey, "/settings", { method: "PUT", body: JSON.stringify(changes) });
}

export function fetchAdminVideos(adminKey: string) {
  return adminJson<{ builtin: BuiltinVideo[]; topics: string[]; changes: VideoChanges }>(adminKey, "/videos");
}

export interface LiveRequest {
  request_id: string;
  first_name: string;
  phone: string;
  seconds_left: number;
  case: Record<string, any>;
  lead_id?: string | null;
}

export function fetchLiveRequests(adminKey: string) {
  return adminJson<{ requests: LiveRequest[]; in_office_hours: boolean; rings_now?: boolean }>(adminKey, "/live-requests");
}

export function acceptLiveRequest(adminKey: string, requestId: string, counsellor?: string) {
  const q = counsellor ? `?counsellor=${encodeURIComponent(counsellor)}` : "";
  return adminJson<{ status: string; phone: string; first_name: string; case: Record<string, any> }>(
    adminKey, `/live-requests/${encodeURIComponent(requestId)}/accept${q}`, { method: "POST" }
  );
}

export interface CopilotLead {
  lead_id: string;
  name: string;
  phone: string;
  program?: string | null;
  status: string;
  created_at?: string | null;
  score: number;
  tier: "hot" | "warm" | "later";
  reasons: string[];
  case: Record<string, any>;
}

export function fetchCopilotPriorities(adminKey: string, limit = 20) {
  return adminJson<{ leads: CopilotLead[] }>(adminKey, `/copilot/priorities?limit=${limit}`);
}

export function fetchCopilotDraft(adminKey: string, leadId: string) {
  return adminJson<{ lead_id: string; text: string; whatsapp_url?: string | null }>(
    adminKey, `/copilot/draft/${encodeURIComponent(leadId)}`
  );
}


// ---- Adaptive Language Intelligence (docs/75) --------------------------------------------------------------------
export interface LanguagePreferences {
  preferred_language: string | null;
  preferred_script: string;
  auto_language_switch: boolean;
  language_lock?: boolean;
  language_preference_updated_at?: string | null;
  last_detected_language?: string | null;
  onboarding?: "completed" | "skipped" | null;
  preferred_language_other?: string | null;
}

export async function fetchLanguagePreferences(sessionId: string): Promise<LanguagePreferences> {
  const res = await fetch(`${API_BASE}/api/v1/agent/language-preferences`, { headers: sessionHeader(sessionId) });
  if (!res.ok) throw new Error("Could not load your language settings");
  return (await res.json()).preferences;
}

export async function saveLanguagePreferences(
  sessionId: string,
  changes: {
    preferred_language?: string | null;
    preferred_script?: string;
    auto_language_switch?: boolean;
    custom_language?: string;
    onboarding?: "completed" | "skipped";
    source?: "onboarding" | "settings";
    conversation_id?: string | null;
  },
): Promise<LanguagePreferences> {
  const body: Record<string, unknown> = { session_id: sessionId, ...changes };
  if ("preferred_language" in changes) body.preferred_language = changes.preferred_language || "auto";
  const res = await fetch(`${API_BASE}/api/v1/agent/language-preferences`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error("Could not save your language settings");
  return (await res.json()).preferences;
}

export interface LanguageInsights {
  explicit_users: number;
  users_without_explicit: number;
  active_users: number;
  by_language: { code: string; name: string; count: number }[];
  detected_languages: { code: string; name: string; count: number }[];
  reply_languages: { code: string; name: string; turns: number }[];
  scripts: { roman: number; native: number };
  modes: { auto: number; locked: number };
  by_state: { state: string; total: number; languages: { code: string; name: string; count: number }[] }[];
  trend: { date: string; languages: Record<string, number> }[];
  changes: { from: string; from_name: string; to: string; to_name: string; count: number }[];
  change_sources: Record<string, number>;
  total_changes: number;
}

export interface LanguageInsightFilters {
  dateFrom?: string;
  dateTo?: string;
  language?: string;
  homeState?: string;
}

function languageInsightQuery(f: LanguageInsightFilters): string {
  const q = new URLSearchParams();
  if (f.dateFrom) q.set("date_from", dayBound(f.dateFrom,false)!);
  if (f.dateTo) q.set("date_to", dayBound(f.dateTo,true)!);
  if (f.language && f.language !== "all") q.set("language", f.language);
  if (f.homeState && f.homeState !== "all") q.set("home_state", f.homeState);
  return q.toString();
}

export async function fetchLanguageInsights(adminKey: string, f: LanguageInsightFilters, signal?: AbortSignal): Promise<LanguageInsights> {
  const res = await fetch(`${API_BASE}/api/v1/admin/language-insights?${languageInsightQuery(f)}`, {
    signal,
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error(res.status === 401 || res.status === 403 ? "Not authorised" : "Could not load language insights");
  return res.json();
}

export async function exportLanguageInsights(adminKey: string, f: LanguageInsightFilters): Promise<Blob> {
  const res = await fetch(`${API_BASE}/api/v1/admin/language-insights/export?${languageInsightQuery(f)}`, {
    headers: { "X-Admin-Key": adminKey },
  });
  if (!res.ok) throw new Error("Could not export");
  return res.blob();
}
