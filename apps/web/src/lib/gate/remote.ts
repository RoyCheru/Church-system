/** The gate's conversations with the server: list download, today's services, sync, feed. */
import { api } from "@/lib/api/client";
import { gateDb, getMeta, nameKey, setMeta, type GatePerson, type SyncItem } from "@/lib/gate/db";
import {
  flush,
  mergeServerRecords,
  type Problem,
  type ServerRecord,
  type SyncResult,
} from "@/lib/gate/outbox";

export type ServiceCounts = { total: number; men: number; women: number; children: number };

export type GateService = {
  id: string;
  date: string;
  start_time: string;
  title: string;
  status: "open" | "closed";
  is_adhoc: boolean;
  closed_at: string | null;
  counts?: ServiceCounts;
};

export type TodayView = { date: string; services: GateService[]; unique: ServiceCounts };

type CacheResponse = {
  as_of: string;
  full: boolean;
  people: GatePerson[];
  removed: string[];
};

const PEOPLE_AS_OF = "people_as_of";
const PEOPLE_DAY = "people_day";
const TODAY = "today";

function nairobiDate(d = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(d);
}

/**
 * Download the gate list: in full once a day (so visit counts are "before today"), then only
 * changes since the last download.
 */
export async function refreshPeople(): Promise<number> {
  const db = gateDb();
  const day = nairobiDate();
  const since =
    (await getMeta<string>(PEOPLE_DAY)) === day ? await getMeta<string>(PEOPLE_AS_OF) : undefined;
  const path = since
    ? `/api/v1/gate/cache?since=${encodeURIComponent(since)}`
    : "/api/v1/gate/cache";
  const res = await api<CacheResponse>(path);
  const people = res.people.map((p) => ({ ...p, name_key: nameKey(p.full_name) }));
  await db.transaction("rw", [db.people, db.meta, db.outbox], async () => {
    if (res.full) {
      // Keep visitors added on this phone that the server hasn't seen yet.
      const queued = new Set(
        (await db.outbox.toArray()).filter((e) => e.item.kind === "visitor").map((e) => e.item.id),
      );
      const keep = (await db.people.toArray()).filter((p) => queued.has(p.id));
      await db.people.clear();
      await db.people.bulkPut([...people, ...keep]);
    } else {
      await db.people.bulkPut(people);
      await db.people.bulkDelete(res.removed);
    }
    await setMeta(PEOPLE_AS_OF, res.as_of);
    await setMeta(PEOPLE_DAY, day);
  });
  return people.length;
}

export async function fetchToday(): Promise<TodayView> {
  const view = await api<TodayView>("/api/v1/services/today");
  await setMeta(TODAY, view);
  return view;
}

export async function cachedToday(): Promise<TodayView | undefined> {
  const view = await getMeta<TodayView>(TODAY);
  return view && view.date === nairobiDate() ? view : undefined;
}

export async function sendItems(items: SyncItem[]): Promise<SyncResult[]> {
  const res = await api<{ results: SyncResult[] }>("/api/v1/sync", {
    method: "POST",
    json: { items },
  });
  return res.results;
}

export async function syncOutbox(): Promise<Problem[]> {
  return flush(sendItems);
}

type AttendanceFeed = { as_of: string; records: ServerRecord[] };

/** Other ushers' taps (and leaders' early arrivals) for this service. */
export async function pullAttendance(serviceId: string): Promise<void> {
  const key = `attendance_as_of:${serviceId}`;
  const since = await getMeta<string>(key);
  const path = `/api/v1/services/${serviceId}/attendance${since ? `?since=${encodeURIComponent(since)}` : ""}`;
  const feed = await api<AttendanceFeed>(path);
  await mergeServerRecords(serviceId, feed.records);
  await setMeta(key, feed.as_of);
}
