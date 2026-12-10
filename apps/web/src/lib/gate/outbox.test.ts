import "fake-indexeddb/auto";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  GateDb,
  markKey,
  setGateDb,
  type GatePerson,
  type MeetingMarkItem,
  type SyncItem,
} from "@/lib/gate/db";
import {
  addOutsideGuest,
  addVisitor,
  checkIn,
  draftCount,
  flush,
  markAllPresent,
  mergeServerGuests,
  mergeServerMarks,
  mergeServerRecords,
  pendingCount,
  removeOutsideGuest,
  setMark,
  undoCheckIn,
  type ServerMark,
  type SyncResult,
} from "@/lib/gate/outbox";

const S = "service-1";
let db: GateDb;
let n = 0;

function person(id: string, name = `Person ${id}`): GatePerson {
  return {
    id,
    full_name: name,
    category: "woman",
    location: null,
    phone_last3: null,
    status: "member",
    visit_count: 3,
  };
}

/** A fake /sync: remembers what it has, answers like the server (idempotent). */
function fakeServer() {
  const records = new Map<string, string>(); // `${service}:${member}` -> attendance id
  const seen = new Set<string>();
  const calls: SyncItem[][] = [];
  const marks = new Map<string, ServerMark>(); // `${meeting}:${member}` -> mark (later wins)
  const send = async (items: SyncItem[]): Promise<SyncResult[]> => {
    calls.push(items);
    return items.map((item) => {
      if (item.kind === "meeting_mark") {
        const key = `${item.meeting_id}:${item.member_id}`;
        const current = marks.get(key);
        const newer = !current || current.marked_at < item.marked_at;
        if (newer) {
          marks.set(key, {
            id: current?.id ?? item.id,
            meeting_id: item.meeting_id,
            member_id: item.member_id,
            status: item.status,
            absence_reason: item.absence_reason,
            note: item.note,
            is_guest: false,
            marked_at: item.marked_at,
          });
        }
        return {
          id: item.id,
          kind: item.kind,
          status: newer ? "ok" : "duplicate",
          mark: marks.get(key),
        };
      }
      if (item.kind === "void") {
        for (const [k, v] of records) if (v === item.attendance_id) records.delete(k);
        return { id: item.id, kind: item.kind, status: "ok" };
      }
      if (item.kind === "meeting_guest" || item.kind === "meeting_guest_remove") {
        const dup = seen.has(item.id);
        seen.add(item.id);
        return { id: item.id, kind: item.kind, status: dup ? "duplicate" : "ok" };
      }
      const member = item.kind === "visitor" ? item.id : item.member_id;
      const attId = item.kind === "visitor" ? item.attendance_id : item.id;
      const key = `${item.service_id}:${member}`;
      const dup = seen.has(item.id) || records.has(key);
      if (!records.has(key)) records.set(key, attId);
      seen.add(item.id);
      return {
        id: item.id,
        kind: item.kind,
        status: dup ? "duplicate" : "ok",
        attendance_id: records.get(key),
      };
    });
  };
  return { records, marks, calls, send };
}

beforeEach(async () => {
  db = new GateDb(`test-gate-${++n}`);
  setGateDb(db);
  await db.people.bulkPut(Array.from({ length: 30 }, (_, i) => person(`m${i}`)));
});

afterEach(async () => {
  await db.delete();
  setGateDb(null);
});

