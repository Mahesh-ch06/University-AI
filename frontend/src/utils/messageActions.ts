/**
 * Reply / Edit helpers for the chat (v4.17.1).
 *
 * A reply refers to a SAVED message by its server id; the server checks it belongs to this conversation and gives
 * the model that message (and, for a fee card, that card's own estimate). Only the latest message the student
 * typed can be edited; the server restores the state from before it and answers the corrected text.
 */
import type { MessageData } from "../services/api";

/** The fixed greeting shown before the student types anything; it is not an answer. */
export const WELCOME_MESSAGE_ID = "welcome-sru-buddy";

/** Cards that show a fee result; each applicant has their own current estimate. The fee stages (docs/99):
 *  fee_tuition (1), fee_schedule (2) and fee_summary (3) are views of one calculator snapshot. */
export const FEE_CARD_TYPES = new Set([
  "fee_tuition",
  "fee_schedule",
  "fee_summary",
  "calculate_fee",
  "concession_fee",
  "fee_plan",
]);

/** The calculator snapshot a message's fee card shows (fee stages carry one), or null. */
export function feeSnapshotOf(message: Pick<MessageData, "cards"> | null | undefined): string | null {
  const card = (message?.cards || []).find((c: any) => FEE_CARD_TYPES.has(c?.type));
  const id = card?.data?.snapshot_id;
  return typeof id === "string" && id ? id : null;
}

/** An earlier fee card is outdated unless it shows the same snapshot as the latest one (another stage of it). */
export function isFeeOutdated(
  message: Pick<MessageData, "id" | "cards">,
  latestId: string | null,
  latestSnapshot: string | null
): boolean {
  if (!latestId || message.id === latestId) return false;
  const own = feeSnapshotOf(message);
  return !(own && latestSnapshot && own === latestSnapshot);
}

type FeeMessage = Pick<MessageData, "id" | "cards">;

function confirmedFee(message: FeeMessage) {
  return message.cards?.find((c: any) => FEE_CARD_TYPES.has(c?.type) && !c.data?.scenario);
}

/** One person's fees for one course. Asking the price of another course does not make this one outdated. */
function courseKey(card: any): string | null {
  const course = card.data?.program || card.data?.course;
  return course ? `${card.data?.applicant || "self"}|${course}` : null;
}

/** Each applicant's latest fee message, and also their latest one for every course ("self|MBA").
 *  Hypothetical estimates stay visible without replacing the original. */
export function latestFeesByApplicant(messages: FeeMessage[]) {
  const latest = new Map<string, FeeMessage>();
  for (const message of messages) {
    const card = confirmedFee(message);
    if (!card) continue;
    latest.set(card.data?.applicant || "self", message);
    const course = courseKey(card);
    if (course) latest.set(course, message);
  }
  return latest;
}

export function outdatedForApplicant(message: FeeMessage, latest: Map<string, FeeMessage>): boolean {
  const card = confirmedFee(message);
  if (!card) return false;
  const current = latest.get(courseKey(card) ?? (card.data?.applicant || "self"));
  return isFeeOutdated(message, current?.id ?? null, feeSnapshotOf(current));
}

const isFee = (card: any): boolean => FEE_CARD_TYPES.has(card?.type) && !card.data?.scenario;

/** The newest answer that leads to admission: a fee, or one that names the university's form (docs/126). With it, whose
 *  the latest fee is and for which programme. The PhD has forms of its own, and its answers name those. */
export function admissionAnswer(messages: MessageData[]): { id: string; program?: string; forSelf: boolean } | null {
  const answers = messages.filter((m) => m.role === "assistant" && !m.protected).reverse();
  const found = answers.find((m) => m.cards?.some(isFee) || m.content.includes("admission.sru.edu.in"));
  if (!found) return null;
  const fee = answers.flatMap((m) => m.cards || []).find(isFee)?.data;
  return { id: found.id, program: fee?.program_key, forSelf: (fee?.applicant || "self") === "self" };
}

export interface ReplyPreview {
  /** "Fee estimate", "SRU Buddy" or "You" */
  label: string;
  /** one line: the card's programme / scholarship / first-year amount, or the start of the message */
  text: string;
}

const MAX_PREVIEW = 110;

