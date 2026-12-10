import { describe, expect, it } from "vitest";

import { filterAbsent, sundaysText, type AbsentPerson } from "@/lib/attendance/format";

const person = (over: Partial<AbsentPerson>): AbsentPerson => ({
  id: "p",
  full_name: "P",
  category: "woman",
  status: "member",
  consecutive_missed: 1,
  last_seen: null,
  visits: null,
  reason: null,
  departments: [],
  phone: null,
  followup_id: null,
  can_add_reason: true,
  ...over,
});

describe("sundaysText", () => {
  it("reads as X of Y Sundays (Z%)", () => {
    expect(sundaysText({ present: 3, sundays: 4, percent: 75 })).toBe("3 of 4 Sundays (75%)");
    expect(sundaysText({ present: 1, sundays: 1, percent: 100 })).toBe("1 of 1 Sunday (100%)");
    expect(sundaysText({ present: 0, sundays: 0, percent: null })).toBe("No Sundays counted yet");
  });
});

describe("filterAbsent", () => {
  const people = [
    person({ id: "a", consecutive_missed: 3 }),
    person({ id: "b", status: "visitor", consecutive_missed: 1 }),
    person({
      id: "c",
      consecutive_missed: 2,
      reason: { reason: "sick", label: "Sick", note: null, service_id: "s" },
    }),
  ];
  const ids = (f: Parameters<typeof filterAbsent>[1]) => filterAbsent(people, f).map((p) => p.id);
  it("filters as the chips say", () => {
    expect(ids("all")).toEqual(["a", "b", "c"]);
    expect(ids("no_reason")).toEqual(["a", "b"]);
    expect(ids("with_reason")).toEqual(["c"]);
    expect(ids("visitors")).toEqual(["b"]);
    expect(ids("missed2")).toEqual(["a", "c"]);
    expect(ids("missed3")).toEqual(["a"]);
  });
});
