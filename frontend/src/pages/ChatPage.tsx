import { useEngagement } from "../hooks/useEngagement";
import React, { lazy, Suspense, useState, useEffect, useRef, useCallback, useMemo } from "react";
import { useChatScroll } from "../hooks/useChatScroll";
import { ChatAdStrip } from "../components/CampusCards";
import { UNIVERSITY_CONFIG } from "../config/university";
import MessageBubble from "../components/MessageBubble";
import PageWelcome from "../components/PageWelcome";
import ChatLeadForm, { type TypedContact } from "../components/ChatLeadForm";
import { finePointer } from "../utils/finePointer";
import WelcomeBackPanel, { type WelcomeBackStatus } from "../components/WelcomeBackPanel";
import { describeGap } from "../utils/timeAgo";
import {
  admissionAnswer,
  choiceStillOffered,
  editableMessage,
  latestFeesByApplicant,
  outdatedForApplicant,
  isSavedMessage,
  replyPreviewFor,
  type LaterChoice,
  type ReplyPreview,
  WELCOME_MESSAGE_ID,
} from "../utils/messageActions";
import { CalculatorIcon, CheckIcon, CloseIcon, FileTextIcon, MessageSquareIcon, PhoneIcon, SettingsIcon, ShareIcon } from "../components/Icons";
import { getSessionId, startFreshSession } from "../hooks/useSession";
import { fetchRegistrationOptions, leaveRegistration, readRegistered, type RegistrationOptions } from "../services/registration";
import { applyServerProfile, cleanPhone, forgetStudentDetails, keepContactOnly, readStudentDetails, saveStudentDetails, syncStudentDetails } from "../utils/studentProfile";
import { deduplicateCards } from "../utils/deduplicateCards";
import { forgetDismissedOffer, isOfferDismissed } from "../utils/dismissedOffer";
import { replaceAddress } from "../utils/googleTag";
import { clearPendingSend, keepPendingSend, unansweredSend } from "../utils/pendingSend";
import { stripObsoleteFormPrompt } from "../utils/stripFormPrompt";
import type { AcademicFormPayload } from "../components/Cards";
import { WELCOME_QUICK_ACTIONS } from "../data/welcomeQuickActions";
import {
  sendMessageStream,
  fetchRecoveryContext,
  resetSessionConversation,
  getConversation,
  type ConversationRecoveryContext,
  type MessageData,
  type ChatResponse,
} from "../services/api";
import { playChime, triggerConfetti, isEligibleResponse, claimEligibilityCelebration } from "../utils/effects";
import BetaBadge from "../components/BetaBadge";
import "./ChatPage.css";
import { languageByCode, shortLanguageLabel, t as uiText, useI18n } from "../i18n";
import { useVoiceTyping } from "../hooks/useVoiceTyping";
import { VoiceTypingButton, VoiceTypingStatus } from "../components/VoiceTypingButton";
import { useLanguage } from "../hooks/useLanguage";
import {
  GlobeIcon,
  LanguageSettingsPanel,
} from "../components/LanguageForm";
import { safeLocal, safeSession } from "../utils/safeStorage";

const ScholarshipCalculatorModal = lazy(() => import("../components/ScholarshipCalculatorModal"));
const RegistrationDialog = lazy(() => import("../components/registration/RegistrationDialog"));

interface Props {
  onOpenAdmin?: () => void;
  variant?: "full" | "widget";
}

/** v4.17.1: the message the student is replying to, shown above the composer (tap it to see it, X to cancel). */
function ReplyBar({ preview, onJump, onCancel }: { preview: ReplyPreview; onJump: () => void; onCancel: () => void }) {
  return (
    <div className="sru-reply-bar" role="group" aria-label="Replying to a message">
      <button
        type="button"
        className="sru-reply-bar-body"
        onClick={onJump}
        aria-label={`Replying to ${preview.label}: ${preview.text}. Show that message`}
      >
        <span className="sru-reply-bar-label">Replying to {preview.label}</span>
        <span className="sru-reply-bar-text">{preview.text}</span>
      </button>
      <button type="button" className="sru-reply-bar-close" onClick={onCancel} aria-label="Cancel reply">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" aria-hidden="true">
          <line x1="18" y1="6" x2="6" y2="18" />
          <line x1="6" y1="6" x2="18" y2="18" />
        </svg>
      </button>
    </div>
  );
}

const EDIT_BLOCKED_AFTER_ACTION =
  "This message sent a request to the admissions team, so it can't be edited. Please send a new message instead.";

// A saved ID can arrive while the question is moving. Keep its DOM node and animation intact.
type ChatMessage = MessageData & { renderKey?: string };

type MessageAction = {
  contactAction?: "name_saved" | "name_skipped" | "phone_saved" | "phone_skipped";
  /** the saved message this one replies to */
  replyTo?: string;
  /** the latest typed message this one replaces (Edit) */
  editOf?: string;
  /** the user message already on screen for a held question (contact form first) */
  shownUserMsgId?: string;
  /** the chat as it was before an edit: put back if the server refuses the edit */
  restoreOnRefusal?: MessageData[];
  /** the key of this send: the same one each time it is tried again (docs/116) */
  turnKey?: string;
};

/** A message that got no answer: Retry sends exactly this again, with the same key. */
type FailedSend = {
  text: string;
  form?: AcademicFormPayload;
  source: "typed" | "button";
  action: MessageAction;
  /** the part of the answer that arrived before it was cut off */
  partialId?: string;
};

function postToParentWidget(type: string) {
  try {
    // Only when embedded. Signals carry no user data, so the parent's origin need not be known.
    if (window.parent && window.parent !== window) {
      const host = new URLSearchParams(window.location.search).get("host_page") || document.referrer;
      if (host) window.parent.postMessage({ type }, new URL(host).origin);
    }
  } catch {
    /* not embedded */
  }
}

/** Tell the page that embeds the widget to close it (public/widget.js listens for this). */
function closeWidget() {
  postToParentWidget("sru-buddy:close");
}

// Quick-action tiles (with an incentive badge each) shown under the welcome text instead of plain chips.
const WELCOME_QUICK_ACTIONS_CARD = {
  type: "welcome_actions",
  heading: "⚡ Quick start",
  items: WELCOME_QUICK_ACTIONS,
  live: true, // the tiles set in Admin -> Agent -> Quick Start tiles (these are the fallback)
};

function getInitialWelcomeMessage(seed: string = ""): MessageData {
  return {
    id: WELCOME_MESSAGE_ID,
    role: "assistant",
    content: uiText("welcome.text"),
    created_at: new Date().toISOString(),
    cards: [{ ...WELCOME_QUICK_ACTIONS_CARD, resetKey: seed || "init" }],
  };
}

/** Icons used only by the full-page layout. */
const NewChatIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 20h9" />
    <path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z" />
  </svg>
);
const MenuIcon = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
    <line x1="4" y1="7" x2="20" y2="7" />
    <line x1="4" y1="12" x2="20" y2="12" />
    <line x1="4" y1="17" x2="14" y2="17" />
  </svg>
);
const ExternalLinkIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
    <polyline points="15 3 21 3 21 9" />
    <line x1="10" y1="14" x2="21" y2="3" />
  </svg>
);

const MESSAGE_RENDER_WINDOW = 60;
// Minutes without a message after which a returning student is asked "continue or start new". The server
// sends the value with /recovery-context (RECOVERY_RESUME_AFTER_MINUTES); this is only the fallback.
const DEFAULT_RESUME_AFTER_MINUTES = 30;
// Conversations the student chose NOT to continue ("Start a new chat"): never offered or restored again.
const DISMISSED_KEY = "sru_recovery_dismissed";