describe("gate outbox", () => {
  it("30 check-ins and 2 visitors offline, then one sync with no duplicates (PRD 5.6 AC1)", async () => {
    for (let i = 0; i < 30; i++) await checkIn(S, `m${i}`);
    await addVisitor(S, {
      full_name: "  Wanjiku   Visitor ",
      phone: "0722 555 001",
      gender: "female",
      age_group: "adult",
      invited_by_member_id: "m1",
    });
    await addVisitor(S, {
      full_name: "Otieno Visitor",
      phone: null,
      gender: "male",
      age_group: "adult",
      invited_by_member_id: null,
    });
    expect(await pendingCount()).toBe(32);

    const server = fakeServer();
    const offline = async () => {
      throw new Error("offline");
    };
    await expect(flush(offline)).rejects.toThrow("offline");
    expect(await pendingCount()).toBe(32); // nothing lost

    expect(await flush(server.send)).toEqual([]);
    expect(await pendingCount()).toBe(0);
    expect(server.records.size).toBe(32);
    const local = await db.checkins.toArray();
    expect(local).toHaveLength(32);
    expect(local.every((c) => !c.pending)).toBe(true);
    const visitor = (await db.people.toArray()).find((p) => p.full_name === "Wanjiku Visitor");
    expect(visitor).toMatchObject({ status: "visitor", visit_count: 0, phone_last3: "001" });
  });

  it("a second tap on the same person does nothing", async () => {
    expect(await checkIn(S, "m1")).toBe(true);
    expect(await checkIn(S, "m1")).toBe(false);
    expect(await pendingCount()).toBe(1);
  });

  it("undo before sync drops the queued check-in; nothing reaches the server", async () => {
    await checkIn(S, "m1");
    await undoCheckIn(S, "m1");
    expect(await pendingCount()).toBe(0);
    expect(await db.checkins.count()).toBe(0);
  });

  it("undo after sync queues a void (never a delete)", async () => {
    const server = fakeServer();
    await checkIn(S, "m1");
    await flush(server.send);
    await undoCheckIn(S, "m1");
    const queued = await db.outbox.toArray();
    expect(queued.map((e) => e.item.kind)).toEqual(["void"]);
    await flush(server.send);
    expect(server.records.size).toBe(0);
  });

  it("undoing an unsent visitor removes them from the phone", async () => {
    const v = await addVisitor(S, {
      full_name: "Gone Again",
      phone: null,
      gender: "female",
      age_group: "child",
      invited_by_member_id: null,
    });
    expect(v.category).toBe("child");
    await undoCheckIn(S, v.id);
    expect(await db.people.get(v.id)).toBeUndefined();
    expect(await pendingCount()).toBe(0);
  });

  it("another usher got there first: keep the server's record id", async () => {
    const server = fakeServer();
    server.records.set(`${S}:m1`, "their-record");
    await checkIn(S, "m1");
    await flush(server.send);
    expect((await db.checkins.get(`${S}:m1`))?.attendance_id).toBe("their-record");
  });

  it("a retried batch is harmless", async () => {
    const server = fakeServer();
    await checkIn(S, "m1");
    const items = (await db.outbox.toArray()).map((e) => e.item);
    await server.send(items); // reached the server, but the answer was lost
    await flush(server.send);
    expect(server.records.size).toBe(1);
    expect(await pendingCount()).toBe(0);
  });

  it("a rejected item is reported and undone on the phone", async () => {
    await checkIn(S, "m2");
    const problems = await flush(async (items) =>
      items.map((i) => ({
        id: i.id,
        kind: i.kind,
        status: "rejected" as const,
        reason: "This register is closed.",
      })),
    );
    expect(problems).toEqual([{ name: "Person m2", reason: "This register is closed." }]);
    expect(await db.checkins.count()).toBe(0);
  });

  it("undone while the batch was in flight: the server copy is voided", async () => {
    await checkIn(S, "m3");
    const server = fakeServer();
    let undone = false;
    await flush(async (items) => {
      const answer = await server.send(items);
      if (!undone) {
        undone = true;
        await undoCheckIn(S, "m3"); // the usher taps again during the request
      }
      return answer;
    });
    // The void was queued and sent in the same round.
    expect(server.calls.map((c) => c.map((i) => i.kind))).toEqual([["checkin"], ["void"]]);
    expect(server.records.size).toBe(0);
    expect(await pendingCount()).toBe(0);
  });

  it("merges other ushers' check-ins and voids", async () => {
    await mergeServerRecords(S, [
      {
        id: "a1",
        member_id: "m5",
        checked_in_at: "2026-12-13T06:00:00Z",
        method: "gate",
        voided_at: null,
      },
      {
        id: "a2",
        member_id: "m6",
        checked_in_at: "2026-12-13T06:01:00Z",
        method: "early_arrival_by_leader",
        voided_at: null,
      },
    ]);
    expect(await db.checkins.count()).toBe(2);
    await mergeServerRecords(S, [
      {
        id: "a1",
        member_id: "m5",
        checked_in_at: "2026-12-13T06:00:00Z",
        method: "gate",
        voided_at: "2026-12-13T06:05:00Z",
      },
    ]);
    expect(await db.checkins.get(`${S}:m5`)).toBeUndefined();
    expect((await db.checkins.get(`${S}:m6`))?.method).toBe("early_arrival_by_leader");
  });

  it("a void queued here wins over the server's stale copy", async () => {
    const server = fakeServer();
    await checkIn(S, "m7");
    await flush(server.send);
    const att = (await db.checkins.get(`${S}:m7`))!.attendance_id;
    await undoCheckIn(S, "m7");
    await mergeServerRecords(S, [
      {
        id: att,
        member_id: "m7",
        checked_in_at: "2026-12-13T06:00:00Z",
        method: "gate",
        voided_at: null,
      },
    ]);
    expect(await db.checkins.get(`${S}:m7`)).toBeUndefined();
  });
});

