import { describe, expect, it } from "vitest";

import type { Me } from "@/lib/api/types";

import { bottomNav, visibleNav } from "./nav";

function me(perms: string[]): Me {
  return {
    user: {
      id: "u",
      display_name: "Test",
      email: null,
      phone: null,
      member_id: null,
      is_active: true,
      must_change_password: false,
      last_login_at: null,
      roles: [],
    },
    permissions: Object.fromEntries(perms.map((p) => [p, "church"])),
    home: "/dashboard",
  };
}

const keys = (m: Me) => visibleNav(m).map((i) => i.key);

describe("visibleNav", () => {
  it("shows nothing when logged out", () => {
    expect(visibleNav(null)).toEqual([]);
  });

  it("gives a gate usher only the gate register", () => {
    expect(keys(me(["attendance.gate", "visitors.quick_add"]))).toEqual(["gate"]);
  });

  it("gives the super admin members and settings but not finance", () => {
    expect(keys(me(["settings.manage", "roles.manage", "audit.view", "members.view"]))).toEqual([
      "members",
      "settings",
    ]);
  });

  it("shows settings to a treasurer (sensitive holder, ADR-026) but no dashboard", () => {
    expect(keys(me(["finance.record", "finance.verify"]))).toEqual(["finance", "settings"]);
  });

  it("department leader sees team screens without finance or settings", () => {
    const k = keys(
      me([
        "dashboard.department",
        "members.view",
        "attendance.view_live",
        "meetings.manage",
        "followups.view",
        "reports.department",
      ]),
    );
    expect(k).toEqual([
      "dashboard",
      "members",
      "gate",
      "attendance", // Absent list for their department (R-50 C)
      "departments",
      "followups",
      "reports",
      "events",
    ]);
  });
});

describe("bottomNav", () => {
  it("usher gets only the raised Register button", () => {
    const b = bottomNav(me(["attendance.gate"]));
    expect(b.left).toEqual([]);
    expect(b.center?.key).toBe("gate");
    expect(b.right).toEqual([]);
  });

  it("secretary gets Home, Members, Register, Messages", () => {
    const b = bottomNav(
      me(["dashboard.church", "members.view", "attendance.gate", "messages.send"]),
    );
    expect(b.left.map((i) => i.key)).toEqual(["dashboard", "members"]);
    expect(b.center?.key).toBe("gate");
    expect(b.right.map((i) => i.key)).toEqual(["messages"]);
  });
});
