"use client";

import { ChevronRight, Cross, Plus } from "lucide-react";
import Link from "next/link";

import { RequireNav } from "@/components/church/guard";
import { InitialsAvatar } from "@/components/church/list-row";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { StatusBadge } from "@/components/church/status-badge";
import { AutomaticRulesCard } from "@/components/settings/automatic-rules";
import { BishopHandoverCard } from "@/components/settings/bishop-handover";
import { DeletionRequestsCard } from "@/components/settings/deletion-requests";
import { RoleBadge } from "@/components/settings/role-badge";
import { RoleEditor } from "@/components/settings/role-editor";
import type { User } from "@/lib/api/types";
import { LogoutButton } from "@/components/church/logout-button";
import { useAuth } from "@/lib/auth/auth-provider";
import { canViewRoleAdmin } from "@/lib/auth/permissions";
import { useChurchSettings, useRoles, useUsers } from "@/lib/queries";
import { formatPhone } from "@/lib/phone";
import { initials } from "@/lib/text";

const SHORT_SUMMARY: Record<string, string> = {
  bishop: "Everything",
  secretary: "Members, messages, forms, reports",
  gate_usher: "Gate register only",
  treasurer: "Collections only",
  super_admin: "Users, roles & settings",
};

function summary(user: User, descriptions: Map<string, string | null>): string {
  const scoped = user.roles.filter((r) => r.scope === "departments");
  if (scoped.length > 0) {
    return `${scoped.flatMap((r) => r.departments.map((d) => d.name)).join(", ")} only`;
  }
  const first = user.roles[0];
  if (!first) return "No role yet";
  return SHORT_SUMMARY[first.system_key ?? ""] ?? descriptions.get(first.role_id) ?? first.name;
}

function formatTime(t: string): string {
  const [h = "0", m = "00"] = t.split(":");
  const hour = Number(h);
  return `${hour % 12 || 12}:${m} ${hour < 12 ? "am" : "pm"}`;
}

export default function SettingsPage() {
  const { me } = useAuth();
  const church = useChurchSettings();
  const roleAdmin = canViewRoleAdmin(me);
  const users = useUsers(roleAdmin);
  const roles = useRoles(roleAdmin);
  const descriptions = new Map((roles.data?.items ?? []).map((r) => [r.id, r.description]));
  const canInvite = !!me && "roles.manage" in me.permissions;
  const canEditProfile = !!me && "settings.manage" in me.permissions;
  const s = church.data;

  return (
    <RequireNav nav="settings">
      <PageHeader title="Settings" />
      <div className="flex flex-col gap-5">
        <section className="border-border bg-surface flex items-center gap-4 rounded-2xl border p-5 shadow-sm">
          <span className="bg-primary text-accent flex size-16 shrink-0 items-center justify-center rounded-full">
            <Cross className="size-7" strokeWidth={2.5} aria-hidden="true" />
          </span>
          <div className="flex min-w-0 flex-1 flex-col">
            <h2 className="font-serif text-2xl font-bold">
              {s ? `${s.name} ${s.branch ?? ""}`.trim() : "…"}
            </h2>
            <p className="text-muted-foreground text-base">
              {s?.location}
              {s?.service_times[0] &&
                ` · ${s.service_times.map((t) => `${t.weekday.slice(0, 1).toUpperCase()}${t.weekday.slice(1)}s ${formatTime(t.time)}`).join(", ")}`}
            </p>
            {s?.sms_phone_number && (
              <p className="text-muted-foreground text-base">
                Sending SMS via church phone:{" "}
                <strong className="text-foreground">{formatPhone(s.sms_phone_number)}</strong>
              </p>
            )}
          </div>
          {canEditProfile && (
            <Link
              href="/settings/profile"
              className="text-primary flex min-h-12 items-center px-2 text-base font-bold hover:underline"
            >
              Edit
            </Link>
          )}
        </section>

        {roleAdmin && (
          <SectionCard
            id="users"
            title="Users & roles"
            action={
              canInvite ? (
                <Link
                  href="/settings/users/new"
                  className="bg-primary text-primary-foreground flex min-h-12 items-center gap-2 rounded-xl px-4 font-bold"
                >
                  <Plus className="size-5" aria-hidden="true" /> Invite
                </Link>
              ) : undefined
            }
          >
            {users.isLoading ? (
              <SectionCardSkeleton rows={4} />
            ) : (
              <ul>
                {(users.data?.items ?? []).map((u) => (
                  <li key={u.id} className="border-border border-t first:border-t-0">
                    <Link
                      href={`/settings/users/${u.id}`}
                      className="hover:bg-primary-soft/50 flex items-center gap-4 py-3"
                    >
                      <InitialsAvatar initials={initials(u.display_name)} />
                      <div className="flex min-w-0 flex-1 flex-col">
                        <p className="text-lg leading-snug font-bold">{u.display_name}</p>
                        <p className="text-muted-foreground text-base">
                          {summary(u, descriptions)}
                        </p>
                      </div>
                      {!u.is_active ? (
                        <StatusBadge tone="error">Deactivated</StatusBadge>
                      ) : (
                        u.roles[0] && <RoleBadge role={u.roles[0]} />
                      )}
                      <ChevronRight
                        className="text-muted-foreground hidden size-5 shrink-0 sm:block"
                        aria-hidden="true"
                      />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>
        )}

        <AutomaticRulesCard />
        <DeletionRequestsCard />
        <BishopHandoverCard />
        {roleAdmin && <RoleEditor />}

        <LogoutButton />
      </div>
    </RequireNav>
  );
}
