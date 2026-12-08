import "fake-indexeddb/auto";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GateDb, setGateDb, type LocalMeeting } from "@/lib/gate/db";

const apiMock = vi.fn();
vi.mock("@/lib/api/client", () => ({ api: (...args: unknown[]) => apiMock(...args) }));

const { refreshMeetingsPack } = await import("@/lib/gate/meetings");
const { setMark } = await import("@/lib/gate/outbox");

const HOUR = 3_600_000;
let db: GateDb;
let n = 0;

function meeting(id: string, hoursFromNow: number): LocalMeeting {
  const starts = new Date(Date.now() + hoursFromNow * HOUR).toISOString();
  return {
    id,
    department_id: "d",
    schedule_id: null,
    title: `Meeting ${id}`,
    type: "practice",
    starts_at: starts,
    venue: null,
    locked: false,
    locks_at: starts,
    department: { id: "d", name: "Worship", path: ["Worship"], leaders: [] },
    people: [],
  };
}

beforeEach(() => {
  db = new GateDb(`test-meetings-${++n}`);
  setGateDb(db);
  apiMock.mockReset();
});

afterEach(async () => {
  await db.delete();
  setGateDb(null);
});

describe("meetings pack refresh", () => {
  it("keeps registers opened from further back; drops removed and expired ones", async () => {
    await db.meetings.bulkPut([
      meeting("old-opened", -10 * 24), // opened by hand 10 days ago: stays
      meeting("expired", -40 * 24), // over a month old: goes
      meeting("removed", 5), // inside the pack window but no longer listed: goes
      meeting("queued", 6), // not listed, but a mark waits to be sent: stays
    ]);
    await setMark("queued", "m1", { status: "present" });
    apiMock.mockResolvedValue({
      as_of: new Date().toISOString(),
      meetings: [{ ...meeting("fresh", 2), marks: [] }],
    });
    expect(await refreshMeetingsPack()).toBe(1);
    const ids = (await db.meetings.toCollection().primaryKeys()).sort();
    expect(ids).toEqual(["fresh", "old-opened", "queued"]);
  });
});
