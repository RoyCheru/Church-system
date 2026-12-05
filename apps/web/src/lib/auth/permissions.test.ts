import { describe, expect, it } from "vitest";

import type { Me } from "@/lib/api/types";

import { authorityFor, canAssignRole, canTogglePermission } from "./permissions";

function me(perms: string[]): Me {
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
    permissions: Object.fromEntries(perms.map((p) => [p, "church"])),
    home: "/",
  };
}

const bishop = me(["finance.record", "finance.grant", "pastoral_notes.grant", "members.view"]);
const treasurer = me(["finance.record", "finance.verify"]);
const admin = me(["roles.manage", "settings.manage"]);

describe("ADR-030 grant rules (mirror of app/authz/grants.py)", () => {
  it("maps sensitive keys to their grant key", () => {
    expect(authorityFor("finance.verify")).toBe("finance.grant");
    expect(authorityFor("pastoral_notes.view")).toBe("pastoral_notes.grant");
    expect(authorityFor("members.approve_deletion")).toBe("members.approve_deletion");
  });
  it("only the Bishop toggles finance and notes; nobody toggles grant keys", () => {
    expect(canTogglePermission(bishop, "finance.verify")).toBe(true);
    expect(canTogglePermission(treasurer, "finance.verify")).toBe(false);
    expect(canTogglePermission(admin, "finance.verify")).toBe(false);
    expect(canTogglePermission(admin, "members.view")).toBe(true);
    expect(canTogglePermission(bishop, "finance.grant")).toBe(false);
  });
  it("role assignment follows the same rules and never offers Bishop", () => {
    const treasurerRole = { system_key: "treasurer", permissions: ["finance.record"] };
    const bishopRole = { system_key: "bishop", permissions: ["finance.grant", "members.view"] };
    const secretaryRole = { system_key: "secretary", permissions: ["members.view"] };
    expect(canAssignRole(bishop, treasurerRole)).toBe(true);
    expect(canAssignRole(treasurer, treasurerRole)).toBe(false);
    expect(canAssignRole(admin, treasurerRole)).toBe(false);
    expect(canAssignRole(admin, secretaryRole)).toBe(true);
    expect(canAssignRole(admin, bishopRole)).toBe(false);
  });
});
