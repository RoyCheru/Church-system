import { describe, expect, it } from "vitest";

import type { ImportRowView, ImportSummary, Me } from "@/lib/api/types";

import {
  bottomLine,
  canImport,
  categoryLine,
  confidenceTone,
  currentStep,
  filterRows,
  importButtonLabel,
  leadIssue,
  pendingPages,
  rowTone,
  sourceLabel,
} from "./imports";

function me(perms: Record<string, "church" | string[]>): Me {
  return {
    user: {
      id: "u",
      display_name: "Test",
      email: null,
      phone: null,
      member_id: "m",
      is_active: true,
      must_change_password: false,
      last_login_at: null,
      roles: [],
    },
    permissions: perms,
    home: "/",
  } as Me;
}

function row(over: Partial<ImportRowView> = {}): ImportRowView {
  return {
    id: "r",
    row_no: 2,
    page: null,
    full_name: "Grace Wanjiru",
    phone: null,
    phone_raw: null,
    location: null,
    gender: "female",
    gender_raw: null,
    age_group: "adult",
    birth_year: null,
    category: "woman",
    section_heading: null,
    notes: null,
    confidence: null,
    guessed: [],
    confirmed: false,
    issues: [],
    needs_review: false,
    duplicate: null,
    decision: "import",
    resulting_member_id: null,
    ...over,
  };
}

const summary: ImportSummary = {
  rows: 48,
  men: 18,
  women: 21,
  children: 9,
  need_review: 3,
  duplicates: 1,
  duplicates_skipped: 1,
  will_import: 47,
  will_merge: 0,
  will_skip: 1,
  pages_pending: 0,
  pages_failed: 0,
  can_commit: false,
};

describe("import permissions", () => {
  it("needs church-wide members.import", () => {
    expect(canImport(me({ "members.import": "church" }))).toBe(true);
    expect(canImport(me({ "members.import": ["d1"] }))).toBe(false);
    expect(canImport(me({ "members.edit": "church" }))).toBe(false);
    expect(canImport(null)).toBe(false);
  });
});

describe("review rows", () => {
  const dup = row({
    duplicate: { member: { id: "m", full_name: "Grace Wanjiru" }, row_no: null },
    decision: "skip",
    issues: [{ code: "duplicate", level: "duplicate", message: "Possible duplicate" }],
  });
  const guess = row({
    needs_review: true,
    issues: [{ code: "gender_guessed", level: "warning", message: "Gender guessed" }],
  });
  const broken = row({
    needs_review: true,
    issues: [
      { code: "gender_guessed", level: "warning", message: "Gender guessed" },
      { code: "phone_unreadable", level: "error", message: "Phone number unreadable" },
    ],
  });

  it("filters by chip", () => {
    const rows = [row(), dup, guess, broken];
    expect(filterRows(rows, "all")).toHaveLength(4);
    expect(filterRows(rows, "review")).toEqual([guess, broken]);
    expect(filterRows(rows, "duplicates")).toEqual([dup]);
  });

  it("shows errors before warnings, and colours rows", () => {
    expect(leadIssue(broken)?.code).toBe("phone_unreadable");
    expect(rowTone(broken)).toBe("error");
    expect(rowTone(guess)).toBe("warning");
    expect(rowTone(dup)).toBe("error");
    expect(rowTone(row())).toBe("none");
    expect(rowTone(row({ ...guess, decision: "skip" }))).toBe("none");
  });

  it("grades confidence", () => {
    expect(confidenceTone(98)).toBe("good");
    expect(confidenceTone(74)).toBe("fair");
    expect(confidenceTone(61)).toBe("poor");
    expect(confidenceTone(null)).toBeNull();
  });
});

describe("summary text", () => {
  it("matches the mockup wording", () => {
    expect(categoryLine(summary)).toBe("18 men · 21 women · 9 children");
    expect(importButtonLabel(summary)).toBe("Import 47 members");
    expect(bottomLine(summary)).toEqual([
      "3 need review",
      "1 duplicate will be skipped",
      "47 members will be added",
    ]);
    expect(categoryLine({ men: 1, women: 1, children: 1 })).toBe("1 man · 1 woman · 1 child");
  });

  it("counts merges and pending pages", () => {
    const s = { ...summary, need_review: 1, will_merge: 2, pages_pending: 1 };
    expect(importButtonLabel(s)).toBe("Import 49 members");
    expect(bottomLine(s)[0]).toBe("1 page still to read");
    expect(bottomLine(s)).toContain("1 needs review");
  });

  it("labels the source and step", () => {
    expect(sourceLabel({ source: "image", page_count: 2, filename: null })).toBe(
      "Photo of paper register · 2 pages",
    );
    expect(sourceLabel({ source: "sheet", page_count: 0, filename: "list.xlsx" })).toBe(
      "Spreadsheet · list.xlsx",
    );
    expect(currentStep({ status: "reading" })).toBe("read");
    expect(currentStep({ status: "review" })).toBe("review");
    expect(currentStep({ status: "completed" })).toBe("save");
    expect(
      pendingPages([
        { page_no: 1, status: "done" },
        { page_no: 2, status: "pending" },
      ]),
    ).toEqual([2]);
  });
});