describe("department register marks (ADR-039)", () => {
  const M = "meeting-1";
  const queuedMarks = async () =>
    (await db.outbox.toArray())
      .map((e) => e.item)
      .filter((i): i is MeetingMarkItem => i.kind === "meeting_mark");

  it("marks offline, then one sync; only the latest mark per person is sent", async () => {
    await setMark(M, "m1", { status: "present" });
    await setMark(M, "m1", { status: "late" }); // changed their mind before syncing
    await setMark(M, "m2", { status: "absent", absence_reason: "travel" });
    expect((await queuedMarks()).map((i) => [i.member_id, i.status])).toEqual([
      ["m1", "late"],
      ["m2", "absent"],
    ]);
    const server = fakeServer();
    expect(await flush(server.send)).toEqual([]);
    expect(server.marks.get(`${M}:m1`)?.status).toBe("late");
    expect((await db.marks.get(markKey(M, "m1")))?.pending).toBe(false);
    expect(await pendingCount()).toBe(0);
  });

  it("an absence without a reason waits on the phone", async () => {
    await setMark(M, "m1", { status: "absent" });
    expect(await queuedMarks()).toEqual([]);
    expect(await draftCount(M)).toBe(1);
    await setMark(M, "m1", { status: "absent", absence_reason: "other" }); // Other needs a note
    expect(await queuedMarks()).toEqual([]);
    await setMark(M, "m1", { status: "absent", absence_reason: "other", note: "Exams" });
    expect((await queuedMarks()).map((i) => i.note)).toEqual(["Exams"]);
    expect(await draftCount(M)).toBe(0);
  });

  it("mark all present skips people already marked", async () => {
    await setMark(M, "m1", { status: "absent", absence_reason: "sick" });
    expect(await markAllPresent(M, ["m1", "m2", "m3"])).toBe(2);
    expect((await db.marks.get(markKey(M, "m1")))?.status).toBe("absent");
    expect((await queuedMarks()).length).toBe(3);
  });

  it("another phone's later mark wins; this phone takes the server's answer", async () => {
    const server = fakeServer();
    server.marks.set(`${M}:m1`, {
      id: "theirs",
      meeting_id: M,
      member_id: "m1",
      status: "present",
      absence_reason: null,
      note: null,
      is_guest: false,
      marked_at: "2999-01-01T00:00:00Z",
    });
    await setMark(M, "m1", { status: "absent", absence_reason: "sick" });
    await flush(server.send);
    const local = await db.marks.get(markKey(M, "m1"));
    expect([local?.status, local?.pending]).toEqual(["present", false]);
  });

  it("a mark changed while the batch was in flight is not undone or voided", async () => {
    await setMark(M, "m1", { status: "present" });
    const server = fakeServer();
    let changed = false;
    await flush(async (items) => {
      const answer = await server.send(items);
      if (!changed) {
        changed = true;
        await setMark(M, "m1", { status: "late" });
      }
      return answer;
    });
    expect(server.calls.map((c) => c.map((i) => i.kind))).toEqual([
      ["meeting_mark"],
      ["meeting_mark"],
    ]);
    expect(server.marks.get(`${M}:m1`)?.status).toBe("late");
    expect((await db.marks.get(markKey(M, "m1")))?.status).toBe("late");
  });

  it("a rejected mark is reported and dropped from the phone", async () => {
    await db.meetings.put({
      id: M,
      department_id: "d",
      schedule_id: null,
      title: "Worship practice",
      type: "practice",
      starts_at: "2026-12-12T13:00:00Z",
      venue: null,
      locked: false,
      locks_at: "2026-12-14T13:00:00Z",
      department: { id: "d", name: "Worship", path: ["Worship"], leaders: [] },
      people: [{ id: "m1", full_name: "Grace W", category: "woman", role: null, is_guest: false }],
    });
    await setMark(M, "m1", { status: "present" });
    const problems = await flush(async (items) =>
      items.map((i) => ({
        id: i.id,
        kind: i.kind,
        status: "rejected" as const,
        reason: "This register is locked.",
      })),
    );
    expect(problems).toEqual([{ name: "Grace W", reason: "This register is locked." }]);
    expect(await db.marks.get(markKey(M, "m1"))).toBeUndefined();
  });

  it("server marks merge, but never over this phone's unsent ones", async () => {
    await setMark(M, "m1", { status: "late" });
    const server = (member: string, status: ServerMark["status"]): ServerMark => ({
      id: `s-${member}`,
      meeting_id: M,
      member_id: member,
      status,
      absence_reason: null,
      note: null,
      is_guest: false,
      marked_at: "2026-12-12T13:05:00Z",
    });
    await mergeServerMarks(M, [server("m1", "present"), server("m2", "present")]);
    expect((await db.marks.get(markKey(M, "m1")))?.status).toBe("late");
    expect((await db.marks.get(markKey(M, "m2")))?.pending).toBe(false);
  });
});

