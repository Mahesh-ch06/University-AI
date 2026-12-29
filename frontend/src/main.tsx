import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'
import './styles/polish.css'
import './styles/official-widget.css'
import './styles/full-page.css'
import { API_BASE } from './services/api'
import { startFreshSession } from './hooks/useSession'
import { safeSession } from './utils/safeStorage'
import { applySurface, initialSurface } from './utils/surface'
import { captureAttribution } from './utils/attribution'
import { startGoogleTag } from './utils/googleTag'
import { testingAddress } from './utils/testingAddress'
import { installRevokedSessionGuard, recoverFromRevokedSession } from './utils/revokedSession'

// A session ID the API has revoked (HTTP 410, utils/revokedSession.ts) starts a new session and reloads once.
installRevokedSessionGuard(API_BASE, window, () =>
  recoverFromRevokedSession({ startFresh: startFreshSession, storage: safeSession }))

// The embeddable widget (public/widget.js opens /?mode=widget) and the full-page chat (srubuddy.in) both show answers
// in the official sru.edu.in look (styles/official-widget.css); the full page adds its own layout (styles/full-page.css).
// Set before the first render so there is no flash of another look (utils/surface.ts).
applySurface(initialSurface())
// Where this visit came from (the page around the widget, campaign tags), read before the address bar changes.
captureAttribution()

// Production Anti-Inspection & Console Protection
if (import.meta.env.PROD) {
  // 1. Neutralize all console logging and tracking methods
  const noop = () => {};
  const methods = [
    'log', 'debug', 'info', 'warn', 'error', 'table', 'trace',
    'dir', 'dirxml', 'group', 'groupCollapsed', 'groupEnd',
    'time', 'timeLog', 'timeEnd', 'count', 'countReset', 'assert'
  ] as const;

  methods.forEach((method) => {
    try {
      (window.console as any)[method] = noop;
    } catch {}
  });

  // 2. Clear console continuously to prevent memory inspection or backtracking
  try {
    window.console.clear();
    setInterval(() => {
      try {
        window.console.clear();
      } catch {}
    }, 2000);
  } catch {}

  // 3. Block right-click context menu (Inspect Element)
  document.addEventListener('contextmenu', (e) => {
    e.preventDefault();
  });

  // 4. Block common developer tools shortcut keys (F12, Ctrl+Shift+I/J/C, Ctrl+U)
  document.addEventListener('keydown', (e) => {
    if (
      e.key === 'F12' ||
      (e.ctrlKey && e.shiftKey && ['I', 'i', 'J', 'j', 'C', 'c'].includes(e.key)) ||
      (e.metaKey && e.altKey && ['I', 'i', 'J', 'j', 'C', 'c', 'U', 'u'].includes(e.key)) ||
      (e.ctrlKey && ['U', 'u', 'S', 's'].includes(e.key))
    ) {
      e.preventDefault();
      e.stopPropagation();
    }
  });
}

// srubuddy.in/testing=1 opens the version under test instead of this one (docs/119).
const testing = testingAddress(window.location, import.meta.env.BASE_URL)
if (testing) {
  window.location.replace(testing)
} else {
  startGoogleTag()
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <App />
    </StrictMode>,
  )
}
