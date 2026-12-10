/**
 * Gate actions, recorded on the phone first and synced later (ADR-007, ADR-022, ADR-035).
 *
 * Every tap writes to IndexedDB at once, so the screen never waits for the network. The outbox
 * is sent in order, in batches; the same item sent twice is harmless on the server.
 */
import {
  checkinKey,
  gateDb,
  markKey,
  nameKey,
  type AbsenceReason,
  type GatePerson,
  type LocalCheckin,
  type LocalMark,
  type MarkStatus,
  type OutboxEntry,
  type OutsideGuest,
  type SyncItem,
  type VisitorItem,
} from "@/lib/gate/db";

export const BATCH = 200;

export type SyncResult = {
  id: string;
  kind: SyncItem["kind"];
  status: "ok" | "duplicate" | "rejected";
  reason?: string;
  attendance_id?: string;
  member_id?: string;
  /** meeting_mark: the mark as the server now has it (the winner, ADR-039). */
  mark?: ServerMark;
};

export type ServerGuest = Omit<OutsideGuest, "pending">;

export type ServerMark = {
  id: string;
  meeting_id: string;
  member_id: string;
  status: MarkStatus;
  absence_reason: AbsenceReason | null;
  note: string | null;
  is_guest: boolean;
  marked_at: string;
};

export type Problem = { name: string; reason: string };

function uuid(): string {
  return crypto.randomUUID();
}

function nowIso(): string {
  return new Date().toISOString();
}

/** One tap on "Present". Returns false if the person was already in. */
export async function checkIn(serviceId: string, memberId: string): Promise<boolean> {
  const db = gateDb();
  return db.transaction("rw", [db.checkins, db.outbox], async () => {
    const key = checkinKey(serviceId, memberId);
    if (await db.checkins.get(key)) return false;
    const id = uuid();
    const at = nowIso();
    await db.checkins.put({
      key,
      service_id: serviceId,
      member_id: memberId,
      attendance_id: id,
      at,
      method: "gate",
      pending: true,
    });
    await db.outbox.add({
      item: { kind: "checkin", id, service_id: serviceId, member_id: memberId, at },
      created_at: at,
    });
    return true;
  });
}

/**
 * Tap again: undo a check-in. Not yet sent → simply dropped (nothing reached the server).
 * Already on the server → a void is queued (ADR-022: never deleted).
 */
export async function undoCheckIn(serviceId: string, memberId: string): Promise<void> {
  const db = gateDb();
  await db.transaction("rw", [db.checkins, db.outbox, db.people], async () => {
    const key = checkinKey(serviceId, memberId);
    const local = await db.checkins.get(key);
    if (!local) return;
    const queued = await db.outbox
      .filter(
        (e) =>
          (e.item.kind === "checkin" || e.item.kind === "visitor") &&
          ("attendance_id" in e.item ? e.item.attendance_id : e.item.id) === local.attendance_id,
      )
      .first();
    await db.checkins.delete(key);
    if (queued?.seq !== undefined) {
      await db.outbox.delete(queued.seq);
      // A visitor who was never sent disappears with their only check-in.
      if (queued.item.kind === "visitor") await db.people.delete(queued.item.id);
      return;
    }
    await db.outbox.add({
      item: { kind: "void", id: uuid(), attendance_id: local.attendance_id },
      created_at: nowIso(),
    });
  });
}

export type NewVisitor = {
  full_name: string;
  phone: string | null;
  gender: "male" | "female";
  age_group: "adult" | "child";
  invited_by_member_id: string | null;
};

/** "New visitor": a person on this phone at once, checked in, and queued for the server. */
export async function addVisitor(serviceId: string, v: NewVisitor): Promise<GatePerson> {
  const db = gateDb();
  const memberId = uuid();
  const attendanceId = uuid();
  const at = nowIso();
  const name = v.full_name.replace(/\s+/g, " ").trim();
  const digits = (v.phone ?? "").replace(/\D/g, "");
  const person: GatePerson = {
    id: memberId,
    full_name: name,
    category: v.age_group === "child" ? "child" : v.gender === "male" ? "man" : "woman",
    location: null,
    phone_last3: digits.length >= 3 ? digits.slice(-3) : null,
    status: "visitor",
    visit_count: 0, // Sundays before today
    name_key: nameKey(name),
  };
  const item: VisitorItem = {
    kind: "visitor",
    id: memberId,
    attendance_id: attendanceId,
    service_id: serviceId,
    at,
    ...v,
    full_name: name,
  };
  await db.transaction("rw", [db.people, db.checkins, db.outbox], async () => {
    await db.people.put(person);
    await db.checkins.put({
      key: checkinKey(serviceId, memberId),
      service_id: serviceId,
      member_id: memberId,
      attendance_id: attendanceId,
      at,
      method: "gate",
      pending: true,
    });
    await db.outbox.add({ item, created_at: at });
  });
  return person;
}

