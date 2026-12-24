/*!
 * SRU Buddy chat widget (v3.2.0: the official sru.edu.in look)
 *
 * Add SRU Buddy to any web page (for example the SR University admission page) with ONE line,
 * just before </body>:
 *
 *   <script src="https://srubuddy.onrender.com/widget.js" defer><\/script>
 *
 * The chat opens from the same site that serves this file, so after moving the app to another host (a Render
 * static site or a custom domain, docs/81) only the address in the tag changes.
 *
 * Optional settings on the same tag:
 *   data-position="left"            bubble on the left (default: right)
 *   data-color="#194F90"            bubble colour (default: the SRU logo blue)
 *   data-label="Ask SRU Buddy"      label above the bubble on wide screens ("" hides it)
 *   data-greeting="Hi! ..."         the small greeting shown once per visit ("" turns it off)
 *   data-placement="sru-srbuddy-widget"  stable placement name in Sources & reports
 *   data-api-base="https://api.example.org"   override the built-in API origin for launcher events
 *   data-tracking="false"           suppress widget engagement events
 *   data-open="true"                open the chat straight away
 *
 * From the page's own JavaScript: window.SRUBuddy.open(), .close(), .toggle().
 *
 * The chat itself is the same SRU Buddy app (same answers, same fee calculator, same knowledge),
 * opened in compact "widget" mode, so every improvement to the website reaches the widget too.
 * The chat iframe waits for the student to show interest (hover / focus / tap), so the host page
 * stays fast.
 */
