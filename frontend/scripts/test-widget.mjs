// Behavioural tests for public/widget.js in a minimal stubbed DOM.
//   npm run test:widget
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const WIDGET_CODE = fs.readFileSync(path.resolve("public/widget.js"), "utf8");

function makeElement(tag) {
  const listeners = new Map();
  const attrs = new Map();
  const children = [];
  const classSet = new Set();
  const styles = new Map();
  const el = {
    tagName: tag.toUpperCase(),
    id: "",
    type: "",
    textContent: "",
    src: "",
    title: "",
    alt: "",
    allow: "",
    parentNode: null,
    children,
    classList: {
      add: (c) => classSet.add(c),
      remove: (c) => classSet.delete(c),
      contains: (c) => classSet.has(c),
    },
    set className(v) {
      classSet.clear();
      String(v || "").split(/\s+/).filter(Boolean).forEach((c) => classSet.add(c));
    },
    get className() {
      return Array.from(classSet).join(" ");
    },
    style: {
      cssText: "",
      overflow: "",
      setProperty: (k, v) => styles.set(k, v),
      removeProperty: (k) => styles.delete(k),
      getPropertyValue: (k) => styles.get(k) || "",
    },
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => (attrs.has(k) ? attrs.get(k) : null),
    appendChild: (c) => {
      c.parentNode = el;
      children.push(c);
      return c;
    },
    removeChild: (c) => {
      const idx = children.indexOf(c);
      if (idx >= 0) children.splice(idx, 1);
      c.parentNode = null;
      return c;
    },
    attachShadow: () => el,
    addEventListener: (ev, fn) => {
      if (!listeners.has(ev)) listeners.set(ev, []);
      listeners.get(ev).push(fn);
    },
    dispatch: (ev, payload = {}) => {
      for (const fn of listeners.get(ev) || []) fn(payload);
    },
    focus: () => {},
  };
  return el;
}

function findByClass(root, cls) {
  const out = [];
  const walk = (node) => {
    if (node.classList && node.classList.contains(cls)) out.push(node);
    for (const c of node.children || []) walk(c);
  };
  walk(root);
  return out;
}

function mountWidget(attrs = {}, { innerWidth = 390, src = "https://university-ai-companion.vercel.app/widget.js" } = {}) {
  const winListeners = new Map();
  const docListeners = new Map();
  const vvListeners = new Map();
  const htmlEl = makeElement("html");
  const bodyEl = makeElement("body");
  bodyEl.style.overflow = "auto";
  const scriptEl = makeElement("script");
  scriptEl.src = src;
  for (const [k, v] of Object.entries(attrs)) scriptEl.setAttribute(k, v);

  const posted = [];
  const frameWindow = {
    postMessage: (data, origin) => posted.push({ data, origin }),
  };

  const viewportMetaEl = makeElement("meta");
  viewportMetaEl.setAttribute("name", "viewport");
  viewportMetaEl.setAttribute("content", "width=device-width, initial-scale=1");
  const doc = {
    currentScript: scriptEl,
    documentElement: htmlEl,
    body: bodyEl,
    createElement: (tag) => {
      const el = makeElement(tag);
      if (tag === "iframe") el.contentWindow = frameWindow;
      return el;
    },
    getElementsByTagName: () => [scriptEl],
    querySelector: (sel) => (sel === 'meta[name="viewport"]' ? viewportMetaEl : null),
    addEventListener: (ev, fn) => {
      if (!docListeners.has(ev)) docListeners.set(ev, []);
      docListeners.get(ev).push(fn);
    },
  };

  const win = {
    document: doc,
    location: { href: "https://sru.edu.in/admissions", hostname: "sru.edu.in", origin: "https://sru.edu.in" },
    innerWidth,
    visualViewport: {
      height: 520,
      offsetTop: 12,
      addEventListener: (ev, fn) => {
        if (!vvListeners.has(ev)) vvListeners.set(ev, []);
        vvListeners.get(ev).push(fn);
      },
    },
    addEventListener: (ev, fn) => {
      if (!winListeners.has(ev)) winListeners.set(ev, []);
      winListeners.get(ev).push(fn);
    },
    URL,
    setTimeout,
    clearTimeout,
    sessionStorage: { getItem: () => "1", setItem: () => {} },
  };
  win.window = win;

  vm.runInNewContext(WIDGET_CODE, win, { filename: "widget.js" });

  return {
    win,
    htmlEl,
    bodyEl,
    posted,
    frameWindow,
    emitWin: (ev, payload) => (winListeners.get(ev) || []).forEach((fn) => fn(payload)),
    emitVV: (ev, payload = {}) => (vvListeners.get(ev) || []).forEach((fn) => fn(payload)),
    host: htmlEl.children.find((c) => c.id === "sru-buddy-widget"),
  };
}