export async function pendingCount(): Promise<number> {
  return gateDb().outbox.count();
}

/**
 * Send the outbox. ``send`` posts one batch to /sync; if it throws (offline, server down),
 * everything stays queued for next time. Returns the problems the usher should see.
 */
export async function flush(
  send: (items: SyncItem[]) => Promise<SyncResult[]>,
): Promise<Problem[]> {
  const db = gateDb();
  const problems: Problem[] = [];
  for (;;) {
    const batch: OutboxEntry[] = await db.outbox.orderBy("seq").limit(BATCH).toArray();
    if (batch.length === 0) break;
    const results = await send(batch.map((e) => e.item));
    const byId = new Map(results.map((r) => [r.id, r]));
    const tables = [db.checkins, db.outbox, db.people, db.marks, db.meetings];
    await db.transaction("rw", tables, async () => {
      for (const entry of batch) {
        const result = byId.get(entry.item.id);
        if (!result) continue; // not answered: keep it for the next round
        const stillQueued = await db.outbox.get(entry.seq!);
        if (!stillQueued) {
          // Undone on the phone while this batch was in flight. If the record is ours (not another
          // usher's earlier one), the server now has it, so void it.
          // A newer mark replaced a meeting_mark in flight: the newer one wins by time (ADR-039).
          // An outside guest removed on the phone while their add was in flight: remove them.
          if (entry.item.kind === "meeting_guest" && result.status !== "rejected") {
            await db.outbox.add({
              item: {
                kind: "meeting_guest_remove",
                id: uuid(),
                meeting_id: entry.item.meeting_id,
                guest_id: entry.item.id,
                removed_at: nowIso(),
              },
              created_at: nowIso(),
            });
            continue;
          }
          if (
            entry.item.kind !== "void" &&
            entry.item.kind !== "meeting_mark" &&
            result.status === "ok" &&
            result.attendance_id
          ) {
            await db.outbox.add({
              item: { kind: "void", id: uuid(), attendance_id: result.attendance_id },
              created_at: nowIso(),
            });
          }
          continue;
        }
        await applyResult(entry, result, problems);
        await db.outbox.delete(entry.seq!);
      }
    });
    if (results.length < batch.length) break; // partial answer: try the rest later
  }
  return problems;
}

async function applyResult(entry: OutboxEntry, r: SyncResult, problems: Problem[]) {
  const db = gateDb();
  const item = entry.item;
  if (item.kind === "meeting_mark") {
    const key = markKey(item.meeting_id, item.member_id);
    if (r.status === "rejected") {
      const meeting = await db.meetings.get(item.meeting_id);
      const person = meeting?.people.find((p) => p.id === item.member_id)?.full_name;
      problems.push({ name: person ?? "A register mark", reason: r.reason ?? "Not accepted." });
      await db.marks.delete(key); // the register reloads the server's copy
      return;
    }
    if (r.mark) await db.marks.put(fromServer(r.mark));
    return;
  }
  if (item.kind === "meeting_guest") {
    const meeting = await db.meetings.get(item.meeting_id);
    if (r.status === "rejected") {
      problems.push({ name: item.full_name, reason: r.reason ?? "Not accepted." });
    }
    if (!meeting) return;
    const guests = (meeting.outside_guests ?? []).flatMap((g) =>
      g.id !== item.id ? [g] : r.status === "rejected" ? [] : [{ ...g, pending: false }],
    );
    await db.meetings.put({ ...meeting, outside_guests: guests });
    return;
  }
  if (item.kind === "meeting_guest_remove") {
    if (r.status === "rejected") {
      problems.push({ name: "Removing a guest", reason: r.reason ?? "Not accepted." });
    }
    return; // the register reloads the server's list
  }
  if (item.kind === "void") {
    if (r.status === "rejected") {
      problems.push({ name: "A correction", reason: r.reason ?? "Not accepted." });
    }
    return;
  }
  const key = checkinKey(item.service_id, item.kind === "visitor" ? item.id : item.member_id);
  const local: LocalCheckin | undefined = await db.checkins.get(key);
  if (r.status === "rejected") {
    const person =
      item.kind === "visitor" ? item.full_name : (await db.people.get(item.member_id))?.full_name;
    problems.push({ name: person ?? "Someone", reason: r.reason ?? "Not accepted." });
    await db.checkins.delete(key);
    if (item.kind === "visitor") await db.people.delete(item.id);
    return;
  }
  // ok, or someone else checked them in first: keep the server's record id.
  if (local) {
    await db.checkins.put({
      ...local,
      attendance_id: r.attendance_id ?? local.attendance_id,
      pending: false,
    });
  }
}

