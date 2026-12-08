import { describe, expect, it } from "vitest";

import {
  changeText,
  dayMonth,
  eventParts,
  initials,
  monthName,
  percent,
  share,
  trendText,
} from "./format";

describe("dashboard wording", () => {
  it("formats Nairobi calendar dates without shifting the day", () => {
    expect(dayMonth("2026-11-29")).toBe("29 Nov");
    expect(monthName("2026-10-01")).toBe("October");
    expect(monthName("2026-12-01", true)).toBe("December 2026");
  });

  it("says how this month compares", () => {
    expect(trendText(3, "2026-10-01")).toBe("3% up on October");
    expect(trendText(-4, "2026-10-01")).toBe("4% down on October");
    expect(trendText(0, "2026-10-01")).toBe("Same as October");
    expect(trendText(null, "2026-10-01")).toBe("No figures for October to compare");
    expect(changeText(7, "2026-10-01")).toBe("7 more than October");
    expect(changeText(-2, "2026-10-01")).toBe("2 fewer than October");
  });

  it("shows counts for small teams and percentages otherwise (ADR-041)", () => {
    expect(share(3, 4, true)).toBe("3 of 4");
    expect(share(5, 8, false)).toBe("63%"); // 62.5 rounds half up, as on the server
    expect(share(0, 0, true)).toBe("–");
    expect(percent(null)).toBe("–");
    expect(percent(68)).toBe("68%");
  });

  it("makes initials", () => {
    expect(initials("Peter Kamau")).toBe("PK");
    expect(initials("Grace Wanjiru Njeri")).toBe("GN");
    expect(initials("Esther")).toBe("E");
  });

  it("splits an event time in Nairobi, across midnight", () => {
    // 31 Dec 2026, 9:00 pm to 12:30 am Nairobi.
    const p = eventParts("2026-12-31T18:00:00+00:00", "2026-12-31T21:30:00+00:00");
    expect(p).toMatchObject({ month: "DEC", day: "31", weekday: "Thursday", weekdayShort: "THU" });
    expect(p.time).toBe("9:00 pm – 12:30 am");
    expect(p.date).toBe("2026-12-31");
    // 11 pm UTC on 31 Dec is already 1 Jan in Nairobi.
    expect(eventParts("2026-12-31T23:00:00+00:00").date).toBe("2027-01-01");
  });
});