describe("outside guests (R-49, ADR-050)", () => {
  const M = "meeting-g";
  const meetingRow = {
    id: M,
    department_id: "d",
    schedule_id: null,
    title: "Practice",
    type: "practice" as const,
    starts_at: new Date().toISOString(),
    venue: null,
    locked: false,
    locks_at: new Date(Date.now() + 48 * 3_600_000).toISOString(),
    department: { id: "d", name: "Worship", path: ["Worship"], leaders: [] },
    people: [],
  };
  const guests = async () => (await db.meetings.get(M))?.outside_guests ?? [];
  const kinds = async () => (await db.outbox.toArray()).map((e) => e.item.kind);

  beforeEach(async () => {
    await db.meetings.put(meetingRow);
  });

  it("adds offline at once, then syncs once", async () => {
    await addOutsideGuest(M, "  Bishop   Joyce Anene ", "Guest speaker");
    const [g] = await guests();
    expect([g.full_name, g.note, g.pending]).toEqual(["Bishop Joyce Anene", "Guest speaker", true]);
    expect(await kinds()).toEqual(["meeting_guest"]);
    const server = fakeServer();
    expect(await flush(server.send)).toEqual([]);
    expect((await guests())[0].pending).toBe(false);
    expect(await pendingCount()).toBe(0);
  });

  it("removing an unsent guest sends nothing; removing a sent one queues a removal", async () => {
    const unsent = await addOutsideGuest(M, "Pastor Wekesa", null);
    await removeOutsideGuest(M, unsent.id);
    expect(await guests()).toEqual([]);
    expect(await pendingCount()).toBe(0);

    const sent = await addOutsideGuest(M, "Rev. Otieno", null);
    await flush(fakeServer().send);
    await removeOutsideGuest(M, sent.id);
    expect(await guests()).toEqual([]);
    expect(await kinds()).toEqual(["meeting_guest_remove"]);
  });

  it("the server's list merges with this phone's unsent adds and removals", async () => {
    const mine = await addOutsideGuest(M, "Unsent Guest", null);
    const server = [
      { id: "s1", meeting_id: M, full_name: "Other Phone", note: null, added_at: "2026-12-12" },
      { id: "s2", meeting_id: M, full_name: "Being Removed", note: null, added_at: "2026-12-12" },
    ];
    await db.outbox.add({
      item: {
        kind: "meeting_guest_remove",
        id: "q1",
        meeting_id: M,
        guest_id: "s2",
        removed_at: new Date().toISOString(),
      },
      created_at: new Date().toISOString(),
    });
    await mergeServerGuests(M, server);
    expect((await guests()).map((g) => [g.id, g.pending])).toEqual([
      ["s1", false],
      [mine.id, true],
    ]);
  });

  it("a rejected guest is reported and dropped from the phone", async () => {
    await addOutsideGuest(M, "Late Visitor", null);
    const problems = await flush(async (items) =>
      items.map((i) => ({
        id: i.id,
        kind: i.kind,
        status: "rejected" as const,
        reason: "This register is locked.",
      })),
    );
    expect(problems).toEqual([{ name: "Late Visitor", reason: "This register is locked." }]);
    expect(await guests()).toEqual([]);
  });

  it("removed while the add was in flight: the server copy is removed", async () => {
    const g = await addOutsideGuest(M, "Quick Change", null);
    const server = fakeServer();
    let first = true;
    await flush(async (items) => {
      if (first) await removeOutsideGuest(M, g.id); // drops the unsent add mid-flight
      first = false;
      return server.send(items);
    });
    expect(server.calls.map((batch) => batch.map((i) => i.kind))).toEqual([
      ["meeting_guest"],
      ["meeting_guest_remove"],
    ]);
    expect(await pendingCount()).toBe(0);
    expect(await guests()).toEqual([]);
  });
});