/** Has this phone queued a void for that record? */
async function voidQueued(attendanceId: string): Promise<boolean> {
  const n = await gateDb()
    .outbox.filter((e) => e.item.kind === "void" && e.item.attendance_id === attendanceId)
    .count();
  return n > 0;
}

export type ServerRecord = {
  id: string;
  member_id: string;
  checked_in_at: string;
  method: "gate" | "early_arrival_by_leader";
  voided_at: string | null;
};

/** Merge the server's view (other ushers, leaders' early arrivals) into this phone's. */
export async function mergeServerRecords(serviceId: string, records: ServerRecord[]) {
  const db = gateDb();
  await db.transaction("rw", [db.checkins, db.outbox], async () => {
    for (const r of records) {
      const key = checkinKey(serviceId, r.member_id);
      const local = await db.checkins.get(key);
      if (r.voided_at) {
        // Only drop our copy if it is this very record (not a newer local tap).
        if (local && local.attendance_id === r.id) await db.checkins.delete(key);
        continue;
      }
      if (await voidQueued(r.id)) continue; // we undid it; the server hasn't heard yet
      if (local && local.pending) continue; // ours will merge into it on sync
      await db.checkins.put({
        key,
        service_id: serviceId,
        member_id: r.member_id,
        attendance_id: r.id,
        at: r.checked_in_at,
        method: r.method,
        pending: false,
      });
    }
  });
}

// --- department registers (Phase 5, ADR-039) ------------------------------------------------

export type MarkInput = {
  status: MarkStatus;
  absence_reason?: AbsenceReason | null;
  note?: string | null;
  is_guest?: boolean;
};

function fromServer(m: ServerMark): LocalMark {
  return { ...m, key: markKey(m.meeting_id, m.member_id), pending: false };
}

/** Complete enough to send: an absence needs a reason, and "Other" needs a note. */
export function markIsComplete(m: Pick<LocalMark, "status" | "absence_reason" | "note">): boolean {
  if (m.status !== "absent") return true;
  if (!m.absence_reason) return false;
  return m.absence_reason !== "other" || Boolean(m.note?.trim());
}

async function writeMark(meetingId: string, memberId: string, input: MarkInput, at: string) {
  const db = gateDb();
  const key = markKey(meetingId, memberId);
  const previous = await db.marks.get(key);
  const status = input.status;
  const mark: LocalMark = {
    key,
    meeting_id: meetingId,
    member_id: memberId,
    status,
    absence_reason: status === "absent" ? (input.absence_reason ?? null) : null,
    note: input.note?.trim() || null,
    is_guest: input.is_guest ?? previous?.is_guest ?? false,
    marked_at: at,
    pending: true,
  };
  await db.marks.put(mark);
  // Only the latest mark for a person matters: drop any unsent earlier one.
  const earlier = await db.outbox
    .filter(
      (e) =>
        e.item.kind === "meeting_mark" &&
        e.item.meeting_id === meetingId &&
        e.item.member_id === memberId,
    )
    .primaryKeys();
  await db.outbox.bulkDelete(earlier);
  if (!markIsComplete(mark)) return; // waits on the phone until a reason is chosen
  await db.outbox.add({
    item: {
      kind: "meeting_mark",
      id: uuid(),
      meeting_id: meetingId,
      member_id: memberId,
      status: mark.status,
      absence_reason: mark.absence_reason,
      note: mark.note,
      marked_at: at,
    },
    created_at: at,
  });
}

/** One tap on Present / Late / Absent, a reason chip, or a note. */
export async function setMark(meetingId: string, memberId: string, input: MarkInput) {
  const db = gateDb();
  await db.transaction("rw", [db.marks, db.outbox], () =>
    writeMark(meetingId, memberId, input, nowIso()),
  );
}

