"use client";

import { ChevronLeft, ChevronRight, FileText } from "lucide-react";
import { useState } from "react";

import { FormError } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Button } from "@/components/ui/button";
import { apiDownload, ApiError } from "@/lib/api/client";
import { PERIODS, sundaysText } from "@/lib/attendance/format";
import type { MemberAttendance, PeriodKind } from "@/lib/dashboard/types";
import { dayMonth, percent, plural } from "@/lib/dashboard/format";
import { useMemberAttendance } from "@/lib/dashboard/queries";
import { cn } from "@/lib/utils";

const STATE = {
  present: { label: "Present", cls: "bg-success-soft text-success border-success" },
  absent: { label: "Absent", cls: "bg-surface text-warning border-warning" },
  before: { label: "Before first visit", cls: "bg-muted text-muted-foreground border-border" },
} as const;

/** Member profile › Attendance (PRD 5.11). */
function PeriodCard({
  a,
  period,
  onPeriod,
  onMonth,
}: {
  a: MemberAttendance;
  period: PeriodKind;
  onPeriod: (p: PeriodKind) => void;
  onMonth: (m: string) => void;
}) {
  const p = a.period;
  const peak = Math.max(1, ...a.trend.map((t) => t.sundays));
  return (
    <SectionCard title="Sunday attendance" subtitle="From their first visit or joining">
      <div role="group" aria-label="Period" className="flex flex-wrap gap-2">
        {PERIODS.map((o) => (
          <Button
            key={o.value}
            size="touch"
            variant={period === o.value ? "default" : "outline"}
            aria-pressed={period === o.value}
            onClick={() => onPeriod(o.value)}
          >
            {o.label}
          </Button>
        ))}
      </div>
      <div className="flex items-center justify-between gap-2">
        {p.kind === "month" ? (
          <Button
            variant="ghost"
            size="touch"
            aria-label="Previous month"
            onClick={() => p.prev_month && onMonth(p.prev_month)}
          >
            <ChevronLeft className="size-5" aria-hidden="true" />
          </Button>
        ) : (
          <span />
        )}
        <h3 className="text-foreground text-lg font-bold">{p.label}</h3>
        {p.kind === "month" ? (
          <Button
            variant="ghost"
            size="touch"
            aria-label="Next month"
            disabled={!p.next_month}
            onClick={() => p.next_month && onMonth(p.next_month)}
          >
            <ChevronRight className="size-5" aria-hidden="true" />
          </Button>
        ) : (
          <span />
        )}
      </div>
      <p className="text-primary text-3xl font-bold" aria-live="polite">
        {sundaysText(p)}
      </p>
      <div>
        <h3 className="text-foreground text-base font-bold">Last 6 months</h3>
        <ol aria-label="Last 6 months" className="mt-2 flex h-28 items-end gap-2">
          {a.trend.map((t) => (
            <li
              key={t.month}
              className="flex h-full flex-1 flex-col items-center justify-end gap-1"
              aria-label={`${t.label}: ${sundaysText(t)}`}
            >
              <span className="text-xs font-bold tabular-nums">
                {t.sundays ? `${t.present}/${t.sundays}` : "–"}
              </span>
              <span className="bg-muted relative flex w-full flex-1 items-end overflow-hidden rounded-md">
                <span
                  className="bg-border absolute inset-x-0 bottom-0"
                  style={{ height: `${(100 * t.sundays) / peak}%` }}
                />
                <span
                  className="bg-primary relative w-full"
                  style={{ height: `${(100 * t.present) / peak}%` }}
                />
              </span>
              <span className="text-muted-foreground text-sm">{t.label}</span>
            </li>
          ))}
        </ol>
      </div>
    </SectionCard>
  );
}

export function AttendanceTab({ memberId, name }: { memberId: string; name: string }) {
  const [period, setPeriod] = useState<PeriodKind>("month");
  const [month, setMonth] = useState("");
  const q = useMemberAttendance(memberId, period, period === "month" ? month : "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (q.error) return <FormError message="Attendance could not be loaded." />;
  if (!q.data) return <SectionCardSkeleton rows={4} />;
  const a = q.data;
  const year = a.year;
  return (
    <div className="flex flex-col gap-4">
      <PeriodCard
        a={a}
        period={period}
        onPeriod={(p) => {
          setPeriod(p);
          setMonth("");
        }}
        onMonth={setMonth}
      />
      <SectionCard title="This year" subtitle={year.year ? String(year.year) : undefined}>
        <p className="text-primary text-4xl font-bold">{percent(year.percent)}</p>
        <p className="text-muted-foreground text-base">
          {year.sundays === 0
            ? "No Sundays counted yet."
            : `Present ${year.present} of ${plural(year.sundays, "Sunday")}`}
        </p>
        {a.last_12.length > 0 && (
          <>
            <h3 className="text-foreground text-lg font-bold">Last 12 Sundays</h3>
            <ol className="grid grid-cols-4 gap-2 sm:grid-cols-6" aria-label="Last 12 Sundays">
              {a.last_12.map((g) => (
                <li
                  key={g.date}
                  className={cn(
                    "flex min-h-12 flex-col items-center justify-center rounded-xl border-2 px-1 py-1 text-center",
                    STATE[g.state].cls,
                  )}
                >
                  <span className="text-sm font-bold">{dayMonth(g.date)}</span>
                  <span className="text-xs">{STATE[g.state].label}</span>
                </li>
              ))}
            </ol>
          </>
        )}
      </SectionCard>
      <SectionCard title="Department meetings" subtitle="Last 12 months">
        {a.meetings.length === 0 ? (
          <p className="text-muted-foreground text-base">No department registers yet.</p>
        ) : (
          <ul className="flex flex-col gap-4">
            {a.meetings.map((m) => (
              <li key={m.department_id} className="flex flex-col gap-1.5">
                <div className="flex items-baseline justify-between gap-3 text-lg">
                  <span className="text-foreground">{m.name}</span>
                  <span className="text-foreground font-bold tabular-nums">
                    {m.marked < 10 ? `${m.present} of ${m.marked}` : percent(m.percent)}
                  </span>
                </div>
                <div className="bg-muted h-3 overflow-hidden rounded-full" aria-hidden="true">
                  <span
                    className="bg-primary block h-full rounded-full"
                    style={{ width: `${m.percent ?? 0}%` }}
                  />
                </div>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
      <SectionCard title="Absences" subtitle="Missed department meetings, with the reason given">
        {a.absences.length === 0 ? (
          <p className="text-muted-foreground text-base">No absences recorded.</p>
        ) : (
          <ul className="flex flex-col">
            {a.absences.map((x) => (
              <li
                key={`${x.starts_at}-${x.title}`}
                className="border-border flex flex-col border-t py-3 first:border-t-0"
              >
                <span className="text-foreground text-lg font-bold">
                  {dayMonth(x.date)} · {x.title}
                </span>
                <span className="text-muted-foreground text-base">
                  {[x.department, x.reason_label ?? "No reason given"].filter(Boolean).join(" · ")}
                </span>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>
      {a.can_export && (
        <>
          <Button
            size="xl"
            variant="outline"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await apiDownload(
                  `/api/v1/members/${memberId}/attendance.pdf`,
                  `attendance-${name}.pdf`,
                );
              } catch (e) {
                setError(e instanceof ApiError ? e.message : "The PDF could not be made.");
              } finally {
                setBusy(false);
              }
            }}
          >
            <FileText className="size-5" aria-hidden="true" />
            Export PDF
          </Button>
          <FormError message={error} />
        </>
      )}
    </div>
  );
}
