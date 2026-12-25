import { memo, useState, useMemo } from "react";
import { submitFeedback } from "../services/api";
import { RenderCard } from "./Cards";
import { deduplicateCards } from "../utils/deduplicateCards";
import { CampusLinks } from "./CampusCards";
import { surfaceCards } from "./widgetSurface";
import ApplyCta from "./application/ApplyCta";
import type { AcademicFormPayload } from "./Cards";
import MarkdownContent from "./MarkdownContent";
import { copyCleanText } from "../utils/cleanCopy";
import { renderUniIcon } from "./renderUniIcon";
import { sanitizeHelplineNumbers } from "../utils/sanitizeNumbers";
import { FEE_CARD_TYPES, WELCOME_MESSAGE_ID } from "../utils/messageActions";
import type { ReplyPreview } from "../utils/messageActions";
import "./MessageBubble.css";

export { FEE_CARD_TYPES };

function parseSuggestionChip(text: string): { icon: React.ReactNode; label: string } {
  const emojiRegex = /^(\p{Extended_Pictographic}(?:\uFE0F|\uFE0E)?|\p{Emoji_Presentation}|\p{Emoji}\uFE0F)\s*/u;
  const match = text.match(emojiRegex);
  if (match) {
    const emoji = match[1];
    const textLabel = text.slice(match[0].length).trim();
    const icon = renderUniIcon(emoji, 15, "chip-vector-icon");
    return { icon, label: textLabel || text };
  }
  if (text.includes("%") || text.includes("< 60%") || text.includes(">")) {
    return { icon: renderUniIcon("🎯", 15, "chip-vector-icon"), label: text };
  }
  return { icon: null, label: text };
}

interface Props {
  role: "user" | "assistant";
  content: string;
  sources?: any[];
  suggestions?: string[];
  /** docs/75: the label shown for each chip, in the student's language; the chip still sends its own text. */
  suggestionLabels?: Record<string, string>;
  cards?: any[];
  flow?: any;
  messageId?: string;
  conversationId?: string | null;
  sessionId?: string;
  createdAt?: string;
  isStreaming?: boolean;
  isBusy?: boolean;
  /** A later message has a newer fee estimate (details changed): this one's fee cards are marked outdated. */
  feeOutdated?: boolean;
  onSuggestionClick?: (text: string, form?: AcademicFormPayload) => void;
  /** v4.17.1 Reply: shown on saved answers; the composer then replies to this message. */
  onReply?: (messageId: string) => void;
  /** v4.17.1: this (student) message replies to an earlier one: its one-line preview, and a jump to it. */
  replyQuote?: ReplyPreview | null;
  onJumpToReply?: () => void;
  /** v4.17.1 Edit: this is the latest typed message and editing is possible now. */
  canEdit?: boolean;
  /** Why it cannot be edited even though it is the latest (e.g. it started an admissions request). */
  editBlockedReason?: string | null;
  onEditSubmit?: (messageId: string, text: string) => void;
  edited?: boolean;
  /** Application preview (src/config/applicationPreview.ts): "Preview application" under the latest fee card. */
  applyCta?: { done: boolean; onClick: () => void } | null;
  /** docs/116: an answer approved word for word. Its text is shown exactly. Only the campus tour video may follow it:
   *  no other card, no button and no rating. */
  isProtected?: boolean;
}