(function () {
  "use strict";
  if (window.SRUBuddy && window.SRUBuddy.__loaded) return;

  // Used only when this file is served from a host that is not the chat app (for example a copy on sru.edu.in).
  // Otherwise the chat opens from the site that served this file.
  var PROD_BASE = "https://srubuddy.onrender.com";
  var script =
    document.currentScript ||
    (function () {
      var all = document.getElementsByTagName("script");
      for (var i = all.length - 1; i >= 0; i--) {
        if (/widget\.js(\?|$)/.test(all[i].src)) return all[i];
      }
      return null;
    })();
  var opt = function (name, fallback) {
    var v = script && script.getAttribute("data-" + name);
    return v === null || v === undefined ? fallback : v;
  };
  var base = opt("host", (function () {
    if (script && script.src) {
      try {
        var origin = new URL(script.src, location.href).origin;
        if (origin && origin !== "null" && origin.indexOf("sru.edu.in") === -1) {
          return origin;
        }
      } catch (_e) { void _e; }
    }
    if (typeof location !== "undefined") {
      if (location.hostname === "localhost" || location.hostname === "127.0.0.1" || /(vercel\.app|onrender\.com)$/.test(location.hostname)) {
        return location.origin;
      }
    }
    return PROD_BASE;
  })());
  var side = opt("position", "right") === "left" ? "left" : "right";
  var rawColor = opt("color", "#194F90");
  var color = /^#(?:[0-9a-fA-F]{3}){1,2}$/.test(rawColor) ? rawColor : "#194F90";
  function tint(alpha) {
    var h = color.slice(1);
    if (h.length === 3) h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
    var n = parseInt(h, 16);
    return "rgba(" + ((n >> 16) & 255) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + alpha + ")";
  }
  var other = side === "left" ? "right" : "left";
  var rawLabel = opt("label", "Ask SRU Buddy");
  var label = rawLabel ? String(rawLabel).replace(/^\s+|\s+$/g, "") : "";
  var greeting = opt("greeting", "Hi! Questions about admissions 2027-28? Ask me.");
  var startOpen = opt("open", "false") === "true";
  var rawAppUrl = opt("app-url", base + "/?mode=widget");
  var appUrl = (function () {
    try {
      var u = new URL(rawAppUrl, base);
      if (
        u.protocol === "https:" ||
        (u.protocol === "http:" && (u.hostname === "localhost" || u.hostname === "127.0.0.1"))
      ) {
        return u.href;
      }
    } catch (_e) { void _e; }
    return base + "/?mode=widget";
  })();
  // Where the student is (Dec 2026, Admin > Leads > Captured): the chat runs in an iframe that cannot read this page,
  // so the page address goes along in the iframe link. Only the origin, path and campaign (utm_*) tags are sent; other
  // query values can hold personal data.
  var UTM_KEYS = ["utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content"];
  function cleanLink(raw) {
    try {
      var u = new URL(String(raw || ""));
      if (u.protocol !== "http:" && u.protocol !== "https:") return "";
      var keep = [];
      for (var i = 0; i < UTM_KEYS.length; i++) {
        var v = u.searchParams.get(UTM_KEYS[i]);
        if (v) keep.push(UTM_KEYS[i] + "=" + encodeURIComponent(v.slice(0, 150)));
      }
      return (u.origin + u.pathname + (keep.length ? "?" + keep.join("&") : "")).slice(0, 1000);
    } catch (_e) {
      void _e;
      return "";
    }
  }
  function frameUrl() {
    try {
      var u = new URL(appUrl, base);
      var page = cleanLink(location.href);
      var ref = cleanLink(document.referrer);
      if (page) u.searchParams.set("host_page", page);
      if (ref) u.searchParams.set("host_ref", ref);
      return u.href;
    } catch (_e) {
      void _e;
      return appUrl;
    }
  }
  var targetOrigin = (function () {
    try {
      return new URL(appUrl, base).origin;
    } catch (_e) {
      void _e;
      return base;
    }
  })();

  var host = document.createElement("div");
  host.id = "sru-buddy-widget";
  host.style.cssText = "position:fixed;z-index:2147483000;bottom:0;" + side + ":0;width:0;height:0;";
  var root = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;

  // Design notes (v3.2.0): one call-out at a time (the greeting hides the label), motion that stops (the bubble
  // pulses three times, the label does not float), a Register button that reads in one line at 13px with a 44px
  // tap target on phones, a close (x) state on the bubble while the chat is open, and nothing that moves for
  // visitors who ask for reduced motion.
  var edge = "max(20px,env(safe-area-inset-" + side + ",20px))";
  var bottom = "max(20px,env(safe-area-inset-bottom,20px))";
  var css =
    ":host{all:initial}" +
    "*{box-sizing:border-box;font-family:Inter,system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}" +
    ".launcher-cluster{position:fixed;bottom:" + bottom + ";" + side + ":" + edge + ";display:flex;align-items:center;gap:12px;" +
    "flex-direction:" + (side === "left" ? "row-reverse" : "row") + ";z-index:2147483000;-webkit-tap-highlight-color:transparent;touch-action:manipulation}" +
    ".register-btn{background:#297DE5;color:#fff;border:0;border-radius:8px;min-height:40px;padding:0 16px;font-size:13px;font-weight:600;letter-spacing:.01em;" +
    "white-space:nowrap;cursor:pointer;box-shadow:0 2px 8px rgba(15,15,17,.16);transition:background-color .15s ease,transform .15s ease;user-select:none}" +
    ".register-btn:hover{background:#1F6BCB}.register-btn:active{transform:scale(.97)}" +
    ".register-btn:focus-visible{outline:2px solid #0F0F11;outline-offset:2px}" +
    ".launcher{position:relative;border:0;background:none;padding:0;cursor:pointer;display:flex;align-items:center;justify-content:center;user-select:none;-webkit-tap-highlight-color:transparent;touch-action:manipulation}" +
    ".launcher .dot{position:relative;width:62px;height:62px;border-radius:50%;background:" + color + ";border:3px solid #fff;display:flex;align-items:center;" +
    "justify-content:center;box-shadow:0 4px 14px rgba(15,15,17,.22);transition:transform .15s ease;" +
    "animation:sruPulse 2.4s ease-out 1s 3}" +
    "@keyframes sruPulse{0%{box-shadow:0 0 0 0 " + tint(0.45) + ",0 4px 14px rgba(15,15,17,.22)}70%{box-shadow:0 0 0 12px " + tint(0) + ",0 4px 14px rgba(15,15,17,.22)}100%{box-shadow:0 0 0 0 " + tint(0) + ",0 4px 14px rgba(15,15,17,.22)}}" +
    ".launcher:hover .dot{transform:scale(1.05)}.launcher:active .dot{transform:scale(.96)}" +
    ".launcher .dot img{width:100%;height:100%;border-radius:50%;object-fit:cover;display:block}" +
    // The close (x) drawn with two bars, shown instead of the logo while the chat is open.
    ".launcher .x{display:none;position:relative;width:22px;height:22px}" +
    ".launcher .x::before,.launcher .x::after{content:'';position:absolute;left:10px;top:1px;width:2.5px;height:20px;border-radius:2px;background:#fff}" +
    ".launcher .x::before{transform:rotate(45deg)}.launcher .x::after{transform:rotate(-45deg)}" +
    ".launcher.is-open .dot{animation:none}.launcher.is-open .dot img{display:none}.launcher.is-open .x{display:block}" +
    ".tooltip{position:absolute;bottom:calc(100% + 10px);" + side + ":0;background:#fff;color:#0F0F11;font-size:12px;font-weight:600;padding:6px 10px;border-radius:6px;" +
    "box-shadow:0 2px 10px rgba(15,15,17,.12);border:1px solid #E4E6EB;white-space:nowrap;pointer-events:none;z-index:2}" +
    ".tooltip::after{content:'';position:absolute;top:100%;" + side + ":24px;border-width:5px;border-style:solid;border-color:#fff transparent transparent transparent}" +
    ".launcher.is-open .tooltip,.has-greet .tooltip{display:none}.launcher-cluster.has-dup-label .tooltip{display:none}.launcher-cluster.is-open .register-btn{display:none}" +
    ".launcher:focus-visible{outline:none}.launcher:focus-visible .dot{outline:3px solid #297DE5;outline-offset:3px}" +
    ".greet{position:fixed;bottom:calc(" + bottom + " + 76px);" + side + ":" + edge + ";max-width:min(300px,calc(100vw - 40px));background:#fff;color:#0F0F11;font-size:14px;" +
    "line-height:1.45;padding:12px 40px 12px 14px;border-radius:10px;border:1px solid #E4E6EB;border-" + other + ":3px solid " + color + ";box-shadow:0 6px 20px rgba(15,15,17,.14);cursor:pointer;z-index:2147483000;" +
    "animation:sruIn .2s ease-out}" +
    ".greet button{position:absolute;top:4px;right:4px;width:32px;height:32px;border:0;border-radius:6px;background:none;font-size:20px;line-height:1;color:#5D5E6C;" +
    "cursor:pointer;display:flex;align-items:center;justify-content:center}" +
    ".greet button:hover{background:#F1F3F6;color:#0F0F11}.greet button:focus-visible{outline:2px solid #297DE5;outline-offset:1px}" +
    ".panel{position:fixed;bottom:calc(" + bottom + " + 74px);" + side + ":" + edge + ";width:420px;max-width:calc(100vw - 32px);height:min(720px,calc(100dvh - 110px));" +
    "background:#fff;border:1px solid #E4E6EB;border-radius:12px;overflow:hidden;box-shadow:0 16px 40px rgba(15,15,17,.16);display:none;z-index:2147483001}" +
    ".backdrop{display:none}" +
    ".panel.open{display:block;animation:sruIn .18s ease-out}.panel iframe{width:100%;height:100%;border:0;display:block;background:#fff}" +
    "@keyframes sruIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}" +
    "@media (max-width:768px){" +
    ".panel{left:0!important;right:0!important;bottom:0!important;top:0!important;width:100%!important;width:100vw!important;height:100%!important;height:100dvh!important;height:-webkit-fill-available!important;max-width:none!important;max-height:none!important;border-radius:0!important;border:none!important;box-shadow:none!important;margin:0!important}" +
    ".panel.open{animation-name:sruFade}" +
    "@keyframes sruFade{from{opacity:0}to{opacity:1}}" +
    ".launcher-cluster{bottom:max(16px,env(safe-area-inset-bottom,16px));" + side + ":max(16px,env(safe-area-inset-" + side + ",16px));gap:10px}" +
    ".register-btn{min-height:44px;padding:0 14px}" +
    ".launcher .dot{width:58px;height:58px}" +
    // Phones: the greeting introduces the bubble once; a permanent label would cover the page.
    ".tooltip{display:none}" +
    ".greet{bottom:calc(max(16px,env(safe-area-inset-bottom,16px)) + 70px);" + side + ":max(16px,env(safe-area-inset-" + side + ",16px))}" +
    ".open-mobile .launcher-cluster,.open-mobile .greet{display:none!important}" +
    // v4.20.7: a white sheet behind the open chat, larger than the screen, so the page can never show around the
    // chat (some browsers, e.g. Brave on Android, report the space above the keyboard a little short).
    ".open-mobile .backdrop{display:block;position:fixed;left:0;right:0;top:-50vh;bottom:-50vh;background:#fff;z-index:2147483000}}" +
    "@media (prefers-reduced-motion:reduce){.launcher .dot,.register-btn{transition:none;animation:none}.panel.open,.greet{animation:none}}";

  var style = document.createElement("style");
  style.textContent = css;
  root.appendChild(style);

  var wrap = document.createElement("div");
  root.appendChild(wrap);

  var cluster = document.createElement("div");
  cluster.className = label === "Ask SRU Buddy" ? "launcher-cluster has-dup-label" : "launcher-cluster";

  var regBtn = document.createElement("button");
  regBtn.className = "register-btn";
  regBtn.type = "button";
  regBtn.setAttribute("aria-label", "Ask SRU Buddy");
  regBtn.textContent = "Ask SRU Buddy";

  var launcher = document.createElement("button");
  launcher.className = "launcher";
  launcher.type = "button";
  launcher.setAttribute("aria-label", "Open SRU Buddy, your AI University Companion at SR University");
  launcher.setAttribute("aria-expanded", "false");
  launcher.setAttribute("aria-controls", "sru-buddy-panel");

  var dotSpan = document.createElement("span");
  dotSpan.className = "dot";

  var logoImg = document.createElement("img");
  logoImg.alt = "";
  logoImg.src = base + "/sru-buddy-tiger.webp";

  dotSpan.appendChild(logoImg);
  var closeIcon = document.createElement("span");
  closeIcon.className = "x";
  closeIcon.setAttribute("aria-hidden", "true");
  dotSpan.appendChild(closeIcon);
  if (label) {
    var tooltip = document.createElement("div");
    tooltip.className = "tooltip";
    tooltip.textContent = label;
    launcher.appendChild(tooltip);
  }
  launcher.appendChild(dotSpan);

  cluster.appendChild(regBtn);
  cluster.appendChild(launcher);
  wrap.appendChild(cluster);

  var backdrop = document.createElement("div");
  backdrop.className = "backdrop";
  backdrop.setAttribute("aria-hidden", "true");
  wrap.appendChild(backdrop);

  var panel = document.createElement("div");
  panel.className = "panel";
  panel.id = "sru-buddy-panel";
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", "SRU Buddy chat");
  wrap.appendChild(panel);

  var frame = null;
  var frameReady = false;

  function postToFrame(msg) {
    if (!frame || !frame.contentWindow) return false;
    try {
      frame.contentWindow.postMessage(msg, targetOrigin);
      return true;
    } catch (_e) {
      void _e;
      return false;
    }
  }

  function load() {
    if (frame) return;
    frameReady = false;
    frame = document.createElement("iframe");
    frame.title = "SRU Buddy, your AI University Companion at SR University";
    frame.src = frameUrl();
    // web-share: "Share fee card" can open the phone's share sheet from inside the widget; allow-downloads: the
    // "Download fee card" fallback works too (v4.17.1)
    frame.allow = "microphone; clipboard-write; web-share";
    // allow-popups-to-escape-sandbox: a link the student opens (a YouTube video, the apply page) opens as a normal
    // tab. Without it the new tab inherits this sandbox, and sites that send Cross-Origin-Opener-Policy (YouTube)
    // refuse to load in it: Chrome shows "www.youtube.com is blocked".
    frame.setAttribute("sandbox", "allow-scripts allow-same-origin allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads");
    frame.setAttribute("loading", "eager");
    frame.addEventListener("load", function () {
      if (!frameReady) postToFrame({ type: "sru-buddy:ping" });
    });
    panel.appendChild(frame);
  }

  var greet = null;
  function hideGreeting() {
    if (greet && greet.parentNode) greet.parentNode.removeChild(greet);
    greet = null;
    wrap.classList.remove("has-greet");
    try {
      sessionStorage.setItem("sru_buddy_greeted", "1");
    } catch (_e) {
      void _e;
      /* storage blocked: fine */
    }
  }

  var isOpen = false;
  var scrollLocked = false;
  var prevBodyOverflow = "";
  var prevHtmlOverflow = "";

  function lockScroll() {
    if (scrollLocked) return;
    scrollLocked = true;
    try {
      prevHtmlOverflow = document.documentElement ? document.documentElement.style.overflow : "";
      prevBodyOverflow = document.body ? document.body.style.overflow : "";
      if (document.documentElement) document.documentElement.style.overflow = "hidden";
      if (document.body) document.body.style.overflow = "hidden";
    } catch (_e) { void _e; }
  }

  function unlockScroll() {
    if (!scrollLocked) return;
    scrollLocked = false;
    try {
      if (document.documentElement) document.documentElement.style.overflow = prevHtmlOverflow;
      if (document.body) document.body.style.overflow = prevBodyOverflow;
    } catch (_e) { void _e; }
  }

  function clearPanelVV() {
    panel.style.removeProperty("height");
    panel.style.removeProperty("top");
    panel.style.removeProperty("bottom");
  }

  // Phones: the panel covers exactly the visible part of the page (the visual viewport), so with the keyboard
  // open it ends right above the keyboard and none of the page shows below it. Top and height are set together
  // and bottom is released, so the browser never stretches or clips the panel.
  //
  // v4.20.7: when the page itself already ends at the keyboard (the keyboard resized the page, or there is no
  // keyboard), the panel simply fills the page from top to bottom and the browser places its edges. Some browsers
  // (Brave on Android) report the visual viewport about one toolbar short, which left a strip of the page between
  // the chat and the keyboard; the browser's own layout has no such error.
  function syncPanelVV() {
    if (isOpen && window.innerWidth <= 768) {
      lockScroll();
      setResizesContent(true);
      var vv = window.visualViewport;
      if (vv) {
        var vvHeight = Math.round(vv.height);
        var vvTop = Math.max(0, Math.round(vv.offsetTop || 0));
        var pageHeight = window.innerHeight;
        if (vvTop <= 1 && pageHeight >= vvHeight && pageHeight - vvHeight <= 80) {
          panel.style.setProperty("top", "0px", "important");
          panel.style.setProperty("bottom", "0px", "important");
          panel.style.setProperty("height", "auto", "important");
        } else {
          panel.style.setProperty("top", vvTop + "px", "important");
          panel.style.setProperty("bottom", "auto", "important");
          panel.style.setProperty("height", vvHeight + "px", "important");
        }
      }
    } else {
      clearPanelVV();
      unlockScroll();
      setResizesContent(false);
    }
  }

  // v4.20.7: while the chat is open on a phone, ask Chromium browsers (Chrome, Brave, Edge, Samsung Internet) to
  // shrink the page above the keyboard ("interactive-widget=resizes-content"), the layout chat apps use, so the chat
  // ends exactly at the keyboard. The page's own viewport setting is restored when the chat closes. Other browsers
  // ignore the key; the visual viewport sizing above still covers them.
  var viewportMeta = null;
  var viewportBefore = null;
  function setResizesContent(on) {
    try {
      if (on) {
        if (viewportBefore !== null) return;
        viewportMeta = document.querySelector('meta[name="viewport"]');
        if (!viewportMeta) return;
        var content = viewportMeta.getAttribute("content") || "";
        if (/interactive-widget/i.test(content)) return;
        viewportBefore = content;
        viewportMeta.setAttribute("content", (content ? content + ", " : "") + "interactive-widget=resizes-content");
      } else if (viewportBefore !== null) {
        if (viewportMeta) viewportMeta.setAttribute("content", viewportBefore);
        viewportBefore = null;
      }
    } catch (_e) { void _e; }
  }

  // The keyboard opens and closes with an animation, and some phones report its final size late (or only once
  // the animation has ended): fit now and again a little later.
  var settleTimers = [];
  function syncPanelSoon() {
    syncPanelVV();
    for (var i = 0; i < settleTimers.length; i++) clearTimeout(settleTimers[i]);
    settleTimers = [120, 350, 700].map(function (ms) {
      return setTimeout(syncPanelVV, ms);
    });
  }

  // First-party per-visit identifier. No student session IDs in URLs or host scripts.
  var via = "api", visitId, lastVisit = 0, lastPage = "";
  var placement = opt("placement", "sru-srbuddy-widget");
  var analytics = opt("api-base", "__SRU_ANALYTICS_API__");
  var trackingEnabled = "__SRU_ANALYTICS_ENABLED__";
  function tracking() {
    try { if (sessionStorage.getItem("university_ai_admin_key")) return false; } catch (_e) { void _e; }
    return trackingEnabled !== "false" && opt("tracking","true") !== "false" && window.crypto && window.crypto.randomUUID &&
        !/bot\b|crawler|spider/i.test(window.navigator.userAgent) &&
        !window.navigator.globalPrivacyControl && window.navigator.doNotTrack !== "1";
  }
  function visit() {
    try {
      var saved = (sessionStorage.getItem("sru_widget_visit") || "").split("|");
      if (saved[0]) { visitId = saved[0]; lastVisit = Number(saved[1]); }
    } catch (_e) { void _e; }
    if (!visitId || Date.now()-lastVisit >= 1800000) visitId = window.crypto.randomUUID();
    lastVisit = Date.now();
    try { sessionStorage.setItem("sru_widget_visit", visitId+"|"+lastVisit); } catch (_e) { void _e; }
    return visitId;
  }
  function visibility() {
    lastPage = location.href;
    if (frameReady && tracking()) postToFrame({ type:"sru-buddy:visibility", open:!!isOpen, via:via,
      visit:visit(), page:cleanLink(location.href), placement:placement });
  }
  function record(kind) {
    if (!tracking() || !analytics || analytics.charAt(0)==="_" || !window.fetch) return;
    var page = cleanLink(location.href);
    var a = {page_url:page,channel:"widget",placement:placement,visit_id:visit(),referrer:cleanLink(document.referrer)};
    if (page) UTM_KEYS.forEach(function(k){a[k]=new URL(page).searchParams.get(k);});
    window.fetch(analytics+"/api/v1/engagement",{method:"POST",credentials:"omit",referrerPolicy:"no-referrer",
      headers:{"Content-Type":"application/json"},keepalive:true,
      body:JSON.stringify({events:[{id:window.crypto.randomUUID(),kind:kind,attribution:a}]})}).catch(function(){});
  }
  function open(source) {
    if (isOpen) return;
    via = typeof source === "string" ? source : "api";
    if (via === "manual" || via === "register" || via === "greeting") record("launcher");

    load();
    hideGreeting();
    isOpen = true;
    visibility();
    panel.classList.add("open");
    wrap.classList.add("open-mobile");
    launcher.classList.add("is-open");
    cluster.classList.add("is-open");
    launcher.setAttribute("aria-expanded", "true");
    launcher.setAttribute("aria-label", "Close SRU Buddy");
    syncPanelVV();
    setTimeout(focusChat, 50);
  }
  // Only a loaded chat gets the keyboard (Dec 2026). While the frame still changes from the empty page to the chat,
  // Chrome can end up with two pages that both think they have it: the student clicks in the box, sees the cursor,
  // and the letters go to the website behind. The chat's first "ready" calls this again.
  function focusChat() {
    var at = document.activeElement;
    if (!isOpen || !frameReady || root.activeElement === frame) return;
    if (at && at !== host && at !== document.body) return;       // they are already typing somewhere on the website
    try { frame.focus(); } catch (_e) { void _e; }
  }
  function close() {
    isOpen = false;
    visibility();
    panel.classList.remove("open");
    wrap.classList.remove("open-mobile");
    launcher.classList.remove("is-open");
    cluster.classList.remove("is-open");
    clearPanelVV();
    unlockScroll();
    setResizesContent(false);
    launcher.setAttribute("aria-expanded", "false");
    launcher.setAttribute("aria-label", "Open SRU Buddy, your AI University Companion at SR University");
    launcher.focus();
  }
  function toggle() {
    if (isOpen) close();
    else open("manual");
  }

  launcher.addEventListener("click", toggle);
  regBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    load();
    open("register");
  });
  // Start loading as soon as the student shows interest: the chat is ready when they click.
  ["pointerenter", "focus", "touchstart"].forEach(function (ev) {
    launcher.addEventListener(ev, load, { passive: true, once: true });
    regBtn.addEventListener(ev, load, { passive: true, once: true });
  });
  document.addEventListener("keydown", function (e) {
    if (isOpen && e.key === "Escape") close();
  });
  window.addEventListener("message", function (e) {
    if (e.origin !== base && e.origin !== targetOrigin && e.origin !== PROD_BASE) return;
    if (!frame || e.source !== frame.contentWindow) return;
    if (!e.data || !e.data.type) return;
    if (e.data.type === "sru-buddy:ready") {
      if (!frameReady) setTimeout(focusChat, 50);
      frameReady = true;
      visibility();
      return;
    }
    if (e.data.type === "sru-buddy:close") {
      close();
      return;
    }
    if (e.data.type === "sru-buddy:keyboard") {
      // the chat input gained or lost focus on a phone: the keyboard is opening or closing
      syncPanelSoon();
    }
  });

  // Single-page hosts can navigate with pushState without popstate or hashchange.
  if (tracking() && window.setInterval) window.setInterval(function () {
    if (isOpen && frameReady && location.href !== lastPage) visibility();
  },1500);
  window.addEventListener("popstate", visibility);
  window.addEventListener("hashchange", visibility);
  window.addEventListener("resize", syncPanelSoon);
  window.addEventListener("orientationchange", syncPanelSoon);
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", syncPanelSoon);
    window.visualViewport.addEventListener("scroll", syncPanelVV);
  }

  function mount() {
    (document.documentElement || document.body).appendChild(host);
    var greeted = false;
    try {
      greeted = sessionStorage.getItem("sru_buddy_greeted") === "1";
    } catch (_e) {
      void _e;
      greeted = false;
    }
    if (tracking() && window.IntersectionObserver) {
      var observer = new window.IntersectionObserver(function(entries) {
        if (entries[0].isIntersecting && !document.hidden) { observer.disconnect(); record("seen"); }
      });
      observer.observe(launcher);
    }
    if (startOpen) {
      open("automatic");
    } else if (greeting && !greeted) {
      setTimeout(function () {
        if (isOpen) return;
        greet = document.createElement("div");
        greet.className = "greet";
        greet.setAttribute("role", "status");
        var greetSpan = document.createElement("span");
        greetSpan.textContent = greeting;
        var dismissBtn = document.createElement("button");
        dismissBtn.type = "button";
        dismissBtn.setAttribute("aria-label", "Dismiss");
        dismissBtn.textContent = "\u00D7";
        greet.appendChild(greetSpan);
        greet.appendChild(dismissBtn);
        dismissBtn.addEventListener("click", function (e) {
          e.stopPropagation();
          hideGreeting();
        });
        greet.addEventListener("click", function(){open("greeting");});
        wrap.appendChild(greet);
        wrap.classList.add("has-greet");
      }, 4000);
    }
  }
  if (document.body) mount();
  else document.addEventListener("DOMContentLoaded", mount);

  window.SRUBuddy = { open: open, close: close, toggle: toggle, __loaded: true };
})();
