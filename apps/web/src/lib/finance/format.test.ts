import { describe, expect, it } from "vitest";

import {
  changeVs,
  formatAmountInput,
  kes,
  longDay,
  nairobiToday,
  parseAmount,
  shares,
  shiftMonth,
} from "@/lib/finance/format";

describe("amounts", () => {
  it("parses what people type", () => {
    expect(parseAmount("48,500")).toBe(4_850_000);
    expect(parseAmount("48500.5")).toBe(4_850_050);
    expect(parseAmount(" 1 200 ")).toBe(120_000);
    expect(parseAmount("0")).toBeNull();
    expect(parseAmount("12.345")).toBeNull();
    expect(parseAmount("abc")).toBeNull();
  });

  it("formats while typing and for display", () => {
    expect(formatAmountInput("48500")).toBe("48,500");
    expect(formatAmountInput("1234567.891")).toBe("1,234,567.89");
    expect(formatAmountInput("007")).toBe("7");
    expect(kes(41_235_000)).toBe("KES 412,350");
    expect(kes(150)).toBe("KES 1.50");
  });
});

describe("months", () => {
  it("compares with the previous month", () => {
    expect(changeVs(6, "2026-10")).toBe("▲ 6% vs October");
    expect(changeVs(-3, "2026-10")).toBe("▼ 3% vs October");
    expect(changeVs(0, "2026-10")).toBe("Same as October");
    expect(changeVs(null, "2026-10")).toBeNull();
    expect(shiftMonth("2026-01", -1)).toBe("2025-12");
    expect(shiftMonth("2026-12", 1)).toBe("2027-01");
  });

  it("splits the month by type", () => {
    expect(
      shares([
        { type: "tithe", total_cents: 300 },
        { type: "offering", total_cents: 100 },
        { type: "thanksgiving", total_cents: 0 },
      ]),
    ).toEqual([
      { type: "tithe", percent: 75 },
      { type: "offering", percent: 25 },
    ]);
  });

  it("shows dates in Nairobi", () => {
    expect(nairobiToday(new Date("2026-12-06T22:30:00Z"))).toBe("2026-12-07");
    expect(longDay("2026-12-06")).toBe("Sun 6 Dec 2026");
  });
});
