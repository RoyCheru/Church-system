"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Lock, Trash2 } from "lucide-react";
import { useParams } from "next/navigation";
import { useState } from "react";

import { Field, FormError, Notice, SelectInput } from "@/components/church/form";
import { PageHeader } from "@/components/church/page-header";
import { Restricted } from "@/components/church/restricted";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { StatusBadge } from "@/components/church/status-badge";
import { RoleBadge } from "@/components/settings/role-badge";
import { TemporaryPassword } from "@/components/settings/temp-password";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { Role, User } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { canViewRoleAdmin, hasChurch, isSensitive } from "@/lib/auth/permissions";
import { formatPhone } from "@/lib/phone";
import { qk, useRoles, useUser } from "@/lib/queries";

/** Mirrors the server rule (ADR-026) so we only offer roles this user may give. */
function canAssign(me: ReturnType<typeof useAuth>["me"], role: Role): boolean {
  if (!me) return false;
  const sensitive = role.permissions.filter(isSensitive);
  const plain = role.permissions.filter((p) => !isSensitive(p));
  if ((plain.length > 0 || role.permissions.length === 0) && !("roles.manage" in me.permissions))
    return false;
  return sensitive.every((p) => hasChurch(me, p));
}

export default function UserDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { me } = useAuth();
  const qc = useQueryClient();
  const user = useUser(id);
  const roles = useRoles();
  const [roleId, setRoleId] = useState("");
  const [tempPassword, setTempPassword] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const onDone = (u: User) => {
    setError(null);
    qc.setQueryData(qk.user(id), u);
    void qc.invalidateQueries({ queryKey: qk.users });
    void qc.invalidateQueries({ queryKey: qk.roles });
  };
  const onError = (err: unknown) =>
    setError(err instanceof ApiError ? err.message : "Something went wrong.");

  const addRole = useMutation({
    mutationFn: () =>
      api<User>(`/api/v1/users/${id}/roles`, {
        method: "POST",
        json: { role_id: roleId, scope: "church" },
      }),
    onSuccess: (u) => {
      setRoleId("");
      onDone(u);
    },
    onError,
  });
  const removeRole = useMutation({
    mutationFn: (userRoleId: string) =>
      api<User>(`/api/v1/users/${id}/roles/${userRoleId}`, { method: "DELETE" }),
    onSuccess: onDone,
    onError,
  });
  const reset = useMutation({
    mutationFn: () =>
      api<{ user: User; temporary_password: string }>(`/api/v1/users/${id}/reset-password`, {
        method: "POST",
      }),
    onSuccess: (r) => {
      setTempPassword(r.temporary_password);
      onDone(r.user);
    },
    onError,
  });
  const setActive = useMutation({
    mutationFn: (active: boolean) =>
      api<User>(`/api/v1/users/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" }),
    onSuccess: onDone,
    onError,
  });

  if (!canViewRoleAdmin(me)) return <Restricted homeHref={me?.home} />;
  if (user.isLoading || !user.data) {
    return (
      <>
        <PageHeader title="User" backHref="/settings" />
        {user.isError ? <FormError message="User not found." /> : <SectionCardSkeleton rows={3} />}
      </>
    );
  }
  const u = user.data;
  const manage = !!me && "roles.manage" in me.permissions;
  const isSelf = me?.user.id === u.id;
  const held = new Set(u.roles.filter((r) => r.scope === "church").map((r) => r.role_id));
  const offer = (roles.data?.items ?? []).filter(
    (r) =>
      !held.has(r.id) &&
      !["department_leader", "assistant_department_leader"].includes(r.system_key ?? "") &&
      canAssign(me, r),
  );
  const roleById = new Map((roles.data?.items ?? []).map((r) => [r.id, r]));

  return (
    <>
      <PageHeader title={u.display_name} backHref="/settings" />
      <div className="flex flex-col gap-5">
        <FormError message={error} />
        {tempPassword && <TemporaryPassword name={u.display_name} password={tempPassword} />}
        <SectionCard title="Login">
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-base">
            <dt className="text-muted-foreground">Phone</dt>
            <dd className="font-bold">{formatPhone(u.phone) || "—"}</dd>
            <dt className="text-muted-foreground">Email</dt>
            <dd className="font-bold break-all">{u.email ?? "—"}</dd>
            <dt className="text-muted-foreground">Status</dt>
            <dd>
              {u.is_active ? (
                <StatusBadge tone="success">Active</StatusBadge>
              ) : (
                <StatusBadge tone="error">Deactivated</StatusBadge>
              )}
              {u.must_change_password && (
                <StatusBadge tone="warning" className="ml-2">
                  Temporary password
                </StatusBadge>
              )}
            </dd>
          </dl>
        </SectionCard>

        <SectionCard title="Roles">
          {u.roles.length === 0 && <p className="text-muted-foreground text-base">No roles yet.</p>}
          <ul>
            {u.roles.map((r) => {
              const role = roleById.get(r.role_id);
              const removable =
                !r.derived &&
                !!role &&
                canAssign(me, role) &&
                !(isSelf && r.system_key === "super_admin");
              return (
                <li
                  key={r.id}
                  className="border-border flex min-h-14 items-center gap-3 border-t py-2 first:border-t-0"
                >
                  <RoleBadge role={r} />
                  <span className="text-muted-foreground flex-1 text-base">
                    {r.scope === "church"
                      ? "Whole church"
                      : r.departments.map((d) => d.name).join(", ")}
                    {r.derived && " · from department leadership"}
                    {role?.permissions.some(isSensitive) && (
                      <Lock
                        className="text-warning ml-1 inline size-4"
                        aria-label="Has sensitive permissions"
                      />
                    )}
                  </span>
                  {removable && (
                    <Button
                      variant="danger"
                      size="icon-touch"
                      aria-label={`Remove ${r.name} role`}
                      disabled={removeRole.isPending}
                      onClick={() => removeRole.mutate(r.id)}
                    >
                      <Trash2 className="size-5" aria-hidden="true" />
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
          {offer.length > 0 && (
            <form
              className="flex flex-col gap-3 sm:flex-row sm:items-end"
              onSubmit={(e) => {
                e.preventDefault();
                addRole.mutate();
              }}
            >
              <div className="flex-1">
                <Field label="Add a role (whole church)">
                  {(p) => (
                    <SelectInput {...p} value={roleId} onChange={(e) => setRoleId(e.target.value)}>
                      <option value="">Choose a role</option>
                      {offer.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.name}
                        </option>
                      ))}
                    </SelectInput>
                  )}
                </Field>
              </div>
              <Button type="submit" size="touch" disabled={!roleId || addRole.isPending}>
                Add role
              </Button>
            </form>
          )}
          <Notice>Department leaders and assistants are set under Departments (Phase 2).</Notice>
        </SectionCard>

        {manage && !isSelf && (
          <SectionCard title="Account">
            <Button
              variant="outline"
              size="touch"
              disabled={reset.isPending}
              onClick={() => reset.mutate()}
            >
              Reset password
            </Button>
            {u.is_active ? (
              <Button
                variant="danger"
                size="touch"
                disabled={setActive.isPending}
                onClick={() => setActive.mutate(false)}
              >
                Deactivate account
              </Button>
            ) : (
              <Button
                variant="secondary"
                size="touch"
                disabled={setActive.isPending}
                onClick={() => setActive.mutate(true)}
              >
                Reactivate account
              </Button>
            )}
          </SectionCard>
        )}
      </div>
    </>
  );
}