function plain(markdown: string): string {
  return (markdown || "")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_`>#|~]/g, " ")
    .replace(/-{3,}/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function shorten(text: string): string {
  return text.length > MAX_PREVIEW ? `${text.slice(0, MAX_PREVIEW - 1).trimEnd()}…` : text;
}

function money(value: unknown): string {
  if (typeof value === "number" && Number.isFinite(value)) return `₹${value.toLocaleString("en-IN")}`;
  return typeof value === "string" ? value : "";
}

/** One line naming a fee card's estimate, taken only from the card's own data (nothing is recalculated). */
export function feeCardSummary(card: any): string {
  const d = (card && (card.data || card)) || {};
  const program = d.program || d.program_name || d.course || "";
  const scholarship =
    d.scholarship && typeof d.scholarship === "object"
      ? String(d.scholarship.label || "").replace(/\s*\(.*\)\s*$/, "") // "25% merit scholarship (rules...)"
      : d.scholarship_percent
        ? `${d.scholarship_percent}% scholarship`
        : "";
  if (card?.type === "fee_tuition") {
    const tuition = money(d.semester_tuition?.confirmed?.[0] || d.semester_tuition?.standard);
    return [program, tuition ? `Semester 1 tuition ${tuition}` : ""].filter(Boolean).join(" · ");
  }
  const total = money(d.payable_confirmed || d.first_year_total || d.first_year_total_payable);
  return [program, scholarship, total ? `${total} first year` : ""].filter(Boolean).join(" · ");
}

export function replyPreviewFor(message: MessageData): ReplyPreview {
  const fee = (message.cards || []).find((c: any) => FEE_CARD_TYPES.has(c?.type));
  if (fee) {
    return { label: "Fee estimate", text: shorten(feeCardSummary(fee) || plain(message.content)) };
  }
  return { label: message.role === "assistant" ? "SRU Buddy" : "You", text: shorten(plain(message.content)) };
}

/** A message the server has saved (so it can be replied to): not the local welcome card, not a held message. */
export function isSavedMessage(message: MessageData | undefined, streamingId?: string | null): boolean {
  if (!message || !message.id) return false;
  if (message.id === streamingId) return false;
  return !message.id.startsWith("welcome-") && !message.id.startsWith("pending-");
}

/**
 * The student's message that can be edited: their latest TYPED message (buttons may have been tapped after it),
 * saved by the server. Returns its id, whether a request to the admissions team was started from it or after it
 * (then it cannot be edited), and the button choices made after it (replayed after the edit when still offered).
 */
export interface LaterChoice {
  /** what the student tapped */
  text: string;
  /** the cards of the answer it was chosen from (the step that asked for it) */
  askedWith: string[];
}

const cardTypes = (cards?: any[]) => (cards || []).map((c) => c?.type).filter(Boolean).sort();

export function editableMessage(
  messages: MessageData[]
): { id: string; blocked: boolean; laterChoices: LaterChoice[] } | null {
  let blocked = false;
  const laterChoices: LaterChoice[] = [];
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m.role !== "user") continue;
    if (!isSavedMessage(m)) return null;
    blocked = blocked || Boolean(m.action_done);
    if (m.source === "button") {
      const askedBy = messages[i - 1]?.role === "assistant" ? messages[i - 1] : undefined;
      laterChoices.unshift({ text: m.content, askedWith: cardTypes(askedBy?.cards) });
      continue;
    }
    if (m.source !== "typed") return null; // an older message without this information
    return { id: m.id, blocked, laterChoices };
  }
  return null;
}

/**
 * Does this answer ask for the same choice again? Either it offers the same option (a chip or a card option), or it
 * is the same step: the same cards as the answer the student originally chose from (e.g. the concessions card,
 * whose "None of these apply" is part of the card itself).
 */
export function choiceStillOffered(choice: LaterChoice, suggestions?: string[], cards?: any[]): boolean {
  const text = choice.text.trim();
  if (!text) return false;
  if ((suggestions || []).some((s) => s.trim() === text)) return true;
  const now = cardTypes(cards);
  if (choice.askedWith.length > 0 && now.join("|") === choice.askedWith.join("|")) return true;
  try {
    return JSON.stringify(cards || []).includes(JSON.stringify(text).slice(1, -1));
  } catch {
    return false;
  }
}
