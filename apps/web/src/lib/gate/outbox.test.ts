import "fake-indexeddb/auto";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { GateDb, setGateDb, type GatePerson, type SyncItem } from "@/lib/gate/db";
import {
  addVisitor,
  checkIn,
  flush,
  mergeServerRecords,
  pendingCount,
  undoCheckIn,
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
  const send = async (items: SyncItem[]): Promise<SyncResult[]> => {
    calls.push(items);
    return items.map((item) => {
      if (item.kind === "void") {
        for (const [k, v] of records) if (v === item.attendance_id) records.delete(k);
        return { id: item.id, kind: item.kind, status: "ok" };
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
  return { records, calls, send };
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