/** "Mark all present": everyone on the roster who has no mark yet. Returns how many. */
export async function markAllPresent(meetingId: string, memberIds: string[]): Promise<number> {
  const db = gateDb();
  return db.transaction("rw", [db.marks, db.outbox], async () => {
    const at = nowIso();
    let n = 0;
    for (const id of memberIds) {
      if (await db.marks.get(markKey(meetingId, id))) continue;
      await writeMark(meetingId, id, { status: "present" }, at);
      n += 1;
    }
    return n;
  });
}

/** Merge the server's marks for a meeting; this phone's unconfirmed ones stay as they are. */
export async function mergeServerMarks(meetingId: string, marks: ServerMark[]) {
  const db = gateDb();
  await db.transaction("rw", [db.marks], async () => {
    for (const m of marks) {
      if (m.meeting_id !== meetingId) continue;
      const local = await db.marks.get(markKey(m.meeting_id, m.member_id));
      if (local?.pending) continue;
      await db.marks.put(fromServer(m));
    }
  });
}

/** Absences still waiting for a reason, across all meetings on this phone. */
export async function draftCount(meetingId?: string): Promise<number> {
  const marks = meetingId
    ? await gateDb().marks.where("meeting_id").equals(meetingId).toArray()
    : await gateDb().marks.toArray();
  return marks.filter((m) => m.pending && !markIsComplete(m)).length;
}

// --- outside guests (R-49, ADR-050) ---------------------------------------------------------

/** Add someone who is not in the church records. Works offline: no search is needed. */
export async function addOutsideGuest(
  meetingId: string,
  fullName: string,
  note: string | null,
): Promise<OutsideGuest> {
  const db = gateDb();
  const guest: OutsideGuest = {
    id: uuid(),
    meeting_id: meetingId,
    full_name: fullName.replace(/\s+/g, " ").trim(),
    note: note?.trim() || null,
    added_at: nowIso(),
    pending: true,
  };
  await db.transaction("rw", [db.meetings, db.outbox], async () => {
    const m = await db.meetings.get(meetingId);
    if (m) await db.meetings.put({ ...m, outside_guests: [...(m.outside_guests ?? []), guest] });
    await db.outbox.add({
      item: {
        kind: "meeting_guest",
        id: guest.id,
        meeting_id: meetingId,
        full_name: guest.full_name,
        note: guest.note,
        added_at: guest.added_at,
      },
      created_at: guest.added_at,
    });
  });
  return guest;
}

/** Take an outside guest off the register. Never sent → simply dropped; sent → queued removal. */
export async function removeOutsideGuest(meetingId: string, guestId: string): Promise<void> {
  const db = gateDb();
  await db.transaction("rw", [db.meetings, db.outbox], async () => {
    const m = await db.meetings.get(meetingId);
    if (m) {
      const guests = (m.outside_guests ?? []).filter((g) => g.id !== guestId);
      await db.meetings.put({ ...m, outside_guests: guests });
    }
    const unsent = await db.outbox
      .filter((e) => e.item.kind === "meeting_guest" && e.item.id === guestId)
      .primaryKeys();
    if (unsent.length > 0) {
      await db.outbox.bulkDelete(unsent);
      return;
    }
    const at = nowIso();
    await db.outbox.add({
      item: {
        kind: "meeting_guest_remove",
        id: uuid(),
        meeting_id: meetingId,
        guest_id: guestId,
        removed_at: at,
      },
      created_at: at,
    });
  });
}

/** The server's outside guests for a meeting, with this phone's unsent adds and removals. */
export async function mergeServerGuests(meetingId: string, server: ServerGuest[]) {
  const db = gateDb();
  await db.transaction("rw", [db.meetings, db.outbox], async () => {
    const m = await db.meetings.get(meetingId);
    if (!m) return;
    const queued = (await db.outbox.toArray()).map((e) => e.item);
    const removed = new Set(
      queued.flatMap((i) =>
        i.kind === "meeting_guest_remove" && i.meeting_id === meetingId ? [i.guest_id] : [],
      ),
    );
    const guests: OutsideGuest[] = server
      .filter((g) => !removed.has(g.id))
      .map((g) => ({ ...g, pending: false }));
    for (const i of queued) {
      if (i.kind !== "meeting_guest" || i.meeting_id !== meetingId) continue;
      if (guests.some((g) => g.id === i.id)) continue;
      guests.push({
        id: i.id,
        meeting_id: i.meeting_id,
        full_name: i.full_name,
        note: i.note,
        added_at: i.added_at,
        pending: true,
      });
    }
    await db.meetings.put({ ...m, outside_guests: guests });
  });
}
