import { describe, expect, it } from "vitest";

import {
  closedLine,
  followupLine,
  logLine,
  ordinal,
  visitorBadge,
  visitorDetail,
  visitorStatus,
} from "./format";
import type { Followup, Visitor } from "./types";

function visitor(over: Partial<Visitor> = {}): Visitor {
  return {
    id: "v1",
    full_name: "Collins Omondi",
    category: "man",
    location: null,
    phone: null,
    first_visit_date: "2026-11-01",
    invited_by: "John Mwangi",
    visits: 2,
    last_seen: "2026-11-08",
    missed: 3,
    sundays: [],
    group: "need",
    followup_id: "f1",
    last_log: null,
    membership_suggestion_id: null,
    ...over,
  };
}

function followup(over: Partial<Followup> = {}): Followup {
  return {
    id: "f1",
    kind: "member_absent_sundays",
    status: "open",
    opened_at: "2026-12-14T05:00:00Z",
    closed_at: null,
    closed_reason: null,
    closed_by: null,
    detail: { missed: 4 },
    department: null,
    member: {
      id: "m1",
      full_name: "Peter Kamau",
      category: "man",
      status: "member",
      location: "Ruaka",
      phone: null,
      departments: [],
    },
    last_log: null,
    logs: null,
    log_count: 0,
    ...over,
  };
}

describe("visit wording (PRD 6.2)", () => {
  it("uses ordinals", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22, 112].map(ordinal)).toEqual([
      "1st",
      "2nd",
      "3rd",
      "4th",
      "11th",
      "12th",
      "13th",
      "21st",
      "22nd",
      "112th",
    ]);
    expect(visitorBadge(2)).toBe("Visitor · 2nd visit");
    expect(visitorBadge(0)).toBe("Visitor");
  });

  it("describes the first visit and who invited them", () => {
    expect(visitorDetail(visitor())).toBe("First visit 1 Nov · Invited by John Mwangi");
    expect(visitorDetail(visitor({ invited_by: null }))).toBe("First visit 1 Nov · Walked in");
  });
});

describe("visitor status line", () => {
  it("asks for follow-up when overdue", () => {
    expect(visitorStatus(visitor(), "2026-11-29")).toEqual({
      text: "Missed last 3 Sundays — follow up",
      tone: "warning",
    });
  });

  it("says when they last came", () => {
    const v = visitor({ group: "attending", last_seen: "2026-11-29", visits: 2 });
    expect(visitorStatus(v, "2026-11-29").text).toBe("Came last Sunday · 2nd visit");
    expect(visitorStatus({ ...v, last_seen: "2026-11-22" }, "2026-11-29").text).toBe(
      "Last came 22 Nov · 2nd visit",
    );
  });

  it("shows the last log once followed up", () => {
    const v = visitor({
      group: "followed",
      last_log: {
        id: "l",
        method: "call",
        outcome: "will_come",
        note: null,
        by: null,
        at: "2026-11-30T06:00:00Z",
      },
    });
    expect(visitorStatus(v, "2026-11-29").text).toBe("Called 30 Nov · Will come");
  });
});

describe("follow-up lines", () => {
  it("explains each kind", () => {
    expect(followupLine(followup())).toBe("Missed 4 Sundays in a row");
    expect(followupLine(followup({ kind: "visitor_not_returned", detail: { missed: 1 } }))).toBe(
      "Hasn't come back for 1 Sunday",
    );
    expect(followupLine(followup({ kind: "membership_suggestion", detail: { visits: 4 } }))).toBe(
      "Came 4 Sundays · ready to become a member",
    );
    expect(
      followupLine(
        followup({
          kind: "dept_meetings_missed",
          department: { id: "d", name: "Choir" },
          detail: { missed: 3, reasons: ["travel", "sick", "travel"] },
        }),
      ),
    ).toBe("Missed 3 Choir meetings in a row · Travel, Sick");
  });

  it("explains how it closed", () => {
    const closed = { status: "closed" as const, closed_at: "2026-12-20T07:00:00Z" };
    expect(closedLine(followup({ ...closed, closed_reason: "auto_returned" }))).toBe(
      "Came back 20 Dec",
    );
    expect(closedLine(followup({ ...closed, closed_reason: "dismissed", closed_by: "Ruth" }))).toBe(
      "Dismissed 20 Dec by Ruth",
    );
    expect(logLine({ method: "sms", outcome: "no_answer", at: "2026-12-20T21:30:00Z" })).toBe(
      "Texted 21 Dec · No answer",
    ); // 00:30 in Nairobi is the next day
  });
});