function MessageBubble({
  role,
  content,
  suggestions: givenSuggestions,
  suggestionLabels,
  cards: givenCards,
  flow,
  messageId,
  conversationId,
  sessionId,
  isStreaming,
  isBusy,
  feeOutdated,
  applyCta,
  onSuggestionClick,
  onReply,
  replyQuote,
  onJumpToReply,
  canEdit,
  editBlockedReason,
  onEditSubmit,
  edited,
  isProtected = false,
}: Props) {
  const suggestions = isProtected ? undefined : givenSuggestions;
  const cards = useMemo(
    () => (isProtected ? givenCards?.filter((card) => card?.type === "video_recommendations") : givenCards),
    [isProtected, givenCards],
  );
  const [copied, setCopied] = useState(false);
  const [isEditing, setIsEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [editNote, setEditNote] = useState<string | null>(null);

  const startEdit = () => {
    if (editBlockedReason) {
      setEditNote(editBlockedReason);
      return;
    }
    setEditNote(null);
    setDraft(content);
    setIsEditing(true);
  };
  const submitEdit = (e?: React.FormEvent) => {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || !messageId) return;
    setIsEditing(false);
    if (text === content.trim()) return; // nothing changed
    onEditSubmit?.(messageId, text);
  };
  const [feedback, setFeedback] = useState<"up" | "down" | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const hasPlacementCard = cards?.some(
    (c) => c.type === "placement_highlights" || (c.type === "campus_guide" && c.poster) || c.image_url === "/placements-three-years.png"
  );
  // Older conversations may contain a model-written embed command instead of a form.
  // Keep it out of the rendered reply and the Copy action. Never interpret it as a UI event.
  const obsoleteForm = role === "assistant" && /(?:<|&lt;)\s*script\b|\bwindow\.parent\.postMessage\b|\bOPEN_FORM\b/i.test(content);
  // Old conversations can contain the whole internal source header. Keep
  // user-authored text and Markdown links intact, including when copying.
  const visibleContent = role === "assistant"
    ? content.replace(/[ \t]?\[f(?:act)?(?:\.[\w]+)+[ \t]*\|[^[\]\n|]{1,80}\|\s*source:[^[\]\n]{1,450}\](?!\()/gi, "")
    : content;
  const displayContent = isProtected ? content : sanitizeHelplineNumbers(
    obsoleteForm ? "To save a mobile number, say **take my number**." : hasPlacementCard
      ? visibleContent.replace(/!\[.*?\]\(\/placements-three-years\.png\)/g, "").trim()
      : visibleContent
  );

  // the widget leaves out cards whose facts the text already gives (docs/101 Phase 4): a reply whose cards are all
  // left out has none
  // A campus tour is text-only in the widget. Its optional links still belong to the answer.
  const campusLinks = cards?.find((card) => card?.campus_links)?.campus_links;
  const shownCards = useMemo(() => surfaceCards(
    deduplicateCards(cards).filter((card) => card?.type !== "campus_links"), content || "",
  ), [cards, content]);
  const hasCards = Boolean(!isStreaming && role === "assistant" && shownCards.length > 0);
  const { mainText, followupText } = useMemo(() => {
    // A step card asks its question itself: the words that lead to it stay above it and are not repeated below.
    const asksItself = shownCards.some((c) => /^counsellor_(choice|\w+_(selection|input))$/.test(c?.type || ""));
    if (!hasCards || !displayContent || asksItself) {
      return { mainText: displayContent, followupText: null };
    }
    const trimmed = displayContent.trim();
    const paragraphs = trimmed.split(/\n\s*\n/);
    if (paragraphs.length < 2) {
      return { mainText: displayContent, followupText: null };
    }
    const lastPara = paragraphs[paragraphs.length - 1].trim();
    // Exclude markdown tables, lists, headers, blockquotes, and code fences
    if (
      lastPara.startsWith("|") ||
      lastPara.startsWith("-") ||
      lastPara.startsWith("*") ||
      lastPara.startsWith("#") ||
      lastPara.startsWith("```") ||
      lastPara.startsWith(">") ||
      /^\d+\./.test(lastPara)
    ) {
      return { mainText: displayContent, followupText: null };
    }
    // Check if last paragraph ends with '?' or starts with a typical follow-up invitation
    const isQuestion = /[?？؟]$/.test(lastPara);
    const isCallToAction = /^(would you|do you|if you|let me know|feel free|shall i|should i|can i|want me to|could i|reach out to)\b/i.test(lastPara);

    if (isQuestion || isCallToAction) {
      return {
        mainText: paragraphs.slice(0, -1).join("\n\n"),
        followupText: lastPara,
      };
    }
    return { mainText: displayContent, followupText: null };
  }, [displayContent, hasCards, shownCards]);

  const handleCopy = async () => {
    const success = await copyCleanText(displayContent);
    if (success) {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  const handleRating = async (rating: 1 | -1) => {
    const type = rating === 1 ? "up" : "down";
    if (feedback === type) return;
    setFeedback(type);

    if (messageId && conversationId && sessionId && !isSubmitting) {
      setIsSubmitting(true);
      try {
        await submitFeedback({
          session_id: sessionId,
          conversation_id: conversationId,
          message_id: messageId,
          rating,
        });
      } catch (err) {
        console.error("Failed to submit feedback:", err);
      } finally {
        setIsSubmitting(false);
      }
    }
  };

  return (
    <div className={`message-bubble-row ${role}`}>
      {role === "assistant" && (
        <div className="message-avatar-col">
          <div className="assistant-avatar-badge" title="SRU Buddy">
            <img src="/sru-logo.png" alt="SRU" className="assistant-avatar-img" />
          </div>
        </div>
      )}

      <div className="message-content-col">
        {/* Guided Flow Progress (if active) */}
        {role === "assistant" && flow && (
          <div className="flow-step-banner">
            <div className="flow-step-header">
              <span className="flow-badge">Admission Wizard</span>
              <span className="flow-step-count">
                Step {flow.step} of {flow.total_steps}
              </span>
            </div>
            <div className="flow-progress-bar">
              <div
                className="flow-progress-fill"
                style={{ width: `${(flow.step / flow.total_steps) * 100}%` }}
              />
            </div>
          </div>
        )}

        {/* v4.17.1: the earlier message this one replies to (tap to see it) */}
        {role === "user" && replyQuote && (
          <button
            type="button"
            className="msg-reply-quote"
            onClick={onJumpToReply}
            aria-label={`Reply to ${replyQuote.label}: ${replyQuote.text}. Show that message`}
          >
            <span className="msg-reply-quote-label">{replyQuote.label}</span>
            <span className="msg-reply-quote-text">{replyQuote.text}</span>
          </button>
        )}

        {/* Message Content Bubble (or the editor, while the student edits their latest message) */}
        {role === "user" && isEditing ? (
          <form className="msg-edit-form" onSubmit={submitEdit}>
            <label className="msg-edit-label" htmlFor={`msg-edit-${messageId}`}>Edit your message</label>
            <textarea
              id={`msg-edit-${messageId}`}
              className="msg-edit-input"
              value={draft}
              rows={Math.min(5, Math.max(2, Math.ceil(draft.length / 38)))}
              maxLength={2000}
              autoFocus
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault();
                  e.stopPropagation();
                  setIsEditing(false);
                }
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) submitEdit(e);
              }}
            />
            <p className="msg-edit-hint">SRU Buddy will answer your corrected message again.</p>
            <div className="msg-edit-actions">
              <button type="button" className="msg-edit-btn" onClick={() => setIsEditing(false)}>
                Cancel
              </button>
              <button
                type="submit"
                className="msg-edit-btn primary"
                disabled={!draft.trim() || draft.trim() === content.trim()}
              >
                Save
              </button>
            </div>
          </form>
        ) : (
          mainText && mainText.trim().length > 0 && (
            <div className={`message-text-bubble ${role}`}>
              <MarkdownContent content={mainText} isStreaming={isStreaming} answer={role === "assistant"} />
            </div>
          )
        )}

        {/* v4.17.1: "Edited" and the Edit action on the student's latest typed message */}
        {role === "user" && !isEditing && (edited || canEdit) && (
          <div className="msg-user-meta">
            {edited && <span className="msg-edited-tag">Edited</span>}
            {canEdit && onEditSubmit && (
              <button type="button" className="msg-user-action" onClick={startEdit} aria-label="Edit this message">
                <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  <path d="M12 20h9" />
                  <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
                </svg>
                Edit
              </button>
            )}
          </div>
        )}
        {role === "user" && editNote && (
          <div className="msg-edit-note" role="status">{editNote}</div>
        )}

        {/* Rich Interactive Cards (placed seamlessly under main response text) */}
        {hasCards && cards && (
          <div className="message-cards-container">
            {shownCards.map((card, idx) => (
              feeOutdated && FEE_CARD_TYPES.has(card?.type) ? (
                <div key={idx} className="fee-card-outdated">
                  <div className="fee-card-outdated-note" role="note">
                    Outdated estimate: your details changed. The latest estimate is further down.
                  </div>
                  <RenderCard card={card} onSelect={isBusy ? undefined : onSuggestionClick} />
                </div>
              ) : (
                <RenderCard key={idx} card={card} onSelect={isBusy ? undefined : onSuggestionClick} />
              )
            ))}
            {applyCta && !feeOutdated && cards.some((c) => FEE_CARD_TYPES.has(c?.type)) && (
              <ApplyCta done={applyCta.done} onClick={applyCta.onClick} />
            )}
          </div>
        )}

        {!isStreaming && role === "assistant" && campusLinks && <CampusLinks links={campusLinks} />}

        {/* Follow-up question / closing call-to-action (placed after the card) */}
        {!isStreaming && role === "assistant" && followupText && (
          <div className={`message-text-bubble ${role} message-followup-bubble`}>
            <MarkdownContent content={followupText} />
          </div>
        )}

        {/* Clean Suggestion Chips */}
        {!isStreaming && role === "assistant" && suggestions && suggestions.length > 0 && (
          <div className="suggestion-chips-wrapper">
            <div className="suggestion-chips-list">
              {suggestions.map((suggestion, idx) => {
                const cleanSuggestion = suggestion.replace(/Ask admissions to call me/gi, "Ask counsellor to call me");
                const shown = suggestionLabels?.[suggestion] || cleanSuggestion;
                const { icon, label } = parseSuggestionChip(shown);
                return (
                  <button
                    key={idx}
                    className="suggestion-chip"
                    disabled={Boolean(isBusy)}
                    onClick={() => {
                      if (!isBusy) onSuggestionClick?.(cleanSuggestion);
                    }}
                    type="button"
                    title={shown}
                    aria-label={shown}
                  >
                    {icon && <span className="suggestion-chip-icon">{icon}</span>}
                    {(() => {
                      // "AC 4-sharing (₹1,35,000)" is shown short ("AC 4-sharing · ₹1.35L", v4.13.0) so the options
                      // stay small pills; the button still sends the full text.
                      const m = label.match(/^(.*\S)\s\(₹\s?([\d,]+)\)$/);
                      if (!m) return <span className="suggestion-chip-text">{label}</span>;
                      const n = Number(m[2].replace(/,/g, ""));
                      const short = n >= 100000 ? `₹${(n / 100000).toFixed(2).replace(/\.?0+$/, "")}L`
                        : n >= 1000 ? `₹${Math.round(n / 1000)}K` : `₹${n}`;
                      return (
                        <span className="suggestion-chip-text">
                          {m[1]} <span className="suggestion-chip-meta">· {short}</span>
                        </span>
                      );
                    })()}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Action Buttons (Copy + Feedback) - at the very bottom of the whole response.
            Not on the fixed welcome greeting: it is not an answer, so there is nothing to copy or rate. */}
        {role === "assistant" && !isProtected && messageId !== WELCOME_MESSAGE_ID && content && content.trim().length > 0 && !isStreaming && (
          <div className="message-bottom-bar">
            <div className="minimal-action-bar">
              <button
                className="action-icon-btn"
                onClick={handleCopy}
                title={copied ? "Copied!" : "Copy message"}
                aria-label="Copy message"
                type="button"
              >
                {copied ? (
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#10b981" strokeWidth="2.5">
                    <polyline points="20 6 9 17 4 12" />
                  </svg>
                ) : (
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                    <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
                    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
                  </svg>
                )}
              </button>

              {onReply && messageId && (
                <button
                  className="action-icon-btn action-reply-btn"
                  onClick={() => onReply(messageId)}
                  title="Reply to this message"
                  aria-label="Reply to this message"
                  type="button"
                >
                  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                    <polyline points="9 17 4 12 9 7" />
                    <path d="M20 18v-2a4 4 0 0 0-4-4H4" />
                  </svg>
                  <span className="action-btn-text">Reply</span>
                </button>
              )}

              <button
                className={`action-icon-btn ${feedback === "up" ? "active" : ""}`}
                onClick={() => handleRating(1)}
                title="Good response"
                aria-label="Good response"
                type="button"
              >
                <svg width="15" height="15" viewBox="0 0 24 24" fill={feedback === "up" ? "currentColor" : "none"} stroke="currentColor" strokeWidth="2">
                  <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3" />
                </svg>
              </button>

              <button
                className={`action-icon-btn ${feedback === "down" ? "active" : ""}`}
                onClick={() => handleRating(-1)}
                title="Poor response"
                aria-label="Poor response"
                type="button"
              >
                <svg width="15" height="15" viewBox="0 0 24 24" fill={feedback === "down" ? "currentColor" : "none"} stroke="currentColor" strokeWidth="2">
                  <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h3a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-3" />
                </svg>
              </button>

              {copied && <span className="copy-feedback-label">Copied</span>}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

const areMessagePropsEqual = (previous: Props, next: Props): boolean =>
  previous.role === next.role &&
  previous.content === next.content &&
  previous.sources === next.sources &&
  previous.suggestions === next.suggestions &&
  previous.suggestionLabels === next.suggestionLabels &&
  previous.cards === next.cards &&
  previous.flow === next.flow &&
  previous.messageId === next.messageId &&
  previous.conversationId === next.conversationId &&
  previous.sessionId === next.sessionId &&
  previous.isStreaming === next.isStreaming &&
  previous.isBusy === next.isBusy &&
  previous.isProtected === next.isProtected &&
  // v4.17.1: a newer fee estimate marks this card outdated: the bubble must re-render to show it
  previous.feeOutdated === next.feeOutdated &&
  // v4.17.1: Reply / Edit state
  !!previous.onReply === !!next.onReply &&
  previous.canEdit === next.canEdit &&
  previous.editBlockedReason === next.editBlockedReason &&
  previous.edited === next.edited &&
  previous.replyQuote?.label === next.replyQuote?.label &&
  previous.replyQuote?.text === next.replyQuote?.text &&
  // application preview: the Register button appears under the latest fee card and changes once registered
  !!previous.applyCta === !!next.applyCta &&
  previous.applyCta?.done === next.applyCta?.done;

export default memo(MessageBubble, areMessagePropsEqual);
