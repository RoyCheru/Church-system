"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MessageSquare, Phone } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { InitialsAvatar } from "@/components/church/list-row";
import { StatusBadge } from "@/components/church/status-badge";
import { LogFollowupForm } from "@/components/followups/log-form";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import { closedLine, followupLine, logLine } from "@/lib/followups/format";
import { fk } from "@/lib/followups/queries";
import type { Followup } from "@/lib/followups/types";
import { initials } from "@/lib/text";
import { cn } from "@/lib/utils";

const KIND_BADGE: Record<Followup["kind"], string> = {
  visitor_not_returned: "Visitor",
  member_absent_sundays: "Member",
  dept_meetings_missed: "Team",
  membership_suggestion: "Membership",
};

const actionClass =
  "bg-muted text-foreground hover:bg-muted/70 flex min-h-12 flex-1 items-center justify-center gap-2 rounded-xl px-3 text-base font-bold";

export function FollowupCard({
  f,
  canLog,
  canConfirm,
}: {
  f: Followup;
  canLog: boolean;
  canConfirm: boolean;
}) {
  const qc = useQueryClient();
  const [logging, setLogging] = useState(false);
  const open = f.status === "open";
  const m = f.member;
  const where = [m.location, f.department?.name ?? m.departments[0]].filter(Boolean).join(" · ");
  const confirm = useMutation({
    mutationFn: () => api(`/api/v1/members/${m.id}/confirm-membership`, { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: fk.all });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
      void qc.invalidateQueries({ queryKey: ["members"] });
    },
  });
  return (
    <li
      className={cn(
        "bg-surface flex flex-col gap-3 rounded-2xl border-2 p-4 shadow-sm",
        open && f.kind !== "membership_suggestion" ? "border-warning/60" : "border-border",
      )}
    >
      <div className="flex items-start gap-3">
        <InitialsAvatar initials={initials(m.full_name)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <Link
            href={`/members/${m.id}`}
            className="text-foreground text-lg font-bold underline-offset-4 hover:underline"
          >
            {m.full_name}
          </Link>
          {where && <p className="text-muted-foreground text-base">{where}</p>}
        </div>
        <StatusBadge tone={f.kind === "membership_suggestion" ? "success" : "neutral"}>
          {KIND_BADGE[f.kind]}
        </StatusBadge>
      </div>
      <p
        className={cn(
          "flex items-center gap-2 text-base font-bold",
          open ? "text-warning" : "text-muted-foreground",
        )}
      >
        <span className="size-2.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
        {open ? followupLine(f) : closedLine(f)}
      </p>
      {open && f.last_log && (
        <p className="text-muted-foreground text-base">
          Last: {logLine(f.last_log)}
          {f.last_log.note ? ` · “${f.last_log.note}”` : ""}
        </p>
      )}
      {!open && f.last_log?.note && (
        <p className="text-muted-foreground text-base">“{f.last_log.note}”</p>
      )}
      {open &&
        (logging ? (
          <LogFollowupForm
            followupId={f.id}
            name={m.full_name}
            sunday={f.kind === "visitor_not_returned" || f.kind === "member_absent_sundays"}
            onDone={() => setLogging(false)}
          />
        ) : (
          <div className="flex flex-wrap gap-2">
            {m.phone && (
              <>
                <a
                  href={`tel:${m.phone}`}
                  className={actionClass}
                  aria-label={`Call ${m.full_name}`}
                >
                  <Phone className="size-5" aria-hidden="true" />
                  Call
                </a>
                <a
                  href={`sms:${m.phone}`}
                  className={actionClass}
                  aria-label={`SMS ${m.full_name}`}
                >
                  <MessageSquare className="size-5" aria-hidden="true" />
                  SMS
                </a>
              </>
            )}
            {f.kind === "membership_suggestion" && canConfirm && (
              <Button
                size="touch"
                className="flex-[2]"
                disabled={confirm.isPending}
                onClick={() => {
                  if (window.confirm(`Confirm ${m.full_name} as a member?`)) confirm.mutate();
                }}
              >
                Confirm membership
              </Button>
            )}
            {canLog && (
              <Button
                size="touch"
                variant={f.kind === "membership_suggestion" ? "outline" : "default"}
                className="flex-[2]"
                onClick={() => setLogging(true)}
              >
                Log follow-up
              </Button>
            )}
          </div>
        ))}
    </li>
  );
}
