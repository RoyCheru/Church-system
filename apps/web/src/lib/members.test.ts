import { describe, expect, it } from "vitest";

import type { DepartmentNode } from "@/lib/api/types";

import {
  ageLine,
  categoryOf,
  contactLinks,
  departmentLine,
  departmentPath,
  flattenDepartments,
  memberQuery,
} from "./members";

describe("categoryOf (ADR-009, mirrors the API)", () => {
  it("derives the category from gender and age group", () => {
    expect(categoryOf("male", "adult")).toBe("man");
    expect(categoryOf("female", "adult")).toBe("woman");
    expect(categoryOf("female", "child")).toBe("child");
    expect(categoryOf("male", "child")).toBe("child");
    expect(categoryOf("", "adult")).toBeNull();
  });
});

describe("memberQuery", () => {
  it("maps chips to API filters", () => {
    expect(memberQuery({ chip: "men" })).toBe("category=man&page_size=25");
    expect(memberQuery({ chip: "visitors" })).toBe("status=visitor&page_size=25");
    expect(memberQuery({ chip: "all" })).toBe("page_size=25");
  });
  it("adds search, department, location and page", () => {
    const q = new URLSearchParams(
      memberQuery({ q: "  grace ", departmentId: "d1", location: "Ruaka", page: 2 }),
    );
    expect(q.get("q")).toBe("grace");
    expect(q.get("department_id")).toBe("d1");
    expect(q.get("location")).toBe("Ruaka");
    expect(q.get("page")).toBe("2");
  });
});

const node = (id: string, name: string, sub: DepartmentNode[] = []): DepartmentNode => ({
  id,
  name,
  description: null,
  parent_id: null,
  member_count: 0,
  direct_member_count: 0,
  leaders: [],
  can_manage: false,
  sub_teams: sub,
});

describe("departments", () => {
  it("flattens a tree with paths and depth", () => {
    const flat = flattenDepartments([
      node("w", "Worship", [node("c", "Choir", [node("s", "Sopranos")])]),
      node("y", "Youth"),
    ]);
    expect(flat).toEqual([
      { id: "w", label: "Worship", depth: 0 },
      { id: "c", label: "Worship › Choir", depth: 1 },
      { id: "s", label: "Worship › Choir › Sopranos", depth: 2 },
      { id: "y", label: "Youth", depth: 0 },
    ]);
  });
  it("formats department paths and card lines", () => {
    expect(departmentPath({ name: "Choir", parent_name: "Worship" })).toBe("Worship › Choir");
    const base = {
      parent_name: null,
      role_in_department: null,
      joined_at: null,
      is_member: true,
    };
    expect(
      departmentLine([
        { ...base, id: "1", name: "Worship", leader_kind: "leader" },
        { ...base, id: "2", name: "Intercessors", leader_kind: null },
      ]),
    ).toBe("Worship · Leader · Intercessors");
  });
});

describe("profile helpers", () => {
  it("builds device links from E.164", () => {
    expect(contactLinks("+254712330721")).toEqual({
      call: "tel:+254712330721",
      sms: "sms:+254712330721",
      whatsapp: "https://wa.me/254712330721",
    });
    expect(contactLinks(null)).toBeNull();
  });
  it("describes age", () => {
    expect(ageLine({ age_group: "adult", birth_year: 1988, date_of_birth: null })).toBe(
      "Adult · born 1988",
    );
    expect(ageLine({ age_group: "child", birth_year: null, date_of_birth: "2016-03-12" })).toBe(
      "Child · born 12 Mar 2016",
    );
    expect(ageLine({ age_group: "adult", birth_year: null, date_of_birth: null })).toBe("Adult");
  });
});
