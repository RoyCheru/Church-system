import type { Me } from "@/lib/api/types";

/** UI hint only — the server enforces every permission. */
export function hasAny(me: Me | null | undefined, perms: readonly string[]): boolean {
  if (!me) return false;
  return perms.some((p) => p in me.permissions);
}

export function hasChurch(me: Me | null | undefined, perm: string): boolean {
  return me?.permissions[perm] === "church";
}

export const SENSITIVE_PREFIXES = ["finance.", "pastoral_notes."];
export const SENSITIVE_KEYS_EXTRA = ["members.approve_deletion"];

export function isSensitive(key: string): boolean {
  return SENSITIVE_PREFIXES.some((p) => key.startsWith(p)) || SENSITIVE_KEYS_EXTRA.includes(key);
}

/** ADR-026: who may view Users & roles. */
export function canViewRoleAdmin(me: Me | null | undefined): boolean {
  if (!me) return false;
  return "roles.manage" in me.permissions || Object.keys(me.permissions).some(isSensitive);
}

/** Can this user toggle this permission on a role? Mirrors app/authz/grants.py. */
export function canTogglePermission(me: Me | null | undefined, key: string): boolean {
  if (!me) return false;
  return isSensitive(key) ? hasChurch(me, key) : "roles.manage" in me.permissions;
}
