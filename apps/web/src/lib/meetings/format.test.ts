import { describe, expect, it } from "vitest";

import type { LocalMark } from "@/lib/gate/db";
import { meetingWhen, outsideText, registerCounts } from "@/lib/meetings/format";

const mark = (status: LocalMark["status"], extra: Partial<LocalMark> = {}): LocalMark => ({
  key: "k",
  meeting_id: "m",
  member_id: "p",
  status,
  absence_reason: null,
  note: null,
  is_guest: false,
  marked_at: "2026-12-12T13:00:00Z",
  pending: false,
  ...extra,
});

describe("meeting format", () => {
  it("shows church time as in the mockup header", () => {
    expect(meetingWhen("2026-12-05T13:00:00Z")).toBe("Sat 5 Dec, 4:00 pm");
  });

  it("counts late as present and separates absences still needing a reason", () => {
    const counts = registerCounts(
      [
        mark("present"),
        mark("late"),
        mark("absent", { absence_reason: "sick" }),
        mark("absent"),
        mark("absent", { absence_reason: "other" }),
      ],
      9,
    );
    expect(counts).toEqual({
      came: 2,
      late: 1,
      absentWithReason: 1,
      needsReason: 2,
      marked: 5,
      total: 9,
    });
  });
});

describe("outsideText", () => {
  it("is shown beside the counts only when there are outside guests", () => {
    expect(outsideText(0)).toBe("");
    expect(outsideText(1)).toBe(" · 1 outside guest");
    expect(outsideText(2)).toBe(" · 2 outside guests");
  });
});
