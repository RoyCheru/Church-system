import { describe, expect, it } from "vitest";

import {
  reviewCounts,
  withLeftOut,
  OPT_OUT,
  barShares,
  centsToShillings,
  composeUnits,
  insertAt,
  kes,
  progressText,
  shillingsToCents,
  smsUnits,
} from "@/lib/messages/format";
import type { AudiencePerson, Message } from "@/lib/messages/types";

function msg(
  over: Omit<Partial<Message>, "counts"> & { counts?: Partial<Message["counts"]> } = {},
): Message {
  return {
    id: "m",
    title: "Women",
    body: "Hi",
    audience: {},
    status: "sending",
    source: "manual",
    scheduled_for: null,
    started_at: null,
    finished_at: null,
    created_at: "2026-12-09T10:00:00Z",
    created_by: null,
    event_id: null,
    resend_of: null,
    units: 0,
    cost_cents: 0,
    ...over,
    counts: {
      total: 412,
      queued: 0,
      submitted: 0,
      sent: 0,
      delivered: 0,
      failed: 0,
      skipped: 0,
      cancelled: 0,
      ...over.counts,
    },
  };
}

describe("smsUnits", () => {
  it("counts GSM-7 and Unicode parts like the API", () => {
    expect(smsUnits("a".repeat(160))).toEqual({ chars: 160, units: 1, unicode: false });
    expect(smsUnits("a".repeat(161)).units).toBe(2);
    expect(smsUnits("a".repeat(307)).units).toBe(3);
    expect(smsUnits("€".repeat(80)).chars).toBe(160);
    expect(smsUnits("Habari 🙏").unicode).toBe(true);
    expect(smsUnits("ś".repeat(71)).units).toBe(2);
  });

  it("includes the opt-out line and a name in the compose count", () => {
    const u = composeUnits("Hello {first_name}");
    expect(u.chars).toBe("Hello Wanjiru".length + OPT_OUT.length);
    expect(composeUnits("x".repeat(140)).units).toBe(2);
  });
});

describe("money", () => {
  it("converts shillings and cents", () => {
    expect(shillingsToCents("0.5")).toBe(50);
    expect(shillingsToCents("")).toBe(0);
    expect(shillingsToCents("-3")).toBe(0);
    expect(centsToShillings(80)).toBe("0.80");
    expect(centsToShillings(100)).toBe("1");
    expect(kes(41200)).toBe("KES 412");
    expect(kes(150)).toBe("KES 1.50");
  });
});

describe("progress", () => {
  it("shows progress while sending and the outcome when done", () => {
    expect(progressText(msg({ counts: { sent: 100, failed: 20, queued: 292 } }))).toBe(
      "120 of 412 sent",
    );
    expect(
      progressText(msg({ status: "done", counts: { sent: 400, delivered: 390, failed: 12 } })),
    ).toBe("390 delivered · 10 pending · 12 failed");
    expect(progressText(msg({ status: "scheduled" }))).toBe("Scheduled for 412 people");
    const b = barShares(msg({ counts: { total: 4, delivered: 2, sent: 3, failed: 1 } }));
    expect(b).toEqual({ delivered: 50, pending: 25, failed: 25 });
  });
});

describe("insertAt", () => {
  it("inserts a variable with a space before it", () => {
    expect(insertAt("Hello", null, "{first_name}")).toEqual(["Hello {first_name}", 18]);
    expect(insertAt("Hi , welcome", 3, "{first_name}")).toEqual(["Hi {first_name}, welcome", 15]);
    expect(insertAt("", null, "{event}")).toEqual(["{event}", 7]);
  });
});

describe("leaving people out (R-51)", () => {
  const person = (id: string, skip: AudiencePerson["skip_reason"] = null): AudiencePerson => ({
    id,
    full_name: id,
    phone: skip ? null : "+254711000000",
    skip_reason: skip,
  });

  it("adds the left-out ids in a stable order, and nothing when none", () => {
    expect(withLeftOut({ kind: "women" }, new Set())).toEqual({ kind: "women" });
    expect(withLeftOut({ kind: "women" }, new Set(["b", "a"]))).toEqual({
      kind: "women",
      excluded_ids: ["a", "b"],
    });
  });

  it("counts only people who can get SMS", () => {
    const people = [person("a"), person("b"), person("c", "no_phone")];
    expect(reviewCounts(people, new Set())).toEqual({ reachable: 2, ticked: 2 });
    expect(reviewCounts(people, new Set(["a"]))).toEqual({ reachable: 2, ticked: 1 });
  });
});
