/**
 * Registering with SR University from the chat (docs/126): the server's calls and what this browser remembers.
 *
 * The answer to a registration holds the student's own sign-in link, which works like a password. It is kept in this
 * page's memory only: never stored, never logged.
 */
import { API_BASE, sessionHeader } from "./api";
import { currentAttribution } from "../utils/attribution";
import { safeLocal } from "../utils/safeStorage";

export interface Course {
  /** as the university's CRM spells it */
  name: string;
  level: "ug" | "pg";
  /** the fee card programmes it stands for */
  programs: string[];
}

export interface RegistrationOptions {
  open: boolean;
  courses: Course[];
  states: { code: string; name: string }[];
  consent: string;
  sign_in_url: string;
  apply_url: string;
}

export interface RegistrationDetails {
  course: string;
  name: string;
  mobile: string;
  email: string;
  state_code: string;
  city: string;
  consent: boolean;
}

export type RegistrationField = keyof RegistrationDetails;

export interface Registration {
  status: "registered" | "already_registered" | "refused" | "unclear" | "unavailable";
  course: string | null;
  system_id: string | null;
  url: string | null;
}

/** The server did not take the request: the fields to correct, or a message for the student. */
export class RegistrationRefused extends Error {
  fields: RegistrationField[];

  constructor(message: string, fields: RegistrationField[] = []) {
    super(message);
    this.fields = fields;
  }
}

/** What this browser remembers of a registration, so the chat can say "Continue". It signs nobody in. */
export interface Registered {
  course: string;
  system_id: string | null;
}

const STORAGE_KEY = "sru_registration";

// For this page only. `draft`: what was typed, so closing the form by accident loses nothing. `finished`: the
// registration with its sign-in link, because the university counts every request for one.
let draft: { details: RegistrationDetails; program?: string } | null = null;
let finished: Promise<Registration | null> | null = null;
let optionsRequest: Promise<RegistrationOptions | null> | null = null;

/** The form's menus, once per page. Null: the chat does not offer registration now. */
export function fetchRegistrationOptions(): Promise<RegistrationOptions | null> {
  optionsRequest ??= fetch(`${API_BASE}/api/v1/registrations/options`)
    .then((res) => (res.ok ? res.json() : null))
    .then((options) => (options?.open ? options : null))
    .catch(() => {
      optionsRequest = null;
      return null;
    });
  return optionsRequest;
}

/** City names to suggest. Without them the field is typed as it is. */
export async function fetchCities(state: string): Promise<string[]> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/registrations/cities/${state}`);
    return res.ok ? await res.json() : [];
  } catch {
    return [];
  }
}

async function post(path: string, sessionId: string, body?: object): Promise<Response> {
  const slow = new AbortController();
  const timer = window.setTimeout(() => slow.abort(), 60_000);
  try {
    return await fetch(`${API_BASE}/api/v1/registrations${path}`, {
      method: "POST",
      headers: { ...(body && { "Content-Type": "application/json" }), ...sessionHeader(sessionId) },
      body: body && JSON.stringify(body),
      signal: slow.signal,
    });
  } finally {
    window.clearTimeout(timer);
  }
}

const ended = (status: Registration["status"]): Registration => ({ status, course: null, system_id: null, url: null });

/** Trying again after "unclear" is safe: neither our server nor the university's takes the same number twice. */
export async function register(
  sessionId: string,
  conversationId: string | null,
  details: RegistrationDetails,
): Promise<Registration> {
  let res: Response;
  let answer: any;
  try {
    res = await post("", sessionId, {
      ...details, city: details.city.trim() || null, conversation_id: conversationId, attribution: currentAttribution(),
    });
    answer = await res.json();
  } catch {
    return ended("unclear");
  }
  if (res.ok) {
    if (answer.status === "registered") {
      finished = Promise.resolve(answer);
      draft = null;
      safeLocal.setItem(STORAGE_KEY, JSON.stringify({ course: answer.course, system_id: answer.system_id }));
    }
    return answer;
  }
  if (res.status >= 500) return ended("unclear");
  if (res.status === 429 && typeof answer.detail === "string") throw new RegistrationRefused(answer.detail);
  if (res.status === 422 && Array.isArray(answer.detail)) {
    const wrong = answer.detail.map((problem: any) => problem.loc?.[1]).filter((field: string) => field in details);
    if (wrong.length) throw new RegistrationRefused("", wrong);
  }
  return ended("unavailable");
}

/** The way back for the browser that registered. Null: the student signs in with a password. */
export function continueRegistration(sessionId: string): Promise<Registration | null> {
  if (finished) return finished;
  const asked: Promise<Registration | null> = post("/continue", sessionId)
    .then((res) => (res.ok ? res.json() : null))
    .catch(() => null)
    .then((answer) => {
      if (!answer?.url && finished === asked) finished = null;      // ask again next time
      return answer;
    });
  finished = asked;
  return asked;
}

/**
 * Opens the application in a new tab. Not an <a href>: Google Analytics records the address of every outside link that
 * is tapped. False: the browser blocked the tab.
 */
export function openApplication(url: string): boolean {
  const tab = window.open(url, "_blank");
  if (tab) tab.opener = null;
  return Boolean(tab);
}

export function readRegistered(): Registered | null {
  try {
    const saved = JSON.parse(safeLocal.getItem(STORAGE_KEY) || "null");
    return typeof saved?.course === "string" ? { course: saved.course, system_id: saved.system_id || null } : null;
  } catch {
    return null;
  }
}

export const readDraft = () => draft;

export function keepDraft(details: RegistrationDetails, program?: string): void {
  draft = { details, program };
}

/** A new chat starts with an empty form and without the sign-in link. "Not {name}?" also forgets the registration. */
export function leaveRegistration(forgetIdentity: boolean): void {
  draft = null;
  finished = null;
  if (forgetIdentity) safeLocal.removeItem(STORAGE_KEY);
}
