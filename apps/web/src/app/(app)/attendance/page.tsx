"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AbsentList } from "@/components/attendance/absent-list";
import { RecordAttendance } from "@/components/attendance/record-attendance";
import { FormError, Notice } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import {
  addDays,
  ak,
  lastSunday,
  setUpSunday,
  useBackfillWindow,
  useServicesOn,
} from "@/lib/attendance/queries";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny, hasChurch } from "@/lib/auth/permissions";
import { nairobiDay } from "@/lib/meetings/format";
import { cn } from "@/lib/utils";

type Tab = "absent" | "record";

function longDate(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(`${iso}T12:00:00Z`));
}

function AttendanceBody() {
  const { me } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const canAbsent = hasAny(me, ["followups.view"]);
  const canRecord = hasChurch(me, "attendance.backfill");
  const today = nairobiDay(new Date());
  const date = params.get("date") ?? lastSunday(today);
  const wanted = params.get("tab");
  const tab: Tab = wanted === "record" && canRecord ? "record" : canAbsent ? "absent" : "record";
  const department = params.get("department");
  const day = useServicesOn(date);
  const win = useBackfillWindow(canRecord);
  const services = day.data?.services ?? [];
  const serviceId =
    services.find((s) => s.id === params.get("service"))?.id ?? services[0]?.id ?? null;
  const inWindow = !!win.data && date >= win.data.window.start && date <= win.data.window.end;

  const go = (next: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    router.replace(`${pathname}?${p.toString()}`);
  };

  const nextSunday = addDays(date, 7);
  return (
    <div className="flex flex-col gap-4">
      <PageHeader title="Attendance" subtitle="Who came, who was missing, and why" />
      <div className="bg-surface border-border flex items-center justify-between gap-2 rounded-2xl border-2 p-2">
        <Button
          variant="ghost"
          size="touch"
          aria-label="Previous Sunday"
          onClick={() => go({ date: addDays(date, -7), service: null })}
        >
          <ChevronLeft className="size-6" aria-hidden="true" />
        </Button>
        <h2 className="text-center text-lg font-bold" aria-live="polite">
          {longDate(date)}
        </h2>
        <Button
          variant="ghost"
          size="touch"
          aria-label="Next Sunday"
          disabled={nextSunday > today}
          onClick={() => go({ date: nextSunday, service: null })}
        >
          <ChevronRight className="size-6" aria-hidden="true" />
        </Button>
      </div>

      {services.length > 1 && (
        <div role="group" aria-label="Service" className="flex flex-wrap gap-2">
          {services.map((s) => (
            <Button
              key={s.id}
              size="touch"
              variant={s.id === serviceId ? "default" : "outline"}
              aria-pressed={s.id === serviceId}
              onClick={() => go({ service: s.id })}
            >
              {s.title} · {s.start_time}
            </Button>
          ))}
        </div>
      )}

      {canAbsent && canRecord && (
        <div role="tablist" aria-label="Attendance views" className="flex gap-2">
          {(
            [
              ["absent", "Absent"],
              ["record", "Record attendance"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              role="tab"
              type="button"
              aria-selected={tab === key}
              onClick={() => go({ tab: key })}
              className={cn(
                "min-h-12 flex-1 rounded-xl border-2 px-3 text-base font-bold",
                tab === key
                  ? "bg-primary text-primary-foreground border-primary"
                  : "border-border bg-surface",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      {day.isLoading ? (
        <SectionCardSkeleton rows={4} />
      ) : !serviceId ? (
        <div className="flex flex-col gap-3">
          <Notice tone="neutral">No service register for this Sunday.</Notice>
          {canRecord && inWindow && (
            <Button
              size="touch"
              disabled={busy}
              onClick={() => {
                setBusy(true);
                setError(null);
                setUpSunday(date)
                  .then((res) => {
                    void qc.invalidateQueries({ queryKey: ak.day(date) });
                    go({ tab: "record", service: res.services[0]?.id ?? null });
                  })
                  .catch((e) =>
                    setError(e instanceof ApiError ? e.message : "Could not set it up."),
                  )
                  .finally(() => setBusy(false));
              }}
            >
              Set up this Sunday to record who came
            </Button>
          )}
          <FormError message={error} />
        </div>
      ) : tab === "absent" ? (
        <AbsentList serviceId={serviceId} departmentId={department} />
      ) : (
        <RecordAttendance key={serviceId} serviceId={serviceId} />
      )}
    </div>
  );
}

export default function AttendancePage() {
  return (
    <RequireNav nav="attendance">
      <Suspense fallback={<SectionCardSkeleton rows={4} />}>
        <AttendanceBody />
      </Suspense>
    </RequireNav>
  );
}
