/**
 * The phone's offline store (ADR-035, ADR-040), in IndexedDB via Dexie.
 *
 * - people: the gate list, ADR-012 fields only (no full phone numbers).
 * - meetings: the leader's meetings pack (yesterday to +7 days) with rosters (Phase 5).
 * - marks: department register marks this phone knows, its own unsent ones included.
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
export type MarkStatus = "present" | "late" | "absent";
export type AbsenceReason = "sick" | "travel" | "work" | "family" | "no_reason" | "other";
export type MeetingMarkItem = {
  kind: "meeting_mark";
  id: string;
  meeting_id: string;
  member_id: string;
  status: MarkStatus;
  absence_reason: AbsenceReason | null;
  note: string | null;
  marked_at: string;
};
/** An outside guest added on this phone (R-49, ADR-050): not in the church records. */
export type MeetingGuestItem = {
  kind: "meeting_guest";
  id: string; // the guest's own id
  meeting_id: string;
  full_name: string;
  note: string | null;
  added_at: string;
};
export type MeetingGuestRemoveItem = {
  kind: "meeting_guest_remove";
  id: string; // the queue item's own id
  meeting_id: string;
  guest_id: string;
  removed_at: string;
};
export type SyncItem =
  | CheckinItem
  | VoidItem
  | VisitorItem
  | MeetingMarkItem
  | MeetingGuestItem
  | MeetingGuestRemoveItem;

export type OutsideGuest = {
  id: string;
  meeting_id: string;
  full_name: string;
  note: string | null;
  added_at: string;
  /** Not yet confirmed by the server. */
  pending?: boolean;
};

export type RosterPerson = {
  id: string;
  full_name: string;
  category: Category;
  role: string | null;
  is_guest: boolean;
};

export type MeetingType = "practice" | "fellowship" | "meeting" | "prayer" | "other";

export type LocalMeeting = {
  id: string;
  department_id: string;
  schedule_id: string | null;
  title: string;
  type: MeetingType;
  starts_at: string;
  venue: string | null;
  locked: boolean;
  locks_at: string;
  department: { id: string; name: string; path: string[]; leaders: string[] };
  people: RosterPerson[];
  /** Outside guests (R-49): shown with the register, never counted. */
  outside_guests?: OutsideGuest[];
  can_manage?: boolean;
  can_convert_guests?: boolean;
};

export type LocalMark = {
  key: string; // `${meeting_id}:${member_id}`
  meeting_id: string;
  member_id: string;
  status: MarkStatus;
  absence_reason: AbsenceReason | null;
  note: string | null;
  is_guest: boolean;
  marked_at: string;
  /** Not yet confirmed by the server (queued, or an absence still waiting for its reason). */
  pending: boolean;
};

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
  meetings!: Table<LocalMeeting, string>;
  marks!: Table<LocalMark, string>;

  constructor(name = "bhma-gate") {
    super(name);
    this.version(1).stores({
      people: "id, name_key",
      checkins: "key, service_id, attendance_id",
      outbox: "++seq, item.id",
      meta: "key",
    });
    this.version(2).stores({
      meetings: "id, starts_at, department_id",
      marks: "key, meeting_id",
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
  const tables = [db.people, db.checkins, db.outbox, db.meta, db.meetings, db.marks];
  await db.transaction("rw", tables, async () => {
    await Promise.all(tables.map((t) => t.clear()));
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

export function markKey(meetingId: string, memberId: string): string {
  return `${meetingId}:${memberId}`;
}

export function checkinKey(serviceId: string, memberId: string): string {
  return `${serviceId}:${memberId}`;
}
