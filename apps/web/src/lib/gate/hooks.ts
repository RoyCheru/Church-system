"use client";

import { liveQuery } from "dexie";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { ApiError } from "@/lib/api/client";
import type { Problem } from "@/lib/gate/outbox";
import { refreshMeetingsPack } from "@/lib/gate/meetings";
import { pullAttendance, refreshPeople, syncOutbox } from "@/lib/gate/remote";

/** Re-renders whenever the IndexedDB data read by ``query`` changes. */
export function useLive<T>(query: () => Promise<T>, deps: unknown[], initial: T): T {
  const [value, setValue] = useState<T>(initial);
  useEffect(() => {
    const sub = liveQuery(query).subscribe({ next: setValue, error: () => undefined });
    return () => sub.unsubscribe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return value;
}

function subscribeOnline(cb: () => void) {
  window.addEventListener("online", cb);
  window.addEventListener("offline", cb);
  return () => {
    window.removeEventListener("online", cb);
    window.removeEventListener("offline", cb);
  };
}

/** The browser's own idea of being online (it can be wrong: see ``reachable`` below). */
export function useOnline(): boolean {
  return useSyncExternalStore(
    subscribeOnline,
    () => navigator.onLine,
    () => true,
  );
}

const SYNC_EVERY_MS = 15_000;
const PEOPLE_EVERY_MS = 3 * 60_000;

export type GateSync = {
  /** The server answered the last attempt. */
  reachable: boolean;
  syncing: boolean;
  lastSyncedAt: Date | null;
  problems: Problem[];
  dismissProblems: () => void;
  syncNow: () => Promise<void>;
};

/**
 * Keeps the phone and the server in step while the gate is open: sends the outbox, pulls other
 * ushers' taps, and refreshes the list now and then. Network failures only mark the gate
 * offline; everything stays queued.
 */
export function useGateSync(serviceId: string | null, enabled: boolean): GateSync {
  const online = useOnline();
  const [reachable, setReachable] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
  const [problems, setProblems] = useState<Problem[]>([]);
  const running = useRef(false);
  const peopleAt = useRef(0);

  const syncNow = useCallback(async () => {
    if (!enabled || running.current) return;
    if (!navigator.onLine) {
      setReachable(false);
      return;
    }
    running.current = true;
    setSyncing(true);
    try {
      const found = await syncOutbox();
      if (found.length) setProblems((p) => [...p, ...found]);
      if (serviceId) await pullAttendance(serviceId);
      if (Date.now() - peopleAt.current > PEOPLE_EVERY_MS) {
        await refreshPeople();
        peopleAt.current = Date.now();
      }
      setReachable(true);
      setLastSyncedAt(new Date());
    } catch (e) {
      // Offline or server asleep: try again on the next round. Other errors surface too.
      setReachable(!(e instanceof ApiError && e.status === 0));
    } finally {
      running.current = false;
      setSyncing(false);
    }
  }, [enabled, serviceId]);

  useEffect(() => {
    if (!enabled) return;
    // Syncing with the server (an external system) is what this effect is for.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void syncNow();
    const timer = window.setInterval(() => void syncNow(), SYNC_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [enabled, syncNow]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reconnected: sync now
    if (online) void syncNow();
  }, [online, syncNow]);

  return {
    reachable: online && reachable,
    syncing,
    lastSyncedAt,
    problems,
    dismissProblems: () => setProblems([]),
    syncNow,
  };
}

const PACK_EVERY_MS = 60_000;

export type MeetingsSync = GateSync;

/**
 * Department registers (ADR-040): send queued marks every 15 s and on reconnect, and refresh
 * the meetings pack every minute. Failures only mark the screen offline; marks stay queued.
 */
export function useMeetingsSync(enabled: boolean): MeetingsSync {
  const online = useOnline();
  const [reachable, setReachable] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
  const [problems, setProblems] = useState<Problem[]>([]);
  const running = useRef(false);
  const packAt = useRef(0);

  const syncNow = useCallback(async () => {
    if (!enabled || running.current) return;
    if (!navigator.onLine) {
      setReachable(false);
      return;
    }
    running.current = true;
    setSyncing(true);
    try {
      const found = await syncOutbox();
      if (found.length) setProblems((p) => [...p, ...found]);
      if (Date.now() - packAt.current > PACK_EVERY_MS) {
        await refreshMeetingsPack();
        packAt.current = Date.now();
      }
      setReachable(true);
      setLastSyncedAt(new Date());
    } catch (e) {
      setReachable(!(e instanceof ApiError && e.status === 0));
    } finally {
      running.current = false;
      setSyncing(false);
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    // Syncing with the server (an external system) is what this effect is for.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void syncNow();
    const timer = window.setInterval(() => void syncNow(), SYNC_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [enabled, syncNow]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- reconnected: sync now
    if (online) void syncNow();
  }, [online, syncNow]);

  return {
    reachable: online && reachable,
    syncing,
    lastSyncedAt,
    problems,
    dismissProblems: () => setProblems([]),
    syncNow,
  };
}
