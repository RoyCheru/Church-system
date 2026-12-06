"use client";

import { useState } from "react";

import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { LiveTeams } from "@/components/gate/live-view";
import { GateRegister } from "@/components/gate/register";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny, hasChurch } from "@/lib/auth/permissions";
import { cn } from "@/lib/utils";

/**
 * The gate register for ushers (and the Secretary/Bishop), or "my team today" for leaders.
 * UI hint only: the API enforces attendance.gate / attendance.view_live.
 */
export default function GatePage() {
  const { me, offline } = useAuth();
  const canGate = hasChurch(me, "attendance.gate");
  const canLive = hasAny(me, ["attendance.view_live"]);
  const [view, setView] = useState<"register" | "teams">("register");

  if (!canGate) {
    return (
      <RequireNav nav="gate">
        <PageHeader title="My teams today" subtitle="Who has arrived for today's service." />
        <LiveTeams />
      </RequireNav>
    );
  }
  return (
    <RequireNav nav="gate">
      {canLive && !offline && (
        <div
          role="tablist"
          aria-label="Gate view"
          className="mb-4 grid max-w-md grid-cols-2 gap-2 lg:mb-6"
        >
          {(
            [
              ["register", "Gate register"],
              ["teams", "Teams today"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={view === key}
              onClick={() => setView(key)}
              className={cn(
                "min-h-12 rounded-xl text-base font-bold",
                view === key
                  ? "bg-primary text-primary-foreground"
                  : "bg-primary-soft text-primary",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      )}
      {view === "teams" && canLive && !offline ? <LiveTeams /> : <GateRegister />}
    </RequireNav>
  );
}
