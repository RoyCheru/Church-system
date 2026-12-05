"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Lock, Minus } from "lucide-react";
import { useState } from "react";

import { FormError, Switch } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { ApiError, api } from "@/lib/api/client";
import type { PermissionDef, Role } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { canTogglePermission, isReserved } from "@/lib/auth/permissions";
import { qk, usePermissionCatalogue, useRoles } from "@/lib/queries";
import { cn } from "@/lib/utils";

import { NewRoleForm } from "./new-role-form";

const ROLE_ORDER = [
  "bishop",
  "secretary",
  "department_leader",
  "assistant_department_leader",
  "gate_usher",
  "treasurer",
  "super_admin",
];

function roleRank(role: Role): number {
  const i = ROLE_ORDER.indexOf(role.system_key ?? "");
  return i === -1 ? ROLE_ORDER.length : i;
}

function groupBy(perms: PermissionDef[]): [string, PermissionDef[]][] {
  const map = new Map<string, PermissionDef[]>();
  for (const p of perms) map.set(p.group, [...(map.get(p.group) ?? []), p]);
  return [...map.entries()];
}

export function RoleEditor() {
  const { me } = useAuth();
  const roles = useRoles();
  const catalogue = usePermissionCatalogue();
  const qc = useQueryClient();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const list = [...(roles.data?.items ?? [])].sort(
    (a, b) => roleRank(a) - roleRank(b) || a.name.localeCompare(b.name),
  );
  const selected: Role | undefined = list.find((r) => r.id === selectedId) ?? list[0];

  const update = useMutation({
    mutationFn: (vars: { role: Role; permissions: string[] }) =>
      api<Role>(`/api/v1/roles/${vars.role.id}`, {
        method: "PATCH",
        json: { permissions: vars.permissions },
      }),
    onSuccess: () => {
      setError(null);
      void qc.invalidateQueries({ queryKey: qk.roles });
    },
    onError: (err) => setError(err instanceof ApiError ? err.message : "Could not save."),
  });

  if (roles.isLoading || catalogue.isLoading) return <SectionCardSkeleton rows={5} />;
  if (!selected) return null;
  const held = new Set(selected.permissions);

  function toggle(key: string, on: boolean) {
    if (!selected) return;
    const next = on ? [...held, key] : [...held].filter((k) => k !== key);
    update.mutate({ role: selected, permissions: next });
  }

  return (
    <SectionCard
      id="role-editor"
      title="What each role can do"
      subtitle="Changes apply immediately. Sensitive permissions can only be granted by someone who already holds them."
    >
      <div role="tablist" aria-label="Roles" className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-2">
        {list.map((r) => {
          const active = r.id === selected.id;
          return (
            <button
              key={r.id}
              role="tab"
              type="button"
              aria-selected={active}
              onClick={() => setSelectedId(r.id)}
              className={cn(
                "min-h-12 shrink-0 rounded-full border-2 px-4 text-base font-bold whitespace-nowrap",
                active
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-surface text-foreground hover:bg-primary-soft",
              )}
            >
              {r.name}
            </button>
          );
        })}
      </div>
      <p className="text-muted-foreground text-base">
        {selected.description} · {selected.user_count}{" "}
        {selected.user_count === 1 ? "person" : "people"}
      </p>
      <FormError message={error} />
      <div
        role="tabpanel"
        aria-label={`${selected.name} permissions`}
        className="flex flex-col gap-4"
      >
        {groupBy(catalogue.data?.items ?? []).map(([group, perms]) => (
          <div key={group}>
            <h3 className="text-muted-foreground mb-1 text-sm font-bold tracking-wide uppercase">
              {group}
            </h3>
            <ul>
              {perms.map((p) => {
                const on = held.has(p.key);
                const editable = canTogglePermission(me, p.key);
                return (
                  <li
                    key={p.key}
                    className="border-border flex min-h-14 items-center gap-3 border-t first:border-t-0"
                  >
                    <span
                      className={cn(
                        "flex size-8 shrink-0 items-center justify-center rounded-full",
                        on ? "bg-success-soft text-success" : "bg-muted text-muted-foreground",
                      )}
                      aria-hidden="true"
                    >
                      {on ? (
                        <Check className="size-5" strokeWidth={3} />
                      ) : (
                        <Minus className="size-4" />
                      )}
                    </span>
                    <span className="flex flex-1 flex-col">
                      <span className="text-lg">{p.description}</span>
                      {p.is_sensitive && (
                        <span className="text-warning inline-flex items-center gap-1 text-sm font-bold">
                          <Lock className="size-3.5" aria-hidden="true" />{" "}
                          {isReserved(p.key)
                            ? "Bishop only · changes with the Bishop role"
                            : "Sensitive"}
                        </span>
                      )}
                    </span>
                    {editable && (
                      <Switch
                        checked={on}
                        label={`${p.description} for ${selected.name}`}
                        disabled={update.isPending}
                        onChange={(v) => toggle(p.key, v)}
                      />
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      {me && "roles.manage" in me.permissions && <NewRoleForm onCreated={setSelectedId} />}
    </SectionCard>
  );
}
