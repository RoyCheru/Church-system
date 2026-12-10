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
import { dayMonth, plural } from "@/lib/dashboard/format";
import { visitorDetail, visitorStatus } from "@/lib/followups/format";
import { fk } from "@/lib/followups/queries";
import type { Visitor } from "@/lib/followups/types";
import { initials } from "@/lib/text";
import { cn } from "@/lib/utils";

const TONE = {
  warning: "text-warning",
  success: "text-success",
  neutral: "text-muted-foreground",
} as const;

/** The last Sundays as bars: green when present (PRD 6.2 visitors screen). */
export function SundayStrip({ sundays }: { sundays: Visitor["sundays"] }) {
  const words = sundays.map((s) => `${dayMonth(s.date)} ${s.present ? "present" : "absent"}`);
  return (
    <div className="flex gap-2" role="img" aria-label={`Last Sundays: ${words.join(", ")}`}>
      {sundays.map((s) => (
        <span
          key={s.date}
          className={cn("h-2.5 flex-1 rounded-full", s.present ? "bg-success" : "bg-muted")}
        />
      ))}
    </div>
  );
}

const actionClass =
  "bg-muted text-foreground hover:bg-muted/70 flex min-h-12 flex-1 items-center justify-center gap-2 rounded-xl px-3 text-base font-bold";

export function VisitorCard({
  v,
  latestSunday,
  canLog,
  canConfirm,
}: {
  v: Visitor;
  latestSunday: string | null;
  canLog: boolean;
  canConfirm: boolean;
}) {
  const qc = useQueryClient();
  const [logging, setLogging] = useState(false);
  const status = visitorStatus(v, latestSunday);
  const confirm = useMutation({
    mutationFn: () => api(`/api/v1/members/${v.id}/confirm-membership`, { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: fk.all });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
      void qc.invalidateQueries({ queryKey: ["members"] });
    },
  });
  return (
    <li
      className={cn(
        "bg-surface flex flex-col gap-4 rounded-2xl border-2 p-4 shadow-sm",
        v.group === "need" ? "border-warning/60" : "border-border",
      )}
    >
      <div className="flex items-start gap-3">
        <InitialsAvatar initials={initials(v.full_name)} />
        <div className="flex min-w-0 flex-1 flex-col">
          <Link
            href={`/members/${v.id}`}
            className="text-foreground text-lg font-bold underline-offset-4 hover:underline"
          >
            {v.full_name}
          </Link>
          <p className="text-muted-foreground text-base">{visitorDetail(v)}</p>
        </div>
        <StatusBadge>{plural(v.visits, "visit")}</StatusBadge>
      </div>
      <SundayStrip sundays={v.sundays} />
      <p className={cn("flex items-center gap-2 text-base font-bold", TONE[status.tone])}>
        <span className="size-2.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
        {status.text}
      </p>
      {logging && v.followup_id ? (
        <LogFollowupForm
          followupId={v.followup_id}
          name={v.full_name}
          sunday
          onDone={() => setLogging(false)}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          {v.phone && (
            <>
              <a href={`tel:${v.phone}`} className={actionClass} aria-label={`Call ${v.full_name}`}>
                <Phone className="size-5" aria-hidden="true" />
                Call
              </a>
              <a href={`sms:${v.phone}`} className={actionClass} aria-label={`SMS ${v.full_name}`}>
                <MessageSquare className="size-5" aria-hidden="true" />
                SMS
              </a>
            </>
          )}
          {v.followup_id && canLog && (
            <Button size="touch" className="flex-[2]" onClick={() => setLogging(true)}>
              Log follow-up
            </Button>
          )}
          {v.membership_suggestion_id && canConfirm && (
            <Button
              size="touch"
              variant="outline"
              className="flex-[2]"
              disabled={confirm.isPending}
              onClick={() => {
                if (window.confirm(`Confirm ${v.full_name} as a member?`)) confirm.mutate();
              }}
            >
              Confirm membership
            </Button>
          )}
        </div>
      )}
    </li>
  );
}
