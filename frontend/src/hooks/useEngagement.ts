import { useEffect } from "react";
import { API_BASE } from "../services/api";
import { currentAttribution, trackingAllowed, refreshVisit, updateHost } from "../utils/attribution";

// Never send button text, chat text, a phone number or the session credential.
function action(target: Element) {
  const el = target.closest<HTMLElement>("button,a");
  if (!el) return;
  if (el.dataset.engage) return el.dataset.engage;
  if (el instanceof HTMLAnchorElement) {
    if (el.protocol === "tel:") return "call";
    if (el.hostname === "wa.me" || el.hostname.endsWith(".whatsapp.com")) return "whatsapp";
    if (el.hostname === "admission.sru.edu.in") return "apply";
    if (el.protocol === "https:") return "link";
  }
  if (!el.closest(".suggestion-chip,.welcome-action-tile,.chat-card,[data-role=assistant]")) return;
  const label = el.textContent?.toLowerCase() || "";
  for (const [pattern, name] of [
    [/scholar/, "scholarship"],
    [/fee|calculator/, "fees"],
    [/programme|course|program/, "programme"],
    [/counsell|call back|callback/, "callback"],
    [/hostel/, "hostel"],
    [/campus/, "campus"],
    [/placement/, "placement"],
  ] as const)
    if (pattern.test(label)) return name;
  if (el.matches(".suggestion-chip,.welcome-action-tile")) return "suggestion";
}

export function useEngagement(widget: boolean) {
  useEffect(() => {
    if (!trackingAllowed() || !crypto.randomUUID) return;
    const embedded = widget && window.parent !== window;
    let parent = "";
    try {
      parent = new URL(new URLSearchParams(location.search).get("host_page") || document.referrer).origin;
    } catch {
      /* no host */
    }
    let visible = !embedded,
      opened = false,
      method = widget ? "api" : "page";
    function send(kind: string, key?: string) {
      if (!trackingAllowed()) return;
      const a = currentAttribution();
      if (!a?.visit_id) return;
      const body = JSON.stringify({ events: [{ id: crypto.randomUUID(), kind, action: key, attribution: a }] });
      const deliver = () =>
        fetch(API_BASE + "/api/v1/engagement", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "omit",
          referrerPolicy: "no-referrer",
          keepalive: true,
          body,
        });
      void deliver().catch(() => (kind !== "heartbeat" ? deliver().catch(() => undefined) : undefined));
    }
    function sync() {
      if (visible && !document.hidden && !opened) {
        refreshVisit();
        opened = true;
        send("open", method);
        send("heartbeat");
      } else if (!visible && opened) {
        opened = false;
        send("close");
      }
    }
    function message(e: MessageEvent) {
      if (
        !embedded ||
        e.source !== window.parent ||
        e.origin !== parent ||
        e.data?.type !== "sru-buddy:visibility"
      )
        return;
      const { page, visit, placement, open, via } = e.data;
      if (
        typeof open !== "boolean" ||
        typeof placement !== "string" ||
        typeof visit !== "string" ||
        !/^[a-f0-9-]{36}$/i.test(visit) ||
        typeof page !== "string"
      )
        return;
      try {
        if (new URL(page).origin !== parent) return;
      } catch {
        return;
      }
      updateHost(page, visit, placement);
      visible = open;
      method = ["manual", "automatic", "greeting", "register"].includes(via) ? via : "api";
      sync();
    }
    function clicked(e: MouseEvent) {
      if (!visible || !e.isTrusted || !(e.target instanceof Element)) return;
      const name = action(e.target);
      if (name) {
        refreshVisit();
        send("click", name);
      }
    }
    function onInput(e: Event) {
      if (visible && e.isTrusted && e.target instanceof HTMLTextAreaElement) refreshVisit();
    }
    function onExit() {
      if (opened) {
        send("close");
        opened = false;
      }
    }
    window.addEventListener("pagehide", onExit);
    window.addEventListener("pageshow", sync);
    document.addEventListener("input", onInput, true);
    const start = window.setTimeout(sync, 0);
    const interval = window.setInterval(() => {
      if (opened && !document.hidden) send("heartbeat");
    }, 30000);
    window.addEventListener("message", message);
    document.addEventListener("click", clicked, true);
    document.addEventListener("visibilitychange", sync);
    return () => {
      clearTimeout(start);
      clearInterval(interval);
      window.removeEventListener("pagehide", onExit);
      window.removeEventListener("pageshow", sync);
      document.removeEventListener("input", onInput, true);
      window.removeEventListener("message", message);
      document.removeEventListener("click", clicked, true);
      document.removeEventListener("visibilitychange", sync);
    };
  }, [widget]);
}
