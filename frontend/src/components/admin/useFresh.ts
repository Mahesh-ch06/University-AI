import { useCallback, useEffect, useRef, useState } from "react";
import { recall, remember } from "../../utils/recent";
import { readable } from "../../services/crm";

/** What the refresh button shows: "busy" while it works, "done" for a moment after the newest data arrived. */
export type Phase = "" | "busy" | "done";
type Load<T> = (signal: AbortSignal) => Promise<T>;
type Shown<T> = { name: string; data: T; at: number; before?: T };

// The server often answers in a blink. The turn of the icon stays long enough to be seen.
const LEAST = 600;
const DONE = 2600;
const pause = (ms: number) => new Promise((r) => setTimeout(r, Math.max(0, ms)));

/**
 * One CRM view and its data. `name` says exactly what is shown (tab, filters, page); null while the tab is closed.
 * The last answer for the same name is shown at once, and the newest one replaces it when it arrives.
 */
export function useFresh<T>(name: string | null, load: Load<T>, { every = 0 } = {}) {
  const [shown, setShown] = useState<Shown<T>>();
  const [failure, setFailure] = useState<{ name: string; text: string }>();
  const [phase, setPhase] = useState<Phase>("");
  const latest = useRef(load);
  useEffect(() => {
    latest.current = load;
  });
  const get = useRef<() => Promise<boolean>>(async () => false);

  useEffect(() => {
    if (!name) return;
    const controller = new AbortController();
    let running: Promise<boolean> | null = null;
    const ask = async () => {
      try {
        const data = await latest.current(controller.signal);
        if (controller.signal.aborted) return false;
        const before = recall<T>(name)?.data;
        const at = Date.now();
        remember(name, data, at);
        setShown({ name, data, at, before });
        setFailure(undefined);
        return true;
      } catch (e) {
        if (!controller.signal.aborted) setFailure({ name, text: readable(e) });
        return false;
      }
    };
    // Never two at once: a slow answer is waited for, not asked again.
    const once = () => (running ??= ask().finally(() => (running = null)));
    get.current = async () => {
      await running;               // it may have started before a change that was just saved
      return once();
    };
    const visible = () => {
      if (!document.hidden) void once();
    };
    const first = window.setTimeout(once, 0);
    const timer = every ? window.setInterval(visible, every) : 0;
    if (every) document.addEventListener("visibilitychange", visible);
    return () => {
      controller.abort();
      clearTimeout(first);
      clearInterval(timer);
      document.removeEventListener("visibilitychange", visible);
      get.current = async () => false;
    };
  }, [name, every]);

  const turn = useRef(0);
  /** The button: turns while it works, then shows that the newest data is on the screen. */
  const refresh = useCallback(async () => {
    const mine = ++turn.current;
    const started = Date.now();
    setPhase("busy");
    const ok = await get.current();
    await pause(LEAST - (Date.now() - started));
    if (mine !== turn.current) return;
    setPhase(ok ? "done" : "");
    if (!ok) return;
    await pause(DONE);
    if (mine === turn.current) setPhase("");
  }, []);
  /** After a change was saved: the newest data, without the button's animation. */
  const reload = useCallback(() => get.current(), []);
  /** Shows a change at once; the next answer from the server replaces it. */
  const change = useCallback((edit: (data: T) => T) => {
    setShown((now) => {
      if (!now) return now;
      const data = edit(now.data);
      remember(now.name, data, now.at);
      return { ...now, data };
    });
  }, []);

  /** At sign-out: nothing of this view may stay on the page. */
  const clear = useCallback(() => {
    turn.current++;
    setShown(undefined);
    setFailure(undefined);
    setPhase("");
  }, []);

  const known = name && shown?.name !== name ? recall<T>(name) : undefined;
  const mine = shown?.name === name ? shown : known;
  const error = failure && failure.name === name ? failure.text : "";
  return {
    /** For exactly this name. */
    data: mine?.data,
    /** Of the view before it, while the first answer for this name is on its way. */
    last: shown?.data,
    before: shown?.name === name ? shown?.before : undefined,
    at: mine?.at || 0,
    /** Nothing to show yet for this name. */
    waiting: !!name && !mine && !error,
    error,
    phase,
    refresh,
    reload,
    change,
    clear,
  };
}

/** What a page needs to show a view; a change to its data stays with the page that owns it. */
export type Fresh<T> = Omit<ReturnType<typeof useFresh<T>>, "change">;

/** What was typed, once the typing pauses: a search does not ask the server at every letter. */
export function useSettled(text: string, ms = 250) {
  const [settled, setSettled] = useState(text);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(text), text ? ms : 0);
    return () => clearTimeout(timer);
  }, [text, ms]);
  return text ? settled : "";
}

/** The rows that are new, or not the same as before, since the last answer for the same view. */
export function changedRows<R extends { id: string }>(now: R[] = [], before?: R[]): Set<string> {
  if (!before) return new Set();
  const old = new Map(before.map((r) => [r.id, JSON.stringify(r)]));
  return new Set(now.filter((r) => old.get(r.id) !== JSON.stringify(r)).map((r) => r.id));
}

/** Said when a list was refreshed. */
export const foundText = (rows: number) => (rows ? `${rows} new or changed` : "no changes");