let passed = 0;
function ok(cond, msg) {
  assert.ok(cond, msg);
  passed++;
}

// 1. Empty data-label omits tooltip cleanly; non-empty label renders it
const hiddenLabel = mountWidget({ "data-label": "" });
ok(findByClass(hiddenLabel.host, "tooltip").length === 0, "Empty data-label renders no tooltip");

const customLabel = mountWidget({ "data-label": "Chat with admissions" });
const tips = findByClass(customLabel.host, "tooltip");
ok(tips.length === 1 && tips[0].textContent === "Chat with admissions", "Custom data-label renders tooltip");

// 2. The launcher opens the chat without asking the frame to register.
const reg = mountWidget();
const regBtn = findByClass(reg.host, "register-btn")[0];
regBtn.dispatch("click", { stopPropagation: () => {} });
ok(reg.posted.length === 0, "Chat opens without sending a registration event");

reg.emitWin("message", {
  origin: "https://university-ai-companion.vercel.app",
  source: {},
  data: { type: "sru-buddy:ready" },
});
ok(reg.posted.length === 0, "Spoofed message source cannot request registration");

reg.emitWin("message", {
  origin: "https://university-ai-companion.vercel.app",
  source: reg.frameWindow,
  data: { type: "sru-buddy:ready" },
});
ok(
  findByClass(reg.host, "panel")[0].classList.contains("open") && !reg.posted.some((m) => m.data.type === "sru-buddy:register"),
  "The chat stays open without a form after the iframe becomes ready",
);

// 3. Mobile viewport sets height/top + locks background scroll; resize >768 clears both and restores overflow
const panel = findByClass(reg.host, "panel")[0];
reg.emitVV("resize");
ok(panel.style.getPropertyValue("height") === "520px", "Mobile visualViewport sets inline height");
ok(panel.style.getPropertyValue("top") === "12px", "Mobile visualViewport sets inline top");
ok(reg.bodyEl.style.overflow === "hidden", "Mobile open locks body scroll");

reg.win.innerWidth = 1024;
reg.emitWin("resize");
ok(panel.style.getPropertyValue("height") === "", "Desktop resize clears inline height");
ok(panel.style.getPropertyValue("top") === "", "Desktop resize clears inline top");
ok(reg.bodyEl.style.overflow === "auto", "Desktop resize restores previous body overflow");

// 4. Verified sru-buddy:close closes panel and ignores spoofed close
reg.win.SRUBuddy.open();
reg.emitWin("message", {
  origin: "https://university-ai-companion.vercel.app",
  source: {},
  data: { type: "sru-buddy:close" },
});
ok(panel.classList.contains("open"), "Close message from non-frame source is ignored");
reg.emitWin("message", {
  origin: "https://university-ai-companion.vercel.app",
  source: reg.frameWindow,
  data: { type: "sru-buddy:close" },
});
ok(!panel.classList.contains("open"), "Close message from frame closes panel");

