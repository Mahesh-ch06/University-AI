import { useLayoutEffect, useRef, useState, type UIEvent } from "react";

type Position = "question" | "reading" | "latest";

function sentQuestion(body: HTMLElement) {
  return body.querySelector<HTMLElement>(".sru-turn-current > [data-role='user']");
}

function reduceMotion() {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** One scroll owner for the embedded widget and the portal. A send, never a token, starts a glide. */
export function useChatScroll(visible: boolean) {
  const messagesAreaRef = useRef<HTMLDivElement>(null);
  const [sentTurn, setSentTurn] = useState<string | null>(null);
  const [showJumpToLatest, setShowJumpToLatest] = useState(false);
  const position = useRef<Position>("reading");
  const frame = useRef<number | null>(null);
  const lastTop = useRef(0);

  function stopMotion() {
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = null;
    position.current = "reading";
  }

  function resetScroll() {
    stopMotion();
    setSentTurn(null);
    setShowJumpToLatest(false);
    lastTop.current = 0;
  }

  // Use a local turn key. Replacing the optimistic message ID with the server ID must not restart the glide.
  function beginTurn(key: string) {
    stopMotion();
    setShowJumpToLatest(false);
    setSentTurn(key);
  }

  function scrollToLatest(behavior: ScrollBehavior = "auto") {
    stopMotion();
    position.current = "latest";
    setShowJumpToLatest(false);
    frame.current = requestAnimationFrame(() => {
      frame.current = null;
      const el = messagesAreaRef.current;
      if (el) el.scrollTo({ top: el.scrollHeight, behavior: reduceMotion() ? "instant" : behavior });
    });
  }

  function handleBodyScroll(event: UIEvent<HTMLDivElement>) {
    const el = event.currentTarget;
    const top = el.scrollTop;
    // WebKit can adjust scrollTop as content reflows. While the question is visible, these events
    // do not mean the reader chose Latest. Wheel, touch, pointer and key input release it explicitly.
    if (position.current === "question") {
      if (frame.current !== null || Math.abs(top - lastTop.current) < 2) return;
      const question = sentQuestion(el);
      if (question && question.getBoundingClientRect().bottom > el.getBoundingClientRect().top) return;
    }
    const up = top < lastTop.current - 4;
    lastTop.current = top;
    const remaining = el.scrollHeight - el.clientHeight - top;
    position.current = remaining <= 2 ? "latest" : "reading";
    if (remaining < 120) setShowJumpToLatest(false);
    else if (up && remaining > 360) setShowJumpToLatest(true);
  }

  // A history restore can replace the turn and request Latest in the same render.
  // Cancel on close, not when reconnecting the observers for that replacement.
  useLayoutEffect(() => {
    if (visible) return () => stopMotion();
  }, [visible]);

  useLayoutEffect(() => {
    const el = messagesAreaRef.current;
    if (!visible || !el) return;

    function questionTop(body: HTMLElement) {
      const question = sentQuestion(body);
      if (!question) return body.scrollTop;
      return Math.max(0, body.scrollTop + question.getBoundingClientRect().top
        - body.getBoundingClientRect().top - parseFloat(getComputedStyle(body).paddingTop));
    }
    const move = (top: number) => {
      el.scrollTop = top;
      lastTop.current = el.scrollTop;
    };

    if (sentTurn) {
      position.current = "question";
      const start = el.scrollTop;
      const distance = questionTop(el) - start;
      if (reduceMotion() || Math.abs(distance) < 2) {
        move(start + distance);
      } else {
        const duration = Math.min(440, 240 + Math.abs(distance) * 0.25);
        const began = performance.now();
        const step = (now: number) => {
          const progress = Math.max(0, Math.min(1, (now - began) / duration));
          // Layout above the question can change while a previous card loads or older rows roll off.
          const target = questionTop(el);
          move(start + (target - start) * (1 - (1 - progress) ** 3));
          frame.current = progress < 1 ? requestAnimationFrame(step) : null;
        };
        frame.current = requestAnimationFrame(step);
      }
    }

    const sync = () => {
      if (frame.current !== null || position.current === "reading") return;
      if (position.current === "latest") move(el.scrollHeight);
      else {
        const target = questionTop(el);
        if (Math.abs(target - el.scrollTop) >= 1) move(target);
      }
    };
    // Each turn includes its cards and prompts. Observe rows, not every streamed Markdown change.
    const sizes = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(sync);
    sizes?.observe(el);
    for (const child of el.children) sizes?.observe(child);
    const rows = new MutationObserver((changes) => {
      for (const change of changes) {
        for (const node of change.removedNodes) if (node instanceof Element) sizes?.unobserve(node);
        for (const node of change.addedNodes) if (node instanceof Element) sizes?.observe(node);
      }
      sync();
    });
    rows.observe(el, { childList: true });

    const onKey = (e: KeyboardEvent) => {
      if (["PageUp", "PageDown", "ArrowUp", "ArrowDown", "Home", "End", " "].includes(e.key)) stopMotion();
    };
    el.addEventListener("wheel", stopMotion, { passive: true });
    el.addEventListener("touchstart", stopMotion, { passive: true });
    el.addEventListener("pointerdown", stopMotion);
    el.addEventListener("keydown", onKey);
    return () => {
      sizes?.disconnect();
      rows.disconnect();
      el.removeEventListener("wheel", stopMotion);
      el.removeEventListener("touchstart", stopMotion);
      el.removeEventListener("pointerdown", stopMotion);
      el.removeEventListener("keydown", onKey);
    };
  }, [visible, sentTurn]);

  return { messagesAreaRef, handleBodyScroll, showJumpToLatest, scrollToLatest,
    beginTurn, hasSentTurn: sentTurn !== null, resetScroll, stopMotion };
}
