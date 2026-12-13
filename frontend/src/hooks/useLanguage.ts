import { useCallback, useEffect, useState } from "react";
import { LANG_PREF_STORAGE, ROMAN, languageByCode, setUiLocale, type Locale } from "../i18n";
import {
  fetchLanguagePreferences,
  saveLanguagePreferences,
  type LanguagePreferences,
  type TurnLanguage,
} from "../services/api";
import { AUTO, OTHER, type LanguageChoice } from "../components/LanguageForm";

/* The student's language settings (docs/75): the server profile is the source of truth; this browser keeps a copy
   so the first paint already has the right language and the first-visit form is never shown twice. */

const EMPTY: LanguagePreferences = { preferred_language: null, preferred_script: ROMAN, auto_language_switch: true, onboarding: null };

function readLocal(): LanguagePreferences | null {
  try {
    const raw = window.localStorage.getItem(LANG_PREF_STORAGE);
    return raw ? { ...EMPTY, ...JSON.parse(raw) } : null;
  } catch {
    return null;
  }
}

function writeLocal(p: LanguagePreferences) {
  try {
    window.localStorage.setItem(LANG_PREF_STORAGE, JSON.stringify(p));
  } catch {
    /* private mode: the server copy still works */
  }
}

export function localeFrom(prefs: LanguagePreferences | null, turn: TurnLanguage | null): Locale {
  if (turn && turn.language && turn.status !== "limited") return { language: turn.language, script: turn.script || ROMAN };
  const code = prefs?.preferred_language;
  if (code && languageByCode(code)) return { language: code, script: prefs?.preferred_script || ROMAN };
  return { language: "en", script: ROMAN };
}

export function useLanguage(sessionId: string, conversationId: string | null) {
  const [prefs, setPrefs] = useState<LanguagePreferences>(() => readLocal() || EMPTY);
  const [known, setKnown] = useState<boolean>(() => Boolean(readLocal()?.onboarding));
  // the language of the latest reply, for this conversation only (a fresh chat starts from the saved settings)
  const [turnOf, setTurnOf] = useState<{ conv: string | null; value: TurnLanguage | null }>({ conv: null, value: null });
  const turn = turnOf.conv === conversationId ? turnOf.value : null;
  const setTurn = useCallback(
    (value: TurnLanguage | null, conv?: string | null) => setTurnOf({ conv: conv === undefined ? conversationId : conv, value }),
    [conversationId],
  );
  const [showSettings, setShowSettings] = useState(false);

  useEffect(() => {
    let alive = true;
    fetchLanguagePreferences(sessionId)
      .then((server) => {
        if (!alive) return;
        const local = readLocal();
        // a choice made in this browser before the server knew this session (offline, new session id) is kept
        const merged = server.onboarding || server.preferred_language || !local ? { ...EMPTY, ...server } : local;
        setPrefs(merged);
        writeLocal(merged);
        setKnown(true);
      })
      .catch(() => setKnown(true));
    return () => {
      alive = false;
    };
  }, [sessionId]);

  useEffect(() => {
    setUiLocale(localeFrom(prefs, turn));
  }, [prefs, turn]);

  const save = useCallback(
    async (choice: LanguageChoice, source: "onboarding" | "settings") => {
      /* Owner's rule (13 Dec 2026, docs/75 section 2): a language picked in the menu holds for the whole chat,
         in the script picked with it; only Auto-detect follows the language each message is written in. */
      const detect = choice.language === AUTO || choice.language === OTHER;
      const next: LanguagePreferences = await saveLanguagePreferences(sessionId, {
        preferred_language: detect ? null : choice.language,
        preferred_script: detect ? "default" : choice.script,
        auto_language_switch: detect,
        ...(choice.language === OTHER && choice.custom ? { custom_language: choice.custom } : {}),
        ...(source === "onboarding" ? { onboarding: "completed" as const } : {}),
        source,
        conversation_id: conversationId,
      });
      const merged = { ...EMPTY, ...next, onboarding: next.onboarding || (source === "onboarding" ? "completed" : prefs.onboarding) };
      setPrefs(merged);
      writeLocal(merged);
      setTurn(null); // the new choice applies from the next reply; the UI follows it at once
    },
    [sessionId, conversationId, prefs.onboarding, setTurn],
  );

  const skip = useCallback(() => {
    const merged = { ...prefs, onboarding: "skipped" as const };
    setPrefs(merged);
    writeLocal(merged);
    void saveLanguagePreferences(sessionId, { onboarding: "skipped", source: "onboarding" }).catch(() => undefined);
  }, [prefs, sessionId]);

  const choice: LanguageChoice = {
    language: prefs.preferred_language || (prefs.preferred_language_other ? OTHER : AUTO),
    script: prefs.preferred_script || ROMAN,
    custom: prefs.preferred_language_other || undefined,
  };

  return {
    prefs,
    choice,
    turn,
    setTurn,
    // shown once to a new student: only when neither this browser nor the server has an answer
    needsOnboarding: known && !prefs.onboarding && !prefs.preferred_language,
    showSettings,
    setShowSettings,
    save,
    skip,
  };
}