function readDismissed(): string[] {
  try {
    const list = JSON.parse(safeLocal.getItem(DISMISSED_KEY) || "[]");
    return Array.isArray(list) ? list.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

function markDismissed(conversationId?: string | null) {
  if (!conversationId) return;
  try {
    const list = readDismissed().filter((id) => id !== conversationId);
    list.push(conversationId);
    safeLocal.setItem(DISMISSED_KEY, JSON.stringify(list.slice(-20)));
  } catch {
    /* private mode: the choice still applies to this page */
  }
}

type RecoveryOffer = {
  ctx: ConversationRecoveryContext;
  mode: "returning" | "idle";
  status: WelcomeBackStatus;
  error?: string | null;
  canContinue?: boolean;
};

export default function ChatPage({ onOpenAdmin, variant = "full" }: Props) {
  const isWidget = variant === "widget";
  useEngagement(isWidget);
  // The session ID is state: "Start afresh" replaces it, so everything the server keeps per session
  // (profile, marks, programme, pending steps, conversation state) starts empty.
  const [sessionId, setSessionId] = useState<string>(() => getSessionId());
  // Bumped whenever the conversation on screen is replaced (new chat, restore). A reply or restore that
  // belongs to an earlier generation is dropped instead of landing in the new conversation.
  const [error, setError] = useState<string | null>(null);
  const [deepLink] = useState(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get("chat") || params.get("cid") || params.get("chat_id");
  });
  const [isRestoringConv, setIsRestoringConv] = useState(Boolean(deepLink));
  const chatGenRef = useRef(0);
  // Read by callbacks created before a re-render (e.g. a question sent right after "Start a new chat").
  const sessionIdRef = useRef(sessionId);

  // Full page (srubuddy.in): the side menu, opened from the top bar on phones and small tablets
  const [isNavOpen, setIsNavOpen] = useState(false);
  const navCloseRef = useRef<HTMLButtonElement | null>(null);
  const navMenuBtnRef = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    if (!isNavOpen) return;
    // Wait for the drawer to become visible and the chat behind it to become inert.
    const focusFrame = requestAnimationFrame(() => navCloseRef.current?.focus({ preventScroll: true }));
    const desktop = window.matchMedia("(min-width: 900px)");
    const closeOnDesktop = () => { if (desktop.matches) setIsNavOpen(false); };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") dismissNav();
    };
    window.addEventListener("keydown", onKey);
    desktop.addEventListener("change", closeOnDesktop);
    return () => {
      cancelAnimationFrame(focusFrame);
      window.removeEventListener("keydown", onKey);
      desktop.removeEventListener("change", closeOnDesktop);
    };
  }, [isNavOpen]);
  // Closing the drawer without choosing anything (Escape, the close button, the scrim) returns focus to the menu button.
  function dismissNav() {
    setIsNavOpen(false);
    requestAnimationFrame(() => navMenuBtnRef.current?.focus({ preventScroll: true }));
  }

  // Queries
  const [widgetInput, setWidgetInput] = useState("");
  const widgetTextareaRef = useRef<HTMLTextAreaElement | null>(null);
  const portalTextareaRef = useRef<HTMLTextAreaElement | null>(null);

  const adjustTextareaHeight = (el: HTMLTextAreaElement | null) => {
    if (!el) return;
    el.style.height = "34px";
    const scrollH = el.scrollHeight;
    const targetHeight = Math.min(Math.max(scrollH, 34), 136);
    el.style.height = `${targetHeight}px`;
  };

  useEffect(() => {
    adjustTextareaHeight(widgetTextareaRef.current);
    adjustTextareaHeight(portalTextareaRef.current);
  }, [widgetInput]);

  // Chat message state
  const [messages, setMessages] = useState<ChatMessage[]>(() => [getInitialWelcomeMessage(sessionId)]);
  const [showInlineLeadForm, setShowInlineLeadForm] = useState<boolean>(false);
  const [leadFormReason, setLeadFormReason] = useState<string | null>(null);
  // A contact request pauses one question. The name question pauses the chat until it is answered.
  const [namePrompt, setNamePrompt] = useState<string | null>(null);
  const [contactMissing, setContactMissing] = useState<string[]>([]);      // what the server still needs for a fee answer
  const [phoneSaved, setPhoneSaved] = useState(false);
  const detailsFormOpen = showInlineLeadForm && leadFormReason !== "introduction";
  const nameStepOpen = showInlineLeadForm && leadFormReason === "introduction";
  const [failedSend, setFailedSend] = useState<FailedSend | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [pendingQuestion, setPendingQuestion] = useState<string | null>(null);
  const pendingQuestionRef = useRef<string | null>(null);
  const [visibleMessageCount, setVisibleMessageCount] = useState(MESSAGE_RENDER_WINDOW);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const activeConvIdRef = useRef<string | null>(activeConvId);
  // Adaptive Language Intelligence (docs/75): settings, the first-visit form and the UI language
  const { t } = useI18n();
  const lang = useLanguage(sessionId, activeConvId);
  const langLabel = shortLanguageLabel(lang.turn?.language || lang.prefs.preferred_language,
    lang.turn?.script || lang.prefs.preferred_script);
  const langLongLabel = (() => {
    const info = languageByCode(lang.turn?.language || lang.prefs.preferred_language);
    if (!info) return null;
    const script = lang.turn?.script || lang.prefs.preferred_script;
    return info.code === "en" ? info.name : `${info.name} (${script && script !== "Latn" ? info.native : "Roman"})`;
  })();
  const [copiedChatLink, setCopiedChatLink] = useState(false);

  useEffect(() => {
    activeConvIdRef.current = activeConvId;
    if (activeConvId) {
      safeSession.setItem("sru_active_conv_id", activeConvId);
      try {
        const url = new URL(window.location.href);
        if (url.searchParams.get("chat") !== activeConvId) {
          url.searchParams.set("chat", activeConvId);
          replaceAddress(url);
        }
      } catch {}
    }
  }, [activeConvId]);

  const restoreLastForm = React.useEffectEvent(restoreContact);

  // Deep linking: Load conversation if ?chat=<id> or ?cid=<id> is in URL on mount
  useEffect(() => {
    try {
      const params = new URLSearchParams(window.location.search);
      const urlConvId = deepLink;
      // Staff view: the admin key comes only from this tab's admin sign-in (sessionStorage), never from
      // the URL. A key left in an old link is removed from the address bar and not used.
      if (params.has("admin_key")) {
        try {
          const url = new URL(window.location.href);
          url.searchParams.delete("admin_key");
          replaceAddress(url);
        } catch {}
      }
      let adminKeyParam = "";
      try {
        adminKeyParam = safeSession.getItem("university_ai_admin_key") || "";
      } catch {}
      if (urlConvId && urlConvId !== activeConvIdRef.current && chatGenRef.current === 0) {
        let active = true;
        const generation = chatGenRef.current;
        getConversation(urlConvId, sessionId, adminKeyParam || undefined)
          .then((conv) => {
            if (active && generation === chatGenRef.current && conv?.messages?.length) {
              setMessages(conv.messages);
              setActiveConvId(urlConvId);
              activeConvIdRef.current = urlConvId;
              if (!adminKeyParam) restoreLastForm(conv.messages);
            }
          })
          .catch((err) => {
            console.warn("Could not load deep-linked conversation:", err);
          })
          .finally(() => {
            if (active) setIsRestoringConv(false);
          });
        return () => { active = false; };
      }
    } catch {}
  }, [sessionId, deepLink]);

  const handleCopyShareLink = () => {
    if (!activeConvId) return;
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("chat", activeConvId);
      navigator.clipboard.writeText(url.toString());
      setCopiedChatLink(true);
      setTimeout(() => setCopiedChatLink(false), 2200);
    } catch {}
  };

  // The server holds the next academic step or the original fee question. Never replay a tile as a new turn.
  const submitContact = (reason: string | null, saved: boolean) => {
    const intro = reason === "introduction";
    const contactAction = intro ? "name_saved" : saved ? "phone_saved" : "phone_skipped";
    const label = intro ? "Name saved" : reason === "scholarship" ? "View my scholarship" : "View fee details";
    void executeSendMessage(saved ? label : "Not now", true, undefined, "button", { contactAction });
  };
  const handleLeadFormSkip = () => {
    setShowInlineLeadForm(false);
    setLeadFormReason(null);
    pendingQuestionRef.current = null;
    setPendingQuestion(null);
    pendingActionRef.current = {};
    const fallback = t("chat.form_dismissed");
    setMessages((prev) => {
      if (!prev.length) return prev;
      const last = prev[prev.length - 1];
      if (last.role !== "assistant") return prev;
      const cleaned = stripObsoleteFormPrompt(last.content || "", fallback);
      if (cleaned === last.content) return prev;
      return [...prev.slice(0, -1), { ...last, content: cleaned }];
    });
    if (leadFormReason === "fee" || leadFormReason === "scholarship") submitContact(leadFormReason, false);
  };

  const handleLeadFormComplete = () => {
    setShowInlineLeadForm(false);
    setLeadFormReason(null);
    setError(null);
    if (leadFormReason === "profile_phone") {
      setPhoneSaved(true);
      return;
    }
    const q = pendingQuestionRef.current || pendingQuestion;
    // Clear immediately so that it can never be submitted more than once
    pendingQuestionRef.current = null;
    setPendingQuestion(null);
    if (leadFormReason === "fee" || leadFormReason === "scholarship" || (leadFormReason === "introduction" && !q)) {
      submitContact(leadFormReason, true);
      return;
    }
    if (q) {
      const action = pendingActionRef.current;
      pendingActionRef.current = {};
      executeSendMessage(q, true, undefined, pendingSourceRef.current, action);
    }
  };

  const [typedContact, setTypedContact] = useState<TypedContact>();   // on this page only, never stored
  if (!showInlineLeadForm && typedContact) setTypedContact(undefined);
  const contactPrompt = showInlineLeadForm ? (
    <ChatLeadForm key={`${leadFormReason || "contact"}:${contactMissing.join()}`} onComplete={handleLeadFormComplete} pendingQuestion={pendingQuestion}
      mode={leadFormReason === "introduction" ? "name" : "contact"} prompt={namePrompt}
      reason={leadFormReason} missing={contactMissing} onSkip={nameStepOpen ? undefined : handleLeadFormSkip}
      onSentence={nameStepOpen ? text => void executeSendMessage(text) : undefined} busy={isLoading} typed={typedContact} onTyped={setTypedContact} />
  ) : phoneSaved ? (
    <div className="chat-lead-form" role="status">Mobile number saved.</div>
  ) : null;

  const [activeToolStatus, setActiveToolStatus] = useState<string | null>(null);
  const [streamingMsgId, setStreamingMsgId] = useState<string | null>(null);

  // Modals
  const [isCalculatorOpen, setIsCalculatorOpen] = useState(false);

  const { messagesAreaRef, handleBodyScroll, showJumpToLatest, scrollToLatest, beginTurn,
    hasSentTurn, resetScroll, stopMotion } = useChatScroll(true);
  const cancelStreamRef = useRef<(() => void) | null>(null);

  // Conversation memory: the "continue or start new" offer for a returning student (see docs/32)
  const [recovery, setRecovery] = useState<RecoveryOffer | null>(null);
  const recoveryRef = useRef<RecoveryOffer | null>(null);
  // v4.15.0: the previous conversation found on opening is HELD here, not shown. The choice appears only after
  // the student sends their first message (no pop-up on load; nothing restored behind their back).
  const heldOfferRef = useRef<ConversationRecoveryContext | null>(null);
  const [pendingRecoveryQuery, setPendingRecoveryQuery] = useState<string | null>(null);
  const pendingRecoveryQueryRef = useRef<string | null>(null);
  // Where a held message came from ("typed" or a "button" tap): kept so that, once the welcome-back choice or the
  // contact details are done, it is sent exactly as the student sent it (v4.17.1).
  const pendingSourceRef = useRef<"typed" | "button">("typed");
  // v4.17.1: a held question's reply target and the id of its message already on screen (contact form first)
  const pendingActionRef = useRef<MessageAction>({});
  // docs/85: the question already sent again once after this browser re-saved its contact details (never twice)
  const contactResentRef = useRef<string | null>(null);
  const [replyTarget, setReplyTarget] = useState<{ id: string; preview: ReplyPreview } | null>(null);
  const [highlightMsgId, setHighlightMsgId] = useState<string | null>(null);
  // v4.17.1: after an edit, the button choices the student made after the edited message, replayed in order while
  // each new answer still offers them (so a corrected mark recalculates the estimate without asking again)
  const replayRef = useRef<LaterChoice[]>([]);
  const [isReplaying, setIsReplaying] = useState(false);
  const resumeAfterMinutesRef = useRef<number>(DEFAULT_RESUME_AFTER_MINUTES);
  const restoringRef = useRef(false);
  // Where a restored conversation continues: a quiet divider after its last saved message.
  const [resumeDivider, setResumeDivider] = useState<{ afterId: string; text: string } | null>(null);
  useEffect(() => { recoveryRef.current = recovery; }, [recovery]);

  const isLoadingRef = useRef(isLoading);
  const inFlightSendRef = useRef(false);
  // v4.19.3 audit: the send that currently owns the in-flight lock. Only that send may release it, so a send
  // cancelled by New chat that wakes up late can't unlock a newer send (which would allow a double send).
  const sendOwnerRef = useRef<object | null>(null);
  const lastButtonTapRef = useRef<{ text: string; at: number } | null>(null);
  const isReplayingRef = useRef(false);
  const widgetInputRef = useRef(widgetInput);

  useEffect(() => { isLoadingRef.current = isLoading; }, [isLoading]);
  useEffect(() => { isReplayingRef.current = isReplaying; }, [isReplaying]);
  useEffect(() => { widgetInputRef.current = widgetInput; }, [widgetInput]);

  // The message box is off while Buddy answers, which drops the focus. It is given back when the reply is there.
  const refocusRef = useRef(false);
  useEffect(() => {
    if (isLoading || !refocusRef.current) return;
    refocusRef.current = false;
    if (detailsFormOpen || (document.activeElement && document.activeElement !== document.body)) return;
    (widgetTextareaRef.current || portalTextareaRef.current)?.focus({ preventScroll: true });
  }, [isLoading, detailsFormOpen]);

  // The page was reloaded (or closed by mistake) while Buddy was answering: the question is shown again with Retry.
  const showUnanswered = React.useEffectEvent(() => {
    const lost = inFlightSendRef.current ? null : unansweredSend(messages, sessionIdRef.current, safeSession);
    if (!lost) return;
    const shownUserMsgId = `unanswered-${lost.key}`;
    setMessages((prev) => prev.some((m) => m.id === shownUserMsgId) ? prev : [...prev, {
      id: shownUserMsgId, role: "user", content: lost.text, created_at: new Date(lost.at).toISOString(),
      reply_to: lost.replyTo || null }]);
    setError(uiText("chat.unanswered"));
    setFailedSend({ text: lost.text, source: lost.source,
      action: { replyTo: lost.replyTo, turnKey: lost.key, shownUserMsgId } });
  });
  useEffect(() => {
    if (!isRestoringConv) showUnanswered();
  }, [isRestoringConv]);

  // Voice typing (Dec 2026, src/utils/voiceTyping.ts): adds what the student says after the text already in the
  // box, shows the words while they speak, stops on a tap or when they stop talking, in their chat language.
  const voice = useVoiceTyping({
    getText: () => widgetInputRef.current,
    setText: (value) => {
      widgetInputRef.current = value;
      setWidgetInput(value);
    },
    languageCode: lang.turn?.language || lang.prefs.preferred_language,
    onEnd: () => {
      // put the cursor at the end on computers; on phones that would pop the keyboard over the chat
      if (!window.matchMedia?.("(pointer: fine)").matches) return;
      const box = widgetTextareaRef.current || portalTextareaRef.current;
      if (!box) return;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    },
  });
  const listening = voice.listening;

  const recordUserActivity = () => {
    try {
      safeLocal.setItem("sru_last_active_time", Date.now().toString());
    } catch {}
  };

  /**
   * Load a saved conversation into the chat. Used for "Continue conversation" and for the quiet restore
   * after a refresh or a short break. Returns false when it could not be loaded (the caller decides what
   * to show). Only one restore runs at a time.
   */
  const restoreConversation = async (
    conversationId: string,
    opts: { silent?: boolean; lastActiveText?: string } = {}
  ): Promise<"ok" | "missing" | "failed"> => {
    if (restoringRef.current) return "failed";
    restoringRef.current = true;
    setIsRestoringConv(true);
    const gen = chatGenRef.current;
    try {
      const conv = await getConversation(conversationId, sessionId);
      if (gen !== chatGenRef.current) return "failed"; // the student started a new chat meanwhile
      if (!conv || !conv.messages || conv.messages.length === 0) return "missing";
      chatGenRef.current += 1;
      setMessages(conv.messages);
      setVisibleMessageCount(MESSAGE_RENDER_WINDOW);
      setActiveConvId(conversationId);
      activeConvIdRef.current = conversationId;
      restoreContact(conv.messages);
      const lastId = conv.messages[conv.messages.length - 1]?.id;
      setResumeDivider(
        !opts.silent && lastId && opts.lastActiveText
          ? { afterId: lastId, text: `Continued · last message ${opts.lastActiveText}` }
          : null
      );
      resetScroll();
      scrollToLatest();
      return "ok";
    } catch (err) {
      const msg = err instanceof Error ? err.message : "";
      return /not found/i.test(msg) ? "missing" : "failed";
    } finally {
      restoringRef.current = false;
      setIsRestoringConv(false);
    }
  };

  // Returning student: on opening SRU Buddy, find their latest conversation.
  //  * opened from a chat link / after a refresh (?chat=<id>): that conversation is loaded (deep-link effect);
  //  * last message less than RECOVERY_RESUME_AFTER_MINUTES ago: it simply continues (no question);
  //  * longer ago: the welcome-back choice is shown; nothing starts or restores until the student chooses;
  //  * a conversation the student chose not to continue is never offered again.
  useEffect(() => {
    let cancelled = false;
    let deepLinked = false;
    try {
      const params = new URLSearchParams(window.location.search);
      deepLinked = Boolean(params.get("chat") || params.get("cid") || params.get("chat_id"));
    } catch {}
    recordUserActivity();
    heldOfferRef.current = null;
    if (deepLinked) return;
    let tabConv = "";
    try {
      tabConv = safeSession.getItem("sru_active_conv_id") || "";
    } catch {}
    fetchRecoveryContext(sessionId)
      .then(async (ctx) => {
        if (cancelled || !ctx?.has_resumable_conversation || !ctx.conversation_id) return;
        resumeAfterMinutesRef.current = ctx.resume_after_minutes || DEFAULT_RESUME_AFTER_MINUTES;
        if (readDismissed().includes(ctx.conversation_id)) return;
        if (activeConvIdRef.current || isLoadingRef.current) return; // a conversation already started here
        if (tabConv && tabConv === ctx.conversation_id) {
          // The same tab was refreshed in the middle of this conversation: simply carry on.
          await restoreConversation(ctx.conversation_id, { silent: true });
        } else {
          heldOfferRef.current = ctx; // asked after the student's first message
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  // A tab left open: when the student comes back after the same break, offer the same choice at the end of
  // the conversation (never while they are typing, waiting for an answer, or already choosing).
  useEffect(() => {
    // v4.15.0: a tab left open is never interrupted with a "continue or start new?" question; the student simply
    // carries on (a greeting in an ongoing conversation does not reset it either).
    const IDLE_PROMPT_ENABLED = false;
    const checkInactivity = () => {
      if (!IDLE_PROMPT_ENABLED) return;
      if (document.visibilityState !== "visible") return;
      if (isLoadingRef.current || widgetInputRef.current) return;
      if (recoveryRef.current || !activeConvIdRef.current) return;
      const lastActiveStr = safeLocal.getItem("sru_last_active_time");
      const lastActive = lastActiveStr ? parseInt(lastActiveStr, 10) : 0;
      const thresholdMs = resumeAfterMinutesRef.current * 60 * 1000;
      if (lastActive > 0 && Date.now() - lastActive >= thresholdMs) {
        recordUserActivity(); // offered once per return
        setRecovery({
          ctx: {
            has_resumable_conversation: true,
            conversation_id: activeConvIdRef.current,
            student_name: readStudentDetails()?.name || null,
            last_active_at: new Date(lastActive).toISOString(),
            assessment_status: "none",
          },
          mode: "idle",
          status: "idle",
        });
        scrollToLatest("smooth");
      }
    };

    document.addEventListener("visibilitychange", checkInactivity);
    window.addEventListener("focus", checkInactivity);
    return () => {
      document.removeEventListener("visibilitychange", checkInactivity);
      window.removeEventListener("focus", checkInactivity);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  const takePendingRecoveryQuery = (): string | null => {
    const pending = pendingRecoveryQueryRef.current || pendingRecoveryQuery;
    pendingRecoveryQueryRef.current = null;
    setPendingRecoveryQuery(null);
    return pending;
  };

  const handleContinueConversation = async () => {
    const offer = recoveryRef.current;
    if (!offer) return;
    recordUserActivity();
    if (offer.mode === "idle") {
      // The conversation is already on screen: just carry on.
      setRecovery(null);
      return;
    }
    const conversationId = offer.ctx.conversation_id;
    if (!conversationId) {
      setRecovery(null);
      return;
    }
    setRecovery({ ...offer, status: "restoring", error: null });
    const result = await restoreConversation(conversationId, {
      lastActiveText: describeGap(offer.ctx.inactive_minutes, offer.ctx.last_active_at),
    });
    if (result !== "ok") {
      setRecovery({
        ...offer,
        status: "error",
        canContinue: result !== "missing",
        error:
          result === "missing"
            ? "That conversation is no longer available. Start a new chat and I'll help you from here."
            : "I couldn't reach SRU Buddy to restore your conversation. Check your connection and try again.",
      });
      return;
    }
    setRecovery(null);
    const pending = takePendingRecoveryQuery();
    // A plain greeting ("hi") was only the way back in: the restored conversation is the answer to it.
    if (pending && !/^\s*(?:hi+|hello+|hey+|hai|hii+|good\s+(?:morning|afternoon|evening)|namaste|namaskaram|hlo|helo)\b[\s!.,]*$/i.test(pending)) {
      const pendingSource = pendingSourceRef.current;
      setTimeout(() => {
        executeSendMessage(pending, false, undefined, pendingSource);
      }, 60);
    }
  };

  /**
   * "Start afresh": a genuinely new conversation in a new session.
   *  * a new session ID, so the server has no messages, name, programme, marks, eligibility, pending steps
   *    or confirmations for it, and cannot bring any back;
   *  * the reply still streaming for the old chat is cancelled, and any late reply or restore is dropped;
   *  * the old conversation is not deleted: it stays saved (and can be opened from its link);
   *  * this browser keeps only the name and number used by the contact form; they are not given to the
   *    new conversation ("Not {name}?" forgets those too).
   * Used by the welcome-back choice and by the "New chat" button in the header. It works offline.
   */
  const startNewConversation = async (opts: { forgetIdentity?: boolean } = {}): Promise<boolean> => {
    const offer = recoveryRef.current;
    const previousSession = sessionId;
    const previousId = activeConvIdRef.current || offer?.ctx.conversation_id || null;
    const nameStillDue = nameStepOpen;
    if (offer) setRecovery({ ...offer, status: "starting", error: null });
    handleResetChat(); // cancels the stream and bumps the generation first
    if (nameStillDue) {      // a new chat is no way around the name question
      setLeadFormReason("introduction");
      setShowInlineLeadForm(true);
    }
    if (opts.forgetIdentity) {
      try {
        await forgetStudentDetails(previousSession);
      } catch {}
    } else {
      keepContactOnly();
    }
    // File the old conversation's details with it on the server (best effort; nothing depends on it).
    if (previousId) void resetSessionConversation(previousSession, previousId);
    markDismissed(previousId);
    if (offer?.ctx.conversation_id) markDismissed(offer.ctx.conversation_id);
    heldOfferRef.current = null;
    leaveRegistration(Boolean(opts.forgetIdentity));
    setRegistered(readRegistered());
    setIsRegistering(false);
    const freshId = startFreshSession();
    sessionIdRef.current = freshId;
    setSessionId(freshId);
    setIsRestoringConv(false);
    setRecovery(null);
    setResumeDivider(null);
    recordUserActivity();
    return true;
  };

  const handleStartNewConversation = async (opts: { forgetIdentity?: boolean } = {}) => {
    const started = await startNewConversation(opts);
    if (!started) return;
    const pending = takePendingRecoveryQuery();
    if (pending) {
      const pendingSource = pendingSourceRef.current;
      setTimeout(() => {
        handleSendMessage(pending, undefined, pendingSource);
      }, 60);
    }
  };

  const handleNewChatClick = () => {
    if (isLoading && cancelStreamRef.current) {
      cancelStreamRef.current();
      cancelStreamRef.current = null;
    }
    void startNewConversation();
  };

  // Real-time connection status: setting_up -> connected -> thinking
  const [connStatus, setConnStatus] = useState<"setting_up" | "connected">("setting_up");

  // Auto-sync profile on mount and set connection status
  useEffect(() => {
    let isMounted = true;
    syncStudentDetails(sessionId)
      .then(() => {
        if (isMounted) setConnStatus("connected");
      })
      .catch(() => {
        if (isMounted) setConnStatus("connected");
      });
    return () => {
      isMounted = false;
    };
  }, [sessionId]);

  // Older embeds may still post a registration event. Only respond to readiness checks.
  useEffect(() => {
    const handleWidgetMessage = (e: MessageEvent) => {
      if (window.parent === window || e.source !== window.parent) return;
      if (e.data?.type === "sru-buddy:ping") {
        postToParentWidget("sru-buddy:ready");
      }
    };
    window.addEventListener("message", handleWidgetMessage);
    postToParentWidget("sru-buddy:ready");
    return () => window.removeEventListener("message", handleWidgetMessage);
  }, []);

  // Close topmost modal or the embedded widget on Escape while focus is inside the iframe
  useEffect(() => {
    if (!isWidget || window.parent === window) return;
    const handleEscape = (e: KeyboardEvent) => {
      // Native modal dialogs handle Escape themselves before the host widget should close.
      if (e.key !== "Escape" || e.defaultPrevented || document.querySelector("dialog:modal")) return;
      if (isCalculatorOpen) {
        setIsCalculatorOpen(false);
        return;
      }
      closeWidget();
    };
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, [isWidget, isCalculatorOpen]);

  // Phone keyboard open (the input has focus on a touch screen): the footer gets compact, and the page that
  // embeds the widget is told so it can fit the panel to the space above the keyboard (public/widget.js).
  const [isTypingOnPhone, setIsTypingOnPhone] = useState(false);
  const typingBlurTimerRef = useRef<number | null>(null);
  const handleInputFocus = () => {
    let touch = false;
    try {
      touch = window.matchMedia("(pointer: coarse)").matches;
    } catch {}
    if (!touch) return;
    if (typingBlurTimerRef.current !== null) window.clearTimeout(typingBlurTimerRef.current);
    typingBlurTimerRef.current = null;
    setIsTypingOnPhone(true);
    postToParentWidget("sru-buddy:keyboard");
  };
  const handleInputBlur = () => {
    if (typingBlurTimerRef.current !== null) window.clearTimeout(typingBlurTimerRef.current);
    // a short wait: tapping Send blurs the input for a moment, and the footer should not jump
    typingBlurTimerRef.current = window.setTimeout(() => {
      typingBlurTimerRef.current = null;
      setIsTypingOnPhone(false);
      postToParentWidget("sru-buddy:keyboard");
    }, 200);
  };
  useEffect(
    () => () => {
      if (typingBlurTimerRef.current !== null) window.clearTimeout(typingBlurTimerRef.current);
    },
    []
  );

  // Dynamically bind to visualViewport for mobile virtual keyboards to prevent blank screen & panning
  useEffect(() => {
    const vv = window.visualViewport;
    if (!vv) return;

    const handleViewportChange = () => {
      const height = Math.round(vv.height);
      document.documentElement.style.setProperty("--visual-viewport-height", `${height}px`);
      // Keep document at 0, 0 so mobile browser doesn't scroll the fixed page upwards
      if (window.scrollY > 0) {
        window.scrollTo(0, 0);
      }
    };

    handleViewportChange();
    vv.addEventListener("resize", handleViewportChange);
    vv.addEventListener("scroll", handleViewportChange);
    return () => {
      vv.removeEventListener("resize", handleViewportChange);
      vv.removeEventListener("scroll", handleViewportChange);
    };
  }, []);

  const currentStatus = isRestoringConv
    ? { text: "Restoring conversation...", type: "setting_up" }
    : isLoading
    ? { text: activeToolStatus || t("chat.thinking"), type: "thinking" }
    : connStatus === "setting_up"
      ? { text: "Setting up...", type: "setting_up" }
      : error
        ? { text: t("chat.failed"), type: "setting_up" }
        : { text: "Connected", type: "connected" };
  // While a returning student chooses, the welcome-back panel is the greeting (no second, generic welcome
  // above it pushing the choice below the fold).
  const shownMessages = messages;
  const visibleMessages = shownMessages.length > visibleMessageCount
    ? shownMessages.slice(-visibleMessageCount)
    : shownMessages;

  const latestFees = useMemo(() => latestFeesByApplicant(messages), [messages]);

  // Register with SR University (docs/126): a button under the newest answer that leads to admission.
  const [registration, setRegistration] = useState<RegistrationOptions | null>(null);
  const [registered, setRegistered] = useState(readRegistered);
  const [isRegistering, setIsRegistering] = useState(false);
  const admission = useMemo(() => admissionAnswer(messages), [messages]);
  useEffect(() => {
    void fetchRegistrationOptions().then(setRegistration);
  }, []);
  const registrationDialog = registration && isRegistering && (
    <RegistrationDialog
      options={registration}
      program={admission?.program}
      forSelf={admission?.forSelf ?? true}
      sessionId={sessionId}
      conversationId={activeConvId}
      onRegistered={() => setRegistered(readRegistered())}
      onClose={() => setIsRegistering(false)}
    />
  );

  async function handleSendMessage(
    text: string,
    form?: AcademicFormPayload,
    source: "typed" | "button" = "typed",
    action: MessageAction = {}
  ) {
    const trimmed = text.trim();
    if (!trimmed) return;
    if (inFlightSendRef.current || isLoadingRef.current || isRestoringConv) return;
    if (nameStepOpen) {
      document.querySelector<HTMLInputElement>(".chat-lead-name input")?.focus();
      return;
    }
    if (source === "button") {
      const now = Date.now();
      const prevTap = lastButtonTapRef.current;
      if (prevTap && prevTap.text === trimmed && now - prevTap.at < 450) {
        return;
      }
      lastButtonTapRef.current = { text: trimmed, at: now };
    }

    recordUserActivity();
    // the student acts themselves: no more replay of earlier choices after an edit
    replayRef.current = [];
    setIsReplaying(false);

    // An explicit fresh start uses the same session boundary as the New Chat button.
    if (source === "typed" && !form && !action.editOf && !action.replyTo &&
        /^(?:no[, ]+)?(?:please )?(?:start (?:the )?(?:chat|convo|conversation) (?:new|afresh|again)|start (?:a )?new (?:chat|conversation)|start (?:fresh|afresh)|new chat)[.! ]*$/i.test(trimmed)) {
      void handleStartNewConversation();
      return;
    }

    // The first message of a visit, with an earlier conversation on file: ask now, after this message, whether to
    // continue it or start fresh (the message is answered once the student chooses).
    const held = heldOfferRef.current;
    if (held && !activeConvIdRef.current && !recoveryRef.current) {
      heldOfferRef.current = null;
      if (held.conversation_id && !readDismissed().includes(held.conversation_id)) {
        const firstOffer: RecoveryOffer = { ctx: held, mode: "returning", status: "idle" };
        recoveryRef.current = firstOffer;
        setRecovery(firstOffer);
        setPendingRecoveryQuery(trimmed);
        pendingRecoveryQueryRef.current = trimmed;
        pendingSourceRef.current = source;
        const userMsgId = crypto.randomUUID();
        setMessages((prev) => [
          ...prev.filter((m) => !m.id.startsWith("pending-recovery-")),
          { id: `pending-recovery-${userMsgId}`, role: "user", content: trimmed, created_at: new Date().toISOString() },
        ]);
        beginTurn(userMsgId);
        return;
      }
    }

    // While the welcome-back choice is open, typed answers to it choose too ("continue", "start fresh").
    const offer = recoveryRef.current;
    if (offer && offer.status !== "restoring" && offer.status !== "starting") {
      if (/^\s*(?:[▶\s]*(?:continue|resume|pick\s*up)(?:\s+(?:previous|prior|my|the|this))?\s*(?:conversation|chat)?)\s*$/i.test(trimmed)) {
        void handleContinueConversation();
        return;
      }
      if (/^\s*(?:[↺\s]*(?:start\s*(?:fresh|new|a\s+new\s+chat)|new\s*(?:chat|conversation)|restart(?:\s*fresh)?|refresh(?:\s*chat)?))\s*$/i.test(trimmed)) {
        void handleStartNewConversation();
        return;
      }
      if (offer.mode === "returning") {
        // A question typed before choosing: shown now, answered once the student chooses, in the
        // conversation they choose. Nothing is sent or started on their behalf.
        setPendingRecoveryQuery(trimmed);
        pendingRecoveryQueryRef.current = trimmed;
        pendingSourceRef.current = source;
        const userMsgId = crypto.randomUUID();
        setMessages((prev) => [
          ...prev.filter((m) => !m.id.startsWith("pending-recovery-")),
          { id: `pending-recovery-${userMsgId}`, role: "user", content: trimmed, created_at: new Date().toISOString() },
        ]);
        beginTurn(userMsgId);
        return;
      }
      // Idle tab: typing simply continues the conversation on screen.
      setRecovery(null);
    }

    // Check for explicit modal calculator trigger
    if (/^\s*(?:🧮\s*calculator|open\s+(?:the\s+)?(?:fee\s+|scholarship\s+)?calculator)\s*$/i.test(trimmed)) {
      setIsCalculatorOpen(true);
      return;
    }

    await executeSendMessage(trimmed, false, form, source, action);
  }

  /**
   * The server requested contact details (for fees: the name and the mobile, whichever is missing). Details are entered in the
   * contact form, never typed in the chat. When this browser already holds them (the server lost them, e.g. an
   * earlier save failed), they are saved again and the question is sent again once, with no form at all.
   */
  function handleContactFormRequest(question: string, source: "typed" | "button", gateMsgId: string,
                                    reason: string | null = null, prompt?: string, waits = false, missing: string[] = []) {
    const intro = reason === "introduction";
    const fee = reason === "fee" || reason === "scholarship";
    const local = readStudentDetails();
    const needsName = !fee || missing.includes("name");
    const needsPhone = fee ? !missing.length || missing.includes("phone") : !intro;
    const showForm = () => {
      contactResentRef.current = null;
      setNamePrompt(prompt || null);
      setContactMissing(fee ? missing : []);
      setLeadFormReason(reason);
      // A voluntary profile save completes here. Only held questions need replay: under the name question that is
      // one the student sent before giving the name (waits), never the question that has its answer already.
      const held = reason === "profile_phone" || (intro && !waits) ? null : question;
      setPendingQuestion(held);
      pendingQuestionRef.current = held;
      pendingSourceRef.current = source;
      pendingActionRef.current = {};
      setShowInlineLeadForm(true);
    };
    if (reason === "profile_phone" || (needsPhone && !cleanPhone(local?.phone || "")) || (needsName && !local?.name?.trim())
        || contactResentRef.current !== null) {
      showForm();
      return;
    }
    contactResentRef.current = question;
    const generation = chatGenRef.current;
    saveStudentDetails(sessionIdRef.current, { name: needsName ? local?.name : undefined, phone: needsPhone ? local?.phone : undefined },
      true, { requireConfirmation: true })
      .then(() => {
        if (generation !== chatGenRef.current) return;
        // A general invitation accompanies a real answer. Keep that answer when restoring a saved name.
        if (!intro || !prompt) setMessages((prev) => prev.filter((m) => m.id !== gateMsgId));
        window.setTimeout(() => {
          if (generation !== chatGenRef.current) return;
          if (fee || (intro && !waits)) submitContact(reason, true);
          else void executeSendMessage(question, true, undefined, source);
        }, 0);
      })
      .catch(() => { if (generation === chatGenRef.current) showForm(); });
  }

  function restoreContact(messages: MessageData[]) {
    const last = messages.at(-1);
    const card = last?.role === "assistant" && last.cards?.find(c => c.type === "contact_details_form");
    if (!card || !last || !["fee", "scholarship", "introduction"].includes(card.reason)) return;
    const question = messages.at(-2)?.content || "";
    handleContactFormRequest(question, "button", last.id, card.reason, card.prompt, Boolean(card.held), card.missing);
  }

  async function executeSendMessage(
    text: string,
    skipAppendUserMsg = false,
    form?: AcademicFormPayload,
    source: "typed" | "button" = "typed",
    action: MessageAction = {}
  ) {
    if (inFlightSendRef.current) return;
    setPhoneSaved(false);
    // The fee step stays open while the student asks something. The reply says whether it is still the open step.
    const feeStepOpen = !action.contactAction && showInlineLeadForm && (leadFormReason === "fee" || leadFormReason === "scholarship");
    if (!feeStepOpen) {
      setShowInlineLeadForm(false);
      setNamePrompt(null);
    }
    refocusRef.current = finePointer() && (Boolean(action.contactAction)
      || [widgetTextareaRef.current, portalTextareaRef.current].some((box) => box && box === document.activeElement));
    inFlightSendRef.current = true;
    isLoadingRef.current = true;
    const sendToken = {};
    sendOwnerRef.current = sendToken;
    const ownsLock = () => sendOwnerRef.current === sendToken;
    const releaseLock = () => {
      if (!ownsLock()) return; // a newer send (or a reset) owns the lock now
      sendOwnerRef.current = null;
      inFlightSendRef.current = false;
      isLoadingRef.current = false;
    };

    let abortedBeforeStart = false;
    cancelStreamRef.current = () => {
      abortedBeforeStart = true;
    };

    setIsLoading(true);
    setError(null);
    setFailedSend(null);

    const turnKey = action.turnKey || crypto.randomUUID();
    if (!form && !action.contactAction && !action.editOf) {
      keepPendingSend({ key: turnKey, text, source, session: sessionIdRef.current, replyTo: action.replyTo, at: Date.now() }, safeSession);
    }
    const userMsgId = crypto.randomUUID();
    const assistantMsgId = crypto.randomUUID();
    setStreamingMsgId(assistantMsgId);

    if (!skipAppendUserMsg) {
      const tempUserMsg: MessageData = {
        id: userMsgId,
        role: "user",
        content: text,
        created_at: new Date().toISOString(),
        reply_to: action.replyTo || null,
        edited: Boolean(action.editOf),
      };
      beginTurn(userMsgId);
      setMessages((prev) => [...prev, tempUserMsg]);
    }
    // the student's message on screen for this turn: given its saved id when the answer arrives
    const shownUserMsgId = skipAppendUserMsg ? action.shownUserMsgId : userMsgId;

    let assistantAppended = false;
    let accumulatedContent = "";
    const accumulatedCards: any[] = [];
    let renderFrame: number | null = null;

    const cancelScheduledRender = () => {
      if (renderFrame !== null) {
        window.cancelAnimationFrame(renderFrame);
        renderFrame = null;
      }
    };

    const flushAssistantRender = () => {
      renderFrame = null;
      if (stale()) return;
      if (!assistantAppended) {
        assistantAppended = true;
        setMessages((prev) => [
          ...prev,
          {
            id: assistantMsgId,
            role: "assistant",
            content: accumulatedContent,
            cards: accumulatedCards.length ? [...accumulatedCards] : undefined,
            created_at: new Date().toISOString(),
          },
        ]);
      } else {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId
              ? {
                ...m,
                content: accumulatedContent,
                cards: accumulatedCards.length ? [...accumulatedCards] : undefined,
              }
              : m
          )
        );
      }
    };

    const scheduleAssistantRender = () => {
      if (renderFrame === null) {
        renderFrame = window.requestAnimationFrame(flushAssistantRender);
      }
    };

    const convIdToSend = activeConvIdRef.current || activeConvId;
    const gen = chatGenRef.current;
    const stale = () => gen !== chatGenRef.current;
    // A new session ("Start afresh") gets its contact details from this browser first, so the first question
    // is not met by the contact gate. Usually already done: the promise is shared and settled.
    try {
      if (!action.contactAction) await syncStudentDetails(sessionIdRef.current);
    } catch {}
    if (stale() || abortedBeforeStart) {
      if (ownsLock()) {
        releaseLock();
        cancelStreamRef.current = null;
        setIsLoading(false);
        setStreamingMsgId(null);
      }
      return;
    }
    const cancelFn = sendMessageStream(sessionIdRef.current, text, convIdToSend, form, {
      onStart: (convId) => {
        if (stale()) return;
        if (convId) {
          setActiveConvId(convId);
          activeConvIdRef.current = convId;
        }
      },
      onTool: (tool) => {
        if (stale()) return;
        if (tool.status === "running") {
          setActiveToolStatus(tool.label || "Working...");
        } else {
          setActiveToolStatus(null);
        }
      },
      onCard: (card) => {
        if (stale()) return;
        const isVideo = card?.type === "get_university_videos" || card?.type === "video_recommendations";
        const alreadyHasVideo = accumulatedCards.some(
          (c) => c?.type === "get_university_videos" || c?.type === "video_recommendations"
        );
        if (isVideo && alreadyHasVideo) return;
        accumulatedCards.push(card);
        scheduleAssistantRender();
      },
      onToken: (delta) => {
        if (stale()) return;
        setActiveToolStatus(null);
        accumulatedContent += delta;
        scheduleAssistantRender();
      },
      onDone: (data: ChatResponse) => {
        cancelScheduledRender();
        releaseLock();
        clearPendingSend(safeSession, turnKey);
        if (stale()) return; // a reply for a conversation the student has left
        setIsLoading(false);
        setActiveToolStatus(null);
        setStreamingMsgId(null);
        cancelStreamRef.current = null;

        if (data.conversation_id) {
          setActiveConvId(data.conversation_id);
          activeConvIdRef.current = data.conversation_id;
        }
        applyServerProfile(data.profile);
        if (data.language) lang.setTurn(data.language, data.conversation_id || activeConvIdRef.current);
        playChime();

        if (isEligibleResponse(data) && claimEligibilityCelebration(sessionIdRef.current)) {
          triggerConfetti();
        }

        // An empty final list is authoritative too. Never resurrect a filtered or gated card.
        const rawCards = Array.isArray(data.cards) ? data.cards : accumulatedCards;
        if (form && "counsellor_update" in form && rawCards.some(c => c.type === "counsellor_update")) {
          lastButtonTapRef.current = null; // The server returned a form to correct or retry.
        }
        const finalCards = deduplicateCards(rawCards).filter(card =>
          !(data.name_invitation && card.type === "campus_links" && !card.campus_links?.requested) &&
          (card.type !== "counsellor_update" || !isOfferDismissed(card.offer_id, safeSession))
        );

        // v4.17.1 Edit: replay the next earlier button choice if this answer still offers it
        if (replayRef.current.length) {
          const next = replayRef.current[0];
          if (choiceStillOffered(next, data.suggestions, rawCards)) {
            replayRef.current = replayRef.current.slice(1);
            window.setTimeout(() => {
              if (!stale()) void executeSendMessage(next.text, false, undefined, "button");
            }, 350);
          } else {
            replayRef.current = [];
            setIsReplaying(false);
          }
        } else if (isReplayingRef.current) {
          setIsReplaying(false);
        }

        // v4.17.1: the student's message now has its saved id (Reply / Edit refer to it) and how it was saved
        if (shownUserMsgId && data.user_message_id) {
          const meta = data.user_metadata || {};
          setMessages((prev) =>
            prev.map((m) =>
              m.id === shownUserMsgId
                ? {
                  ...m,
                  renderKey: shownUserMsgId,
                  id: data.user_message_id as string,
                  source: meta.source || source,
                  edited: Boolean(meta.edited),
                  reply_to: meta.reply_to || null,
                  action_done: Boolean(meta.action_done),
                }
                : m
            )
          );
        }

        if (!assistantAppended) {
          assistantAppended = true;
          setMessages((prev) => [
            ...prev,
            {
              id: data.message_id || assistantMsgId,
              role: "assistant",
              content: data.answer || accumulatedContent,
              sources: data.sources?.length ? data.sources : undefined,
              suggestions: data.suggestions?.length ? data.suggestions : undefined,
              suggestion_labels: data.suggestion_labels,
              cards: finalCards.length ? finalCards : undefined,
              flow: data.flow,
              model: data.model,
              protected: data.protected,
              created_at: new Date().toISOString(),
            },
          ]);
        } else {
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsgId
                ? {
                  ...m,
                  id: data.message_id || m.id,
                  content: data.answer || accumulatedContent,
                  sources: data.sources?.length ? data.sources : undefined,
                  suggestions: data.suggestions?.length ? data.suggestions : undefined,
                  suggestion_labels: data.suggestion_labels,
                  cards: finalCards.length ? finalCards : undefined,
                  flow: data.flow,
                  model: data.model,
                  protected: data.protected,
                }
                : m
            )
          );
        }

        // docs/85: name and number are asked with the contact form (or re-saved from this browser), never typed
        const contactCard = finalCards.find(c => c.type === "contact_details_form") || data.name_invitation;
        if (contactCard) {
          handleContactFormRequest(text, source, data.message_id || assistantMsgId, contactCard.reason, contactCard.prompt,
            Boolean(contactCard.held), contactCard.missing);
        } else {
          contactResentRef.current = null;
          if (feeStepOpen && !data.keep_form) {
            // They moved on: the fee question is kept by the server and resumes only when they ask for it.
            setShowInlineLeadForm(false);
            setLeadFormReason(null);
            pendingQuestionRef.current = null;
            setPendingQuestion(null);
          }
        }
      },
      onError: (err) => {
        cancelScheduledRender();
        releaseLock();
        if (stale()) return;
        setIsLoading(false);
        setActiveToolStatus(null);
        setStreamingMsgId(null);
        cancelStreamRef.current = null;
        setError(err.message || "Failed to get response.");
        replayRef.current = [];
        setIsReplaying(false);
        if (form && "counsellor_update" in form) {
          // Keep the offer usable if the server saved the request but its acknowledgement was lost.
          lastButtonTapRef.current = null;
          resetScroll();
          setMessages(prev => prev.filter(m => m.id !== shownUserMsgId && m.id !== assistantMsgId));
          setError(t("followup.retry"));
          return;
        }
        const refused = (err as { code?: string }).code === "message_action";
        if (refused || (action.editOf && action.restoreOnRefusal)) {
          clearPendingSend(safeSession, turnKey);
          resetScroll();
          // the server refused the reply / edit, or the edited answer failed before it was saved: either way the
          // server kept the original turn (Dec 2026 audit, finding 7), so the chat shows it again as it was
          if (action.restoreOnRefusal) {
            setMessages(action.restoreOnRefusal);
            if (!refused) setError("Your edit was not saved, and your original message is unchanged. Please try the edit again.");
          } else {
            setMessages((prev) => prev.filter((m) => m.id !== shownUserMsgId && m.id !== assistantMsgId));
            setWidgetInput(text);
          }
          return;
        }
        setMessages((prev) =>
          prev.filter((m) => m.id !== assistantMsgId || accumulatedContent.length > 0)
        );
        setFailedSend({ text, form, source, action: { ...action, turnKey, shownUserMsgId },
          partialId: accumulatedContent.length > 0 ? assistantMsgId : undefined });
      },
    }, source, { replyTo: action.replyTo, editOf: action.editOf, contactAction: action.contactAction, turnKey });

    if (stale()) {
      cancelFn(); // the chat was replaced before the request even started
      if (ownsLock()) {
        releaseLock();
        cancelStreamRef.current = null;
      }
      return;
    }
    cancelStreamRef.current = cancelFn;
  }

  /** Retry: the same send with the same key, so a turn the server already finished is shown and never done twice. */
  function retryFailedSend() {
    if (!failedSend || inFlightSendRef.current) return;
    const { text, form, source, action, partialId } = failedSend;
    if (partialId) setMessages((prev) => prev.filter((m) => m.id !== partialId));
    void executeSendMessage(text, true, form, source, action);
  }

  function handleResetChat() {
    chatGenRef.current += 1;
    if (cancelStreamRef.current) {
      cancelStreamRef.current();
      cancelStreamRef.current = null;
    }
    sendOwnerRef.current = null; // the cancelled send must not release a later send's lock
    inFlightSendRef.current = false;
    isLoadingRef.current = false;
    lastButtonTapRef.current = null;
    setIsLoading(false);
    setStreamingMsgId(null);
    setActiveConvId(null);
    activeConvIdRef.current = null;
    try {
      safeSession.removeItem("sru_active_conv_id");
      const url = new URL(window.location.href);
      url.searchParams.delete("chat");
      url.searchParams.delete("cid");
      url.searchParams.delete("chat_id");
      replaceAddress(url);
    } catch {}
    setMessages([getInitialWelcomeMessage(sessionId + Date.now().toString())]);
    setVisibleMessageCount(MESSAGE_RENDER_WINDOW);
    setError(null);
    setFailedSend(null);
    clearPendingSend(safeSession);
    setShowInlineLeadForm(false);
    setPhoneSaved(false);
    setNamePrompt(null);
    pendingQuestionRef.current = null;
    setPendingQuestion(null);
    setResumeDivider(null);
    setReplyTarget(null);
    pendingActionRef.current = {};
    replayRef.current = [];
    setIsReplaying(false);
    resetScroll();
    forgetDismissedOffer(safeSession);
  }

  // Handle widget input submit
  const handleWidgetSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const input = widgetInput.trim();
    if (!input || isLoading) return;
    voice.cancel(); // a late voice result must not refill the box after sending
    const replyTo = replyTarget?.id;
    setReplyTarget(null);
    handleSendMessage(input, undefined, "typed", replyTo ? { replyTo } : {});
    setWidgetInput("");
  };

  // ---- v4.17.1 Reply and Edit ----------------------------------------------------------------------------
  // An approved answer has only the campus tour video under it: no ad beside it either (docs/116).
  const hideAds = Boolean(messages.at(-1)?.protected) || messages.at(-1)?.cards?.some((card) => card?.campus_links);
  const messagesById = useMemo(() => new Map(messages.map((m) => [m.id, m])), [messages]);
  const editable = useMemo(() => editableMessage(messages), [messages]);
  const editableId = editable?.id ?? null;

  /** Scroll to a message (loading older ones if needed) and highlight it briefly. */
  const jumpToMessage = (id: string) => {
    const index = messages.findIndex((m) => m.id === id);
    if (index < 0) return;
    stopMotion();
    const needed = messages.length - index;
    if (needed > visibleMessageCount) setVisibleMessageCount(needed);
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        document.getElementById(`sru-msg-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
        setHighlightMsgId(id);
        window.setTimeout(() => setHighlightMsgId((cur) => (cur === id ? null : cur)), 1800);
      });
    });
  };

  const startReply = (id: string) => {
    const target = messagesById.get(id);
    if (!target || !isSavedMessage(target, streamingMsgId)) return;
    setReplyTarget({ id, preview: replyPreviewFor(target) });
    requestAnimationFrame(() => (widgetTextareaRef.current || portalTextareaRef.current)?.focus());
  };

  /** Edit the latest typed message: the server puts back the state from before it and answers the new text. */
  const submitEdit = (id: string, text: string) => {
    if (isLoadingRef.current || isReplayingRef.current || showInlineLeadForm || recoveryRef.current) return;
    const index = messages.findIndex((m) => m.id === id);
    if (index < 0 || !editable || id !== editable.id || editable.blocked) return;
    const original = messages[index];
    recordUserActivity();
    setReplyTarget(null);
    const before = messages;
    // the message and everything after it is replaced (archived on the server, never deleted)
    setMessages(messages.slice(0, index));
    replayRef.current = [...editable.laterChoices];
    setIsReplaying(editable.laterChoices.length > 0);
    void executeSendMessage(text, false, undefined, "typed", {
      editOf: id,
      replyTo: original.reply_to || undefined,
      restoreOnRefusal: before,
    });
  };

  // stable callbacks for the memoised bubbles, always calling the latest handlers
  const actionHandlersRef = useRef({ startReply, submitEdit });
  React.useLayoutEffect(() => { actionHandlersRef.current = { startReply, submitEdit }; });
  const onReplyStable = useCallback((id: string) => actionHandlersRef.current.startReply(id), []);
  const onEditStable = useCallback((id: string, text: string) => actionHandlersRef.current.submitEdit(id, text), []);

  const replyQuoteFor = (id?: string | null): ReplyPreview | null => {
    if (!id) return null;
    const target = messagesById.get(id);
    return target ? replyPreviewFor(target) : { label: "Earlier message", text: "That message is no longer shown." };
  };

  // Keep the answer, prompts and waiting indicator in the same turn as the question.
  // Only the last sent turn needs reading space. Old turns collapse to their natural height.
  const turns: ChatMessage[][] = [[]];
  for (const msg of visibleMessages) {
    if (msg.id === streamingMsgId && !(msg.content || "").trim()) continue;
    if (msg.role === "user" && turns[turns.length - 1].length) turns.push([]);
    turns[turns.length - 1].push(msg);
  }

  const turnFooter = (
    <>
      {recovery && (
        <WelcomeBackPanel
          context={recovery.ctx}
          mode={recovery.mode}
          status={recovery.status}
          errorText={recovery.error}
          canContinue={recovery.canContinue !== false}
          pendingMessage={pendingRecoveryQuery}
          onContinue={() => void handleContinueConversation()}
          onStartNew={() => void handleStartNewConversation()}
          onNotMe={() => void handleStartNewConversation({ forgetIdentity: true })}
        />
      )}

      {/* kept while a reply is on its way, so nothing typed in it is lost */}
      {leadFormReason !== "introduction" && contactPrompt && <div hidden={isLoading}>{contactPrompt}</div>}

      {isLoading && !messages.some((m) => m.id === streamingMsgId && m.content && m.content.trim().length > 0) && (
        <div className="message-bubble-row assistant sru-thinking-bubble-row">
          <div className="message-avatar-col">
            <div className="assistant-avatar-badge" title="SRU Buddy">
              <img src="/sru-logo.png" alt="SRU" className="assistant-avatar-img" />
            </div>
          </div>
          <div className="message-content-col">
            <div className="message-text-bubble assistant sru-typing-bubble">
              <div className="sru-typing-dots" aria-hidden="true">
                <span></span>
                <span></span>
                <span></span>
              </div>
              <span className="sru-typing-tool-label">{activeToolStatus || t("chat.thinking")}</span>
            </div>
          </div>
        </div>
      )}

      {error && (
        <div className="sru-chat-error" role="alert">
          <span>{error}</span>
          {failedSend && !isLoading && (
            <button type="button" onClick={retryFailedSend}>{t("chat.retry")}</button>
          )}
        </div>
      )}
    </>
  );

  const chatBody = (
    <div className="sru-widget-body" ref={messagesAreaRef} onScroll={handleBodyScroll}>
      {shownMessages.length > visibleMessages.length && (
        <button
          type="button"
          onClick={() => setVisibleMessageCount((count) => Math.min(messages.length, count + MESSAGE_RENDER_WINDOW))}
          style={{ alignSelf: "center", margin: "8px auto", color: "#0055a4", background: "#f1f5f9", border: "1px solid #cbd5e1", borderRadius: "999px", padding: "5px 12px", cursor: "pointer", fontSize: "0.75rem", fontWeight: 600 }}
        >
          {t("chat.load_older")}
        </button>
      )}
      {turns.map((turn, i) => {
        const last = i === turns.length - 1;
        const current = last && hasSentTurn && turn[0]?.role === "user";
        return (
          <div key={turn[0]?.renderKey || turn[0]?.id || i} className={current ? "sru-turn sru-turn-current" : "sru-turn"}>
            {turn.map((msg, index) => (
              <div
                key={msg.renderKey || msg.id || index}
                id={msg.id ? `sru-msg-${msg.id}` : undefined}
                data-role={msg.role}
                className={highlightMsgId === msg.id ? "msg-jump-highlight" : undefined}
                style={{ width: "100%" }}
              >
                {!isWidget && msg.id === WELCOME_MESSAGE_ID ? (
                  <PageWelcome cards={msg.cards} onSelect={prompt => handleSendMessage(prompt, undefined, "button")} />
                ) : <MessageBubble
                  role={msg.role}
                  content={msg.id === WELCOME_MESSAGE_ID ? t("welcome.text") : msg.content}
                  cards={msg === visibleMessages.at(-1) ? msg.cards : msg.cards?.filter(c => c.type !== "counsellor_update")}
                  sources={msg.sources}
                  suggestions={msg.suggestions}
                  suggestionLabels={msg.suggestion_labels}
                  flow={msg.flow}
                  messageId={msg.id}
                  feeOutdated={outdatedForApplicant(msg, latestFees)}
                  registration={registration && msg.id === admission?.id ? { registered, onClick: () => setIsRegistering(true) } : null}
                  conversationId={activeConvId}
                  sessionId={sessionId}
                  isStreaming={msg.id === streamingMsgId}
                  isBusy={isLoading || isReplaying || nameStepOpen}
                  onSuggestionClick={(prompt, form) => handleSendMessage(prompt, form, "button")}
                  onReply={!nameStepOpen && msg.role === "assistant" && isSavedMessage(msg, streamingMsgId) ? onReplyStable : undefined}
                  replyQuote={msg.role === "user" ? replyQuoteFor(msg.reply_to) : null}
                  onJumpToReply={msg.reply_to ? () => jumpToMessage(msg.reply_to as string) : undefined}
                  canEdit={msg.id === editableId && !isLoading && !isReplaying && !showInlineLeadForm && !recovery}
                  editBlockedReason={msg.id === editableId && editable?.blocked ? EDIT_BLOCKED_AFTER_ACTION : null}
                  onEditSubmit={onEditStable}
                  edited={msg.edited}
                  isProtected={Boolean(msg.protected)}
                />}
                {resumeDivider && msg.id === resumeDivider.afterId && (
                  <div className="wb-resume-divider" role="note">{resumeDivider.text}</div>
                )}
              </div>
            ))}
            {last && turnFooter}
          </div>
        );
      })}
      {showJumpToLatest && (
        <button type="button" className="sru-jump-latest" onClick={() => scrollToLatest("smooth")} aria-label="Scroll to the latest message">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19" /><polyline points="19 12 12 19 5 12" /></svg>
          {t("chat.latest")}
        </button>
      )}
    </div>
  );

  // Render Widget View directly if variant === "widget" (used inside public/widget.js iframe)
  if (isWidget) {
    return (
      <div className="sru-portal-root sru-portal--widget sru-widget-iframe-root">
        <div className="sru-widget-container sru-widget-iframe-container">
          {/* Header */}
          <div className="sru-widget-header">
            <div className="sru-widget-header-left">
              <div className="sru-widget-avatar-wrap">
                <img src="/sru-buddy-tiger.webp" alt="" className="sru-widget-avatar-img" />
                <span className={`sru-widget-presence ${currentStatus.type}`} aria-hidden="true" />
              </div>
              <div className="sru-widget-title-col">
                <div className="sru-widget-title-row">
                  <span className="sru-widget-title">SRU Buddy</span>
                  <BetaBadge className="sru-version-pill" />
                </div>
                {/* v4.19.2: one useful line (14 Dec 2026: "Your AI University Companion"). Online: what SRU Buddy is (the dot on the logo shows it is online);
                    busy: what it is doing. Read out to screen readers when it changes. */}
                <span className={`sru-widget-status is-${currentStatus.type}`} aria-live="polite">
                  {currentStatus.type === "connected" ? (
                    <>
                      Your AI University Companion<span className="sru-visually-hidden">, online</span>
                    </>
                  ) : (
                    currentStatus.text
                  )}
                </span>
              </div>
            </div>

            <div className="sru-widget-header-actions">
              <button
                className="sru-widget-hdr-btn lf-hdr-btn"
                onClick={() => lang.setShowSettings((v) => !v)}
                title={t("lang.settings.button")}
                aria-label={`${t("lang.settings.button")}${langLongLabel ? `: ${langLongLabel}` : ""}`}
                aria-expanded={lang.showSettings}
              >
                <GlobeIcon size={16} />
                <span className="lf-hdr-code">{langLabel}</span>
              </button>
              <button
                className="sru-widget-hdr-btn"
                onClick={() => setIsCalculatorOpen(true)}
                title="Fee Calculator"
                aria-label="Fee Calculator"
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <rect x="4" y="2" width="16" height="20" rx="2" />
                  <line x1="8" y1="6" x2="16" y2="6" />
                  <line x1="16" y1="14" x2="16" y2="18" />
                  <path d="M16 10h.01M12 10h.01M8 10h.01M12 14h.01M8 14h.01M12 18h.01M8 18h.01" />
                </svg>
              </button>
              <button
                className="sru-widget-hdr-btn"
                onClick={handleNewChatClick}
                title="Reset / New Chat"
                aria-label="Reset Chat"
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" />
                  <path d="M21 3v5h-5" />
                  <path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16" />
                  <path d="M8 16H3v5" />
                </svg>
              </button>
              <span className="sru-widget-hdr-divider" aria-hidden="true" />
              <button
                className="sru-widget-hdr-btn"
                onClick={closeWidget}
                title="Close"
                aria-label="Close"
              >
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="18" y1="6" x2="6" y2="18" />
                  <line x1="6" y1="6" x2="18" y2="18" />
                </svg>
              </button>
            </div>
          </div>

          {lang.showSettings && (

            <LanguageSettingsPanel

              initial={lang.choice}


              currentLabel={langLongLabel}

              onSave={(choice) => lang.save(choice, "settings")}

              onClose={() => lang.setShowSettings(false)}

            />

          )}

          {/* Body */}
          {chatBody}

          {/* Footer / Input Bar. While a phone keyboard is open the ad and the credits step aside, so the
              conversation keeps as much of the small screen as possible. */}
          <div className={`sru-widget-footer${isTypingOnPhone ? " is-typing" : ""}`}>
            {leadFormReason === "introduction" && contactPrompt}
            {!showInlineLeadForm && !isTypingOnPhone && !hideAds && <ChatAdStrip />}
            {replyTarget && !showInlineLeadForm && (
              <ReplyBar
                preview={replyTarget.preview}
                onJump={() => jumpToMessage(replyTarget.id)}
                onCancel={() => setReplyTarget(null)}
              />
            )}
            {!showInlineLeadForm && <VoiceTypingStatus listening={listening} error={voice.error} />}
            <form className="sru-widget-input-row" style={nameStepOpen ? { display: "none" } : undefined} onSubmit={handleWidgetSubmit}>
              <textarea
                ref={widgetTextareaRef}
                className="sru-widget-textarea"
                placeholder={
                  detailsFormOpen
                    ? t("chat.form_open")
                    : listening
                      ? t("voice.speak_now")
                      : replyTarget
                        ? t("chat.reply_placeholder")
                        : t("chat.placeholder")
                }
                rows={1}
                value={widgetInput}
                disabled={isLoading}
                aria-label="Ask SRU Buddy"
                onFocus={handleInputFocus}
                onBlur={handleInputBlur}
                onChange={(e) => {
                  voice.cancel(); // typing takes over from voice typing
                  setWidgetInput(e.target.value);
                  adjustTextareaHeight(e.target);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    handleWidgetSubmit(e);
                  }
                }}
              />

              {voice.supported && (
                <VoiceTypingButton listening={listening} disabled={isLoading} onToggle={voice.toggle} />
              )}

              <button
                type="submit"
                className="sru-widget-send-btn"
                disabled={!widgetInput.trim() || isLoading}
                title="Send Message"
                aria-label="Send message"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
                  <line x1="22" y1="2" x2="11" y2="13" />
                  <polygon points="22 2 15 22 11 13 2 9 22 2" fill="currentColor" />
                </svg>
              </button>
            </form>

            {/* v4.19.2: one quiet meta block under the input: the required disclaimer, then the credits */}
            <div className="sru-widget-meta">
              <div className="sru-response-disclaimer" role="note">
                <svg className="sru-disclaimer-icon" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <circle cx="12" cy="12" r="10" />
                  <line x1="12" y1="16" x2="12" y2="12" />
                  <line x1="12" y1="8" x2="12.01" y2="8" />
                </svg>
                SRU Buddy is AI and can make mistakes.
              </div>
              <div className="sru-widget-watermark">
                <span className="sru-watermark-text">Powered by</span>
                <span className="sru-watermark-badge" title="SR University Student Ambassadors">
                  <img src="/student-ambassadors.png" alt="Student Ambassadors" className="sru-watermark-logo" />
                </span>
              </div>
            </div>
          </div>
        </div>

        <Suspense fallback={null}>
          {registrationDialog}

          {isCalculatorOpen && (
            <ScholarshipCalculatorModal
              onClose={() => setIsCalculatorOpen(false)}
              onAskBuddy={(prompt) => {
                setIsCalculatorOpen(false);
                handleSendMessage(prompt, undefined, "button");
              }}
            />
          )}
        </Suspense>
      </div>
    );
  }

  // ---- Full-page chat (srubuddy.in, 21 Dec 2026, docs/112) -------------------------------------------------
  // Opened directly, the chat fills the page, like ChatGPT or Claude: a side menu (a drawer on phones), the
  // conversation in one centred column and a large message box at the bottom. Answers, cards, forms and every
  // action are the same as in the widget (chatBody, the same send, reply, edit, voice and calculator).
  const isEmptyChat =
    messages.length === 1 && messages[0]?.id === WELCOME_MESSAGE_ID && !isLoading && !recovery && !contactPrompt;
  const admissionsPhoneDigits = UNIVERSITY_CONFIG.admissionsPhone.replace(/\D/g, "");
  const runAndCloseNav = (action: () => void) => {
    setIsNavOpen(false);
    action();
  };

  return (
    <div className={`sru-page${isEmptyChat ? " is-empty" : ""}${isNavOpen ? " is-nav-open" : ""}`}>
      <aside id="sru-page-nav" className="sru-page-nav" aria-label="SRU Buddy menu"
        role={isNavOpen ? "dialog" : undefined} aria-modal={isNavOpen || undefined}>
        <div className="sru-page-nav-head">
          <div className="sru-page-brand">
            <img src="/sru-logo.png" alt="" className="sru-page-brand-logo" />
            <span className="sru-page-brand-name">SRU Buddy</span>
            <BetaBadge className="sru-version-pill" />
          </div>
          <button
            ref={navCloseRef}
            type="button"
            className="sru-page-icon-btn sru-page-nav-close"
            onClick={dismissNav}
            aria-label="Close menu"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <button type="button" className="sru-page-new-chat" onClick={() => runAndCloseNav(handleNewChatClick)}>
          <NewChatIcon />
          <span>New chat</span>
        </button>

        <nav className="sru-page-nav-group" aria-label="Tools">
          <p className="sru-page-nav-label">Tools</p>
          {registration && (
            <button type="button" className="sru-page-nav-item" data-engage="apply"
              onClick={() => runAndCloseNav(() => setIsRegistering(true))}>
              <FileTextIcon size={18} />
              <span>{registered ? "Continue my application" : "Register with SR University"}</span>
            </button>
          )}
          <button type="button" className="sru-page-nav-item" data-engage="fees" onClick={() => runAndCloseNav(() => setIsCalculatorOpen(true))}>
            <CalculatorIcon size={18} />
            <span>Fee &amp; scholarship calculator</span>
          </button>
          <button
            type="button"
            className="sru-page-nav-item"
            onClick={() => runAndCloseNav(() => lang.setShowSettings(true))}
            aria-label={`${t("lang.settings.button")}${langLongLabel ? `: ${langLongLabel}` : ""}`}
          >
            <GlobeIcon size={18} />
            <span>{t("lang.settings.button")}</span>
            <span className="sru-page-nav-meta">{langLongLabel || langLabel}</span>
          </button>
          {activeConvId && (
            <button type="button" className="sru-page-nav-item" onClick={handleCopyShareLink}>
              {copiedChatLink ? <CheckIcon size={18} /> : <ShareIcon size={18} />}
              <span aria-live="polite">{copiedChatLink ? "Link copied" : "Share this chat"}</span>
            </button>
          )}
        </nav>

        <div className="sru-page-nav-foot">
          <p className="sru-page-nav-label">Talk to admissions</p>
          <a className="sru-page-nav-item" href={`tel:${admissionsPhoneDigits}`}>
            <PhoneIcon size={18} />
            <span>Call {UNIVERSITY_CONFIG.admissionsPhone}</span>
          </a>
          <a
            className="sru-page-nav-item"
            href={`https://wa.me/${UNIVERSITY_CONFIG.admissionsWhatsapp}`}
            target="_blank"
            rel="noopener noreferrer"
          >
            <MessageSquareIcon size={18} />
            <span>WhatsApp</span>
          </a>
          <a className="sru-page-nav-item" href={UNIVERSITY_CONFIG.websiteUrl} target="_blank" rel="noopener noreferrer">
            <ExternalLinkIcon />
            <span>sru.edu.in</span>
          </a>

          {onOpenAdmin && (
            <>
              <p className="sru-page-nav-label sru-page-staff-label">Staff</p>
              <button
                type="button"
                className="sru-page-nav-item"
                onClick={() => {
                  const code = `<script src="${window.location.origin}/widget.js" data-placement="sru-srbuddy-widget" defer></script>`;
                  navigator.clipboard?.writeText(code);
                  alert(
                    "Copied embed script to clipboard!\n\nAdd this tag before </body> on your university website to add this chat bubble:\n\n" +
                      code
                  );
                }}
                title="Copy the script tag that adds the chat bubble to a website"
              >
                <FileTextIcon size={18} />
                <span>Copy widget code</span>
              </button>
              <button type="button" className="sru-page-nav-item" onClick={onOpenAdmin}>
                <SettingsIcon size={18} />
                <span>Admin console</span>
              </button>
            </>
          )}

          <div className="sru-page-credit">
            <span>Powered by</span>
            <img src="/student-ambassadors.png" alt="SR University Student Ambassadors" className="sru-page-credit-logo" />
          </div>
        </div>
      </aside>

      {isNavOpen && <div className="sru-page-scrim" onClick={dismissNav} aria-hidden="true" />}

      <main className="sru-page-main" inert={isNavOpen}>
        <header className="sru-page-topbar">
          <button
            ref={navMenuBtnRef}
            type="button"
            className="sru-page-icon-btn sru-page-menu-btn"
            onClick={() => { lang.setShowSettings(false); setIsNavOpen(true); }}
            aria-label="Open menu"
            aria-controls="sru-page-nav"
            aria-expanded={isNavOpen}
          >
            <MenuIcon />
          </button>
          <div className="sru-page-title">
            <span className="sru-page-title-name">SRU Buddy</span>
            <span className={`sru-page-status is-${currentStatus.type}`} aria-live="polite">
              {currentStatus.type === "connected" ? (
                <>
                  <span className="sru-page-status-long">Your AI University Companion</span>
                  <span className="sru-page-status-short">Online</span>
                </>
              ) : (
                currentStatus.text
              )}
            </span>
          </div>
          <div className="sru-page-topbar-actions">
            <button
              type="button"
              className="sru-page-lang-btn"
              onClick={() => lang.setShowSettings((v) => !v)}
              title={t("lang.settings.button")}
              aria-label={`${t("lang.settings.button")}${langLongLabel ? `: ${langLongLabel}` : ""}`}
              aria-expanded={lang.showSettings}
            >
              <GlobeIcon size={16} />
              <span>{langLabel}</span>
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                <path d="m6 9 6 6 6-6" />
              </svg>
            </button>
            <button
              type="button"
              className="sru-page-icon-btn sru-page-topbar-new"
              onClick={handleNewChatClick}
              title="New chat"
              aria-label="New chat"
            >
              <NewChatIcon />
            </button>
          </div>
        </header>

        {lang.showSettings && (
          <div className="sru-page-lang-panel">
            <LanguageSettingsPanel
              initial={lang.choice}
              currentLabel={langLongLabel}
              onSave={(choice) => lang.save(choice, "settings")}
              onClose={() => lang.setShowSettings(false)}
            />
          </div>
        )}

        {chatBody}

        {/* While a phone keyboard is open the ad steps aside, so the conversation keeps the small screen. */}
        <div className={`sru-page-composer-wrap${isTypingOnPhone ? " is-typing" : ""}`}>
          <div className="sru-page-composer-col">
            {leadFormReason === "introduction" && contactPrompt}
            {!showInlineLeadForm && !isTypingOnPhone && !hideAds && <ChatAdStrip />}
            {replyTarget && !showInlineLeadForm && (
              <ReplyBar
                preview={replyTarget.preview}
                onJump={() => jumpToMessage(replyTarget.id)}
                onCancel={() => setReplyTarget(null)}
              />
            )}
            {!showInlineLeadForm && <VoiceTypingStatus listening={listening} error={voice.error} />}
            <form className="sru-page-composer" style={nameStepOpen ? { display: "none" } : undefined} onSubmit={handleWidgetSubmit}>
              <textarea
                ref={portalTextareaRef}
                className="sru-page-textarea"
                enterKeyHint="send"
                placeholder={
                  detailsFormOpen
                    ? t("chat.form_open")
                    : listening
                      ? t("voice.speak_now")
                      : replyTarget
                        ? t("chat.reply_placeholder")
                        : t("chat.placeholder")
                }
                rows={1}
                value={widgetInput}
                disabled={isLoading}
                aria-label="Ask SRU Buddy"
                onFocus={handleInputFocus}
                onBlur={handleInputBlur}
                onChange={(e) => {
                  voice.cancel(); // typing takes over from voice typing
                  setWidgetInput(e.target.value);
                  adjustTextareaHeight(e.target);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    handleWidgetSubmit(e);
                  }
                }}
              />
              <div className="sru-page-composer-actions">
                {voice.supported && (
                  <VoiceTypingButton listening={listening} disabled={isLoading} onToggle={voice.toggle} />
                )}
                <button
                  type="submit"
                  className="sru-page-send-btn"
                  disabled={!widgetInput.trim() || isLoading}
                  title="Send message"
                  aria-label="Send message"
                >
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <line x1="12" y1="19" x2="12" y2="5" />
                    <polyline points="5 12 12 5 19 12" />
                  </svg>
                </button>
              </div>
            </form>
            <p className="sru-page-disclaimer" role="note">
              SRU Buddy is AI and can make mistakes.
            </p>
          </div>
        </div>
      </main>

      <Suspense fallback={null}>
        {registrationDialog}

        {isCalculatorOpen && (
          <ScholarshipCalculatorModal
            onClose={() => setIsCalculatorOpen(false)}
            onAskBuddy={(prompt) => {
              setIsCalculatorOpen(false);
              handleSendMessage(prompt, undefined, "button");
            }}
          />
        )}
      </Suspense>
    </div>
  );
}
