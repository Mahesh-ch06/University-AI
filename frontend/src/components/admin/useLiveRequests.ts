import { useCallback, useEffect, useSyncExternalStore } from "react";
import { fetchLiveRequests, type LiveRequest } from "../../services/api";

/**
 * The waiting "talk to a counsellor" requests. The banner and the tab share one check every four seconds; it goes on
 * in a hidden browser tab, because it rings. A slow answer is waited for, never asked for a second time.
 */
type Waiting = { requests: LiveRequest[]; inHours: boolean | null };
const EVERY = 4000;
const NOTHING: Waiting = { requests: [], inHours: null };
let now = NOTHING;
let key = "";
let users = 0;
let timer = 0;
let running: Promise<void> | null = null;
const listeners = new Set<() => void>();

const tell = (next: Waiting) => {
  now = next;
  listeners.forEach((f) => f());
};

function check(): Promise<void> {
  const mine = key;
  running ??= fetchLiveRequests(mine)
    .then((r) => {
      if (mine === key) tell({ requests: r.requests, inHours: r.rings_now ?? r.in_office_hours }); // ringing now (24x7 or office hours)
    })
    .catch(() => {}) // keep the last list; try again on the next tick
    .finally(() => {
      running = null;
    });
  return running;
}

const subscribe = (f: () => void) => {
  listeners.add(f);
  return () => void listeners.delete(f);
};

export function useLiveRequests(adminKey: string) {
  const { requests, inHours } = useSyncExternalStore(subscribe, () => now);
  useEffect(() => {
    if (!adminKey) return;
    if (key !== adminKey) {
      key = adminKey;
      tell(NOTHING);
    }
    if (!users++) {
      timer = window.setInterval(() => void check(), EVERY);
      void check();
    }
    return () => {
      if (--users) return;
      clearInterval(timer);
      key = "";
      tell(NOTHING);
    };
  }, [adminKey]);
  const reload = useCallback(async () => {
    await running;
    await check();
  }, []);
  return { requests, inHours, reload };
}