// 5. The widget opens the chat from whichever host serves widget.js (Vercel today, a Render static site or a custom
//    domain after a move), and trusts messages from that host only.
function findIframe(node) {
  if (node.tagName === "IFRAME") return node;
  for (const c of node.children || []) {
    const hit = findIframe(c);
    if (hit) return hit;
  }
  return null;
}
const RENDER_HOST = "https://srubuddy.onrender.com";
const moved = mountWidget({}, { src: `${RENDER_HOST}/widget.js` });
moved.win.SRUBuddy.open();
const movedFrame = findIframe(moved.host);
ok(movedFrame && movedFrame.src.startsWith(`${RENDER_HOST}/?mode=widget`), "Chat opens from the host that served widget.js");
{
  // Dec 2026 (Admin > Leads > Captured): the iframe link carries the page the widget sits on (origin, path and
  // campaign tags only) so a lead records where the student was.
  const src = new URL(movedFrame.src);
  ok(src.searchParams.get("mode") === "widget", "The widget link keeps mode=widget");
  ok(src.searchParams.get("host_page") === "https://sru.edu.in/admissions", "The widget link carries the host page");
  ok(!src.searchParams.has("host_ref"), "No referrer is sent when the page has none");
}
{
  const tagged = mountWidget({}, { src: `${RENDER_HOST}/widget.js` });
  tagged.win.location.href = "https://sru.edu.in/admissions/btech?utm_source=google&utm_campaign=ug2027&phone=9876543210#apply";
  tagged.win.document.referrer = "https://www.google.com/search?q=sru+admissions";
  tagged.win.SRUBuddy.open();
  const page = new URL(findIframe(tagged.host).src);
  ok(
    page.searchParams.get("host_page") === "https://sru.edu.in/admissions/btech?utm_source=google&utm_campaign=ug2027",
    "Campaign tags are kept; other query values and the #fragment are dropped",
  );
  ok(page.searchParams.get("host_ref") === "https://www.google.com/search", "The referrer keeps only origin and path");
  ok(!findIframe(tagged.host).src.includes("9876543210"), "Personal query values never reach the iframe link");
}
moved.win.SRUBuddy.close();
moved.win.SRUBuddy.open();
moved.emitWin("message", { origin: "https://evil.example.com", source: moved.frameWindow, data: { type: "sru-buddy:close" } });
ok(movedFrame && findByClass(moved.host, "panel")[0].classList.contains("open"), "A message from another site is ignored");
moved.emitWin("message", { origin: RENDER_HOST, source: moved.frameWindow, data: { type: "sru-buddy:close" } });
ok(!findByClass(moved.host, "panel")[0].classList.contains("open"), "The new host's own frame can close the panel");

// 6. Launcher UX (v3.2.0)
ok(Array.from(WIDGET_CODE).every(ch => ch.charCodeAt(0) < 128), "widget.js is plain ASCII (no garbled characters when served without a charset)");
const ux = mountWidget();
const uxReg = findByClass(ux.host, "register-btn")[0];
ok(uxReg.textContent === "Ask SRU Buddy" && uxReg.children.length === 0, "Chat label uses a single text node: \"Ask SRU Buddy\"");
ok(uxReg.getAttribute("aria-label").startsWith("Ask SRU Buddy"), "Accessible name starts with the visible label");
const uxLauncher = findByClass(ux.host, "launcher")[0];
ok(findByClass(uxLauncher, "x").length === 1, "The bubble carries a close (x) icon for the open state");
ux.win.SRUBuddy.open();
ok(uxLauncher.classList.contains("is-open"), "Opening the chat switches the bubble to its close state");
ok(uxLauncher.getAttribute("aria-label") === "Close SRU Buddy", "…and its label says so");
ux.win.SRUBuddy.close();
ok(!uxLauncher.classList.contains("is-open"), "Closing the chat restores the logo");
const styleText = findByClass(ux.host, "launcher-cluster").length && ux.host.children.find((c) => c.tagName === "STYLE").textContent;
ok(/animation:sruPulse [^;}]* 3[;}]/.test(styleText), "The bubble pulses three times, not forever");
ok(!/infinite/.test(styleText), "Nothing on the host page animates forever");
ok(/\.has-greet \.tooltip\{display:none\}/.test(styleText), "The greeting hides the label: one call-out at a time");
ok(/prefers-reduced-motion:reduce\)\{[^}]*animation:none/.test(styleText), "Reduced-motion visitors get no animation");

// 11 Dec (phone on sru.edu.in): with the keyboard open the page showed below the panel. The panel follows the
// visible area when the chat input gains or loses focus, and again once the keyboard animation has settled.
const kb = mountWidget();
const kbPanel = findByClass(kb.host, "panel")[0];
kb.win.SRUBuddy.open();
const kbFrame = findByClass(kb.host, "panel")[0].children.find((c) => c.tagName === "IFRAME");
kb.win.visualViewport.height = 300;
kb.win.visualViewport.offsetTop = 40;
kb.emitWin("message", { origin: "https://university-ai-companion.vercel.app", source: {}, data: { type: "sru-buddy:keyboard" } });
ok(kbPanel.style.getPropertyValue("height") !== "300px", "A keyboard message from another source is ignored");
kb.emitWin("message", {
  origin: "https://university-ai-companion.vercel.app",
  source: kbFrame ? kbFrame.contentWindow : kb.frameWindow,
  data: { type: "sru-buddy:keyboard" },
});
ok(kbPanel.style.getPropertyValue("height") === "300px", "Keyboard opening: the panel fits the space above it");
ok(kbPanel.style.getPropertyValue("top") === "40px", "…from the top of the visible area");
ok(kbPanel.style.getPropertyValue("bottom") === "auto", "…with bottom released, so nothing stretches it");
kb.win.visualViewport.height = 280; // the phone reports the final size late, without another event
await new Promise((r) => setTimeout(r, 450));
ok(kbPanel.style.getPropertyValue("height") === "280px", "A late final keyboard size is picked up once it settles");
kb.win.SRUBuddy.close();
ok(kbPanel.style.getPropertyValue("bottom") === "", "Closing the chat clears the fitted size");
await new Promise((r) => setTimeout(r, 800)); // let the remaining settle timers run against the closed panel
ok(kbPanel.style.getPropertyValue("height") === "", "Settle timers after closing leave the panel alone");

