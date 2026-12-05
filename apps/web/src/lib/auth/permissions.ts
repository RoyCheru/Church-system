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

/** ADR-030: these live on the Bishop role only and can't be moved in the app. */
export const RESERVED_GRANT_KEYS = ["finance.grant", "pastoral_notes.grant"];

export function isReserved(key: string): boolean {
  return RESERVED_GRANT_KEYS.includes(key);
}

/** The permission needed (at church scope) to grant or remove a sensitive key (ADR-030). */
export function authorityFor(key: string): string {
  if (key.startsWith("finance.")) return "finance.grant";
  if (key.startsWith("pastoral_notes.")) return "pastoral_notes.grant";
  return key;
}

/** Can this user toggle this permission on a role? Mirrors app/authz/grants.py. */
export function canTogglePermission(me: Me | null | undefined, key: string): boolean {
  if (!me || isReserved(key)) return false;
  return isSensitive(key) ? hasChurch(me, authorityFor(key)) : "roles.manage" in me.permissions;
}

/** Can this user give or remove this role? Mirrors check_role_assignment (ADR-026, ADR-030). */
export function canAssignRole(
  me: Me | null | undefined,
  role: { system_key: string | null; permissions: string[] },
): boolean {
  if (!me) return false;
  if (role.system_key === "bishop" || role.permissions.some(isReserved)) return false;
  const sensitive = role.permissions.filter(isSensitive);
  const plain = role.permissions.filter((p) => !isSensitive(p));
  if ((plain.length > 0 || role.permissions.length === 0) && !("roles.manage" in me.permissions))
    return false;
  return sensitive.every((p) => hasChurch(me, authorityFor(p)));
}
