/**
 * The gate's offline store (ADR-035), in IndexedDB via Dexie.
 *
 * - people: the gate list, ADR-012 fields only (no full phone numbers).
 * - checkins: who this phone believes is in, per service, merged from its own taps and the
 *   server's feed.
 * - outbox: actions waiting to reach the server, oldest first.
 * - meta: cache cursors, today's services, and the last signed-in gate user.
 *
 * Everything is wiped on logout and when a different user signs in.
 */
import Dexie, { type Table } from "dexie";

import type { Category } from "@/lib/api/types";

export type GatePerson = {
  id: string;
  full_name: string;
  category: Category;
  location: string | null;
  phone_last3: string | null;
  status: "visitor" | "member" | "inactive";
  visit_count: number;
  /** Lower-case, accents removed: for local search. */
  name_key?: string;
};

export type LocalCheckin = {
  key: string; // `${service_id}:${member_id}`
  service_id: string;
  member_id: string;
  attendance_id: string;
  at: string;
  method: "gate" | "early_arrival_by_leader";
  /** True until the server has confirmed it. */
  pending: boolean;
};

export type CheckinItem = {
  kind: "checkin";
  id: string;
  service_id: string;
  member_id: string;
  at: string;
};
export type VoidItem = { kind: "void"; id: string; attendance_id: string };
export type VisitorItem = {
  kind: "visitor";
  id: string;
  attendance_id: string;
  service_id: string;
  at: string;
  full_name: string;
  phone: string | null;
  gender: "male" | "female";
  age_group: "adult" | "child";
  invited_by_member_id: string | null;
};
export type SyncItem = CheckinItem | VoidItem | VisitorItem;

export type OutboxEntry = {
  seq?: number;
  item: SyncItem;
  created_at: string;
};

export type MetaRow = { key: string; value: unknown };

export class GateDb extends Dexie {
  people!: Table<GatePerson, string>;
  checkins!: Table<LocalCheckin, string>;
  outbox!: Table<OutboxEntry, number>;
  meta!: Table<MetaRow, string>;

  constructor(name = "bhma-gate") {
    super(name);
    this.version(1).stores({
      people: "id, name_key",
      checkins: "key, service_id, attendance_id",
      outbox: "++seq, item.id",
      meta: "key",
    });
  }
}

let instance: GateDb | null = null;

export function gateDb(): GateDb {
  instance ??= new GateDb();
  return instance;
}

/** Tests swap in a fresh database. */
export function setGateDb(db: GateDb | null): void {
  instance = db;
}

export async function getMeta<T>(key: string): Promise<T | undefined> {
  const row = await gateDb().meta.get(key);
  return row?.value as T | undefined;
}

export async function setMeta(key: string, value: unknown): Promise<void> {
  await gateDb().meta.put({ key, value });
}

/** Logout, or another user on this phone: nothing of the previous session may remain. */
export async function clearGateData(): Promise<void> {
  const db = gateDb();
  await db.transaction("rw", [db.people, db.checkins, db.outbox, db.meta], async () => {
    await Promise.all([db.people.clear(), db.checkins.clear(), db.outbox.clear(), db.meta.clear()]);
  });
}

export function nameKey(name: string): string {
  return name
    .normalize("NFKD")
    .replace(/\p{Mn}/gu, "") // combining accents: "José" → "jose"
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

export function checkinKey(serviceId: string, memberId: string): string {
  return `${serviceId}:${memberId}`;
}