// v4.20.7 (Brave on Android, 12 Dec): a strip of the page still showed between the chat and the keyboard.
// (1) While the chat is open on a phone the page asks Chromium browsers to shrink above the keyboard
// (interactive-widget=resizes-content) and gets its own viewport setting back on close.
const vp = mountWidget();
const vpMeta = vp.win.document.querySelector('meta[name="viewport"]');
vp.win.SRUBuddy.open();
ok(/interactive-widget=resizes-content/.test(vpMeta.getAttribute("content")), "Open on a phone: the keyboard resizes the page");
ok(vpMeta.getAttribute("content").startsWith("width=device-width, initial-scale=1"), "…keeping the page's own viewport setting");
vp.win.SRUBuddy.close();
ok(vpMeta.getAttribute("content") === "width=device-width, initial-scale=1", "Close: the page's viewport setting is restored exactly");
// (2) When the page already ends where the visible area ends, the panel fills the page and the browser places its
// edges, even if visualViewport reports the space a toolbar short (Brave).
vp.win.innerHeight = 360;
vp.win.visualViewport.height = 304;
vp.win.visualViewport.offsetTop = 0;
vp.win.SRUBuddy.open();
const vpPanel = findByClass(vp.host, "panel")[0];
ok(vpPanel.style.getPropertyValue("top") === "0px" && vpPanel.style.getPropertyValue("bottom") === "0px",
  "Page already ends at the keyboard: the panel fills it from top to bottom");
ok(vpPanel.style.getPropertyValue("height") === "auto", "…with no height taken from a short visualViewport");
// …but with the keyboard over the page (Chrome's default), the panel still fits the visible area above it
vp.win.innerHeight = 760;
vp.emitVV("resize");
ok(vpPanel.style.getPropertyValue("height") === "304px", "Keyboard over the page: the panel fits the visible area");
vp.win.SRUBuddy.close();
// (3) A white sheet sits behind the open chat on phones, so the page can never show around it
const vpStyle = vp.host.children.find((c) => c.tagName === "STYLE").textContent;
ok(findByClass(vp.host, "backdrop").length === 1, "A backdrop element exists behind the panel");
ok(/\.open-mobile \.backdrop\{display:block;position:fixed[^}]*background:#fff/.test(vpStyle), "…shown in white on phones while the chat is open");
ok(/\.backdrop\{display:none\}/.test(vpStyle), "…and hidden otherwise");

// (4) 15 Dec 2026: on phones the chat fills the screen at the highest z-index, so every pop-up opened from it must
// sit at that z-index too (later in the page = on top). At 1000-1200 the fee calculator and the "Preview application"
// preview opened unseen behind the chat and every tap landed on the chat underneath.
const chatCss = fs.readFileSync(path.resolve("src/pages/ChatPage.css"), "utf8");
const phoneTop = chatCss.match(/((?:\.[\w-]+,\s*)*\.[\w-]+)\s*\{\s*z-index:\s*2147483647\s*!important;\s*\}/g) || [];
for (const overlay of ["scholarship-modal-backdrop", "share-modal-backdrop", "lead-modal-backdrop", "ap-backdrop"]) {
  const onTop = phoneTop.some((rule) => rule.split("{")[0].split(",").map((sel) => sel.trim()).includes(`.${overlay}`));
  ok(onTop, `On phones .${overlay} sits above the full-screen chat`);
}

console.log(`widget: all ${passed} checks passed.`);
