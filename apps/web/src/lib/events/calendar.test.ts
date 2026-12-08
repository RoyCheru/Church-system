import { describe, expect, it } from "vitest";

import { monthGrid, monthRange, nairobiToday, shiftMonth } from "./calendar";

describe("events calendar", () => {
  it("starts weeks on Monday (December 2026 begins on a Tuesday)", () => {
    const weeks = monthGrid("2026-12");
    expect(weeks).toHaveLength(5);
    expect(weeks[0]![0]).toBeNull();
    expect(weeks[0]![1]).toEqual({ date: "2026-12-01", day: 1, weekday: 1 });
    expect(weeks[0]![6]).toEqual({ date: "2026-12-06", day: 6, weekday: 6 }); // Sunday
    expect(weeks[4]![3]).toEqual({ date: "2026-12-31", day: 31, weekday: 3 });
    expect(weeks[4]![4]).toBeNull();
  });

  it("handles a month that starts on Monday and February", () => {
    expect(monthGrid("2027-02")[0]![0]?.date).toBe("2027-02-01");
    expect(monthGrid("2027-02").flat().filter(Boolean)).toHaveLength(28);
  });

  it("moves between months and years", () => {
    expect(shiftMonth("2026-12", 1)).toBe("2027-01");
    expect(shiftMonth("2027-01", -1)).toBe("2026-12");
    expect(shiftMonth("2026-03", -14)).toBe("2025-01");
    expect(monthRange("2027-02")).toEqual({ from: "2027-02-01", to: "2027-02-28" });
  });

  it("uses Nairobi for today", () => {
    expect(nairobiToday(new Date("2026-12-31T22:00:00Z"))).toBe("2027-01-01");
  });
});
