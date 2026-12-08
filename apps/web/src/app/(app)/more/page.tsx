"use client";

import { CalendarCheck, ChevronRight, KeyRound, Lock } from "lucide-react";
import Link from "next/link";

import { InitialsAvatar } from "@/components/church/list-row";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { StatusBadge } from "@/components/church/status-badge";
import { LogoutButton } from "@/components/church/logout-button";
import { useAuth } from "@/lib/auth/auth-provider";
import { canTakeRegisters } from "@/lib/gate/session";
import { formatPhone } from "@/lib/phone";
import { visibleNav } from "@/lib/nav";
import { initials } from "@/lib/text";

export default function MorePage() {
  const { me } = useAuth();
  if (!me) return null;
  const items = visibleNav(me);
  const registers = canTakeRegisters(me);
  return (
    <div className="flex flex-col gap-5">
      <PageHeader title="More" />
      {items.length > 0 && (
        <SectionCard title="Go to" id="more-nav">
          <ul className="flex flex-col">
            {items.map((item) => (
              <li key={item.key} className="border-border border-t first:border-t-0">
                <Link
                  href={item.href}
                  className="hover:text-primary flex min-h-14 items-center gap-4 py-2 text-lg font-bold"
                >
                  <item.icon className="text-primary size-6" aria-hidden="true" />
                  <span className="flex-1">{item.label}</span>
                  {item.restricted && <Lock className="size-4" aria-label="Restricted" />}
                  <ChevronRight className="text-muted-foreground size-5" aria-hidden="true" />
                </Link>
              </li>
            ))}
            {registers && (
              <li className="border-border border-t first:border-t-0">
                <Link
                  href="/meetings"
                  className="hover:text-primary flex min-h-14 items-center gap-4 py-2 text-lg font-bold"
                >
                  <CalendarCheck className="text-primary size-6" aria-hidden="true" />
                  <span className="flex-1">Department meetings</span>
                  <ChevronRight className="text-muted-foreground size-5" aria-hidden="true" />
                </Link>
              </li>
            )}
          </ul>
        </SectionCard>
      )}
      <SectionCard title="My account" id="account">
        <div className="flex items-center gap-4">
          <InitialsAvatar initials={initials(me.user.display_name)} />
          <div className="flex min-w-0 flex-1 flex-col">
            <p className="truncate text-lg font-bold">{me.user.display_name}</p>
            <p className="text-muted-foreground text-base">
              {me.user.email ?? formatPhone(me.user.phone)}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {me.user.roles.map((r) => (
            <StatusBadge key={r.id}>
              {r.name}
              {r.scope === "departments" && ` · ${r.departments.map((d) => d.name).join(", ")}`}
            </StatusBadge>
          ))}
        </div>
        <Link
          href="/change-password"
          className="border-border hover:bg-primary-soft flex min-h-12 items-center gap-3 rounded-xl border-2 px-4 font-bold"
        >
          <KeyRound className="size-5" aria-hidden="true" />
          Change password
        </Link>
        <LogoutButton />
      </SectionCard>
    </div>
  );
}
