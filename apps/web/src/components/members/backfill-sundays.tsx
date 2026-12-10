"use client";

import { SectionCard } from "@/components/church/section-card";
import { useBackfillWindow, useMemberBackfill } from "@/lib/attendance/queries";
import { dayMonth } from "@/lib/dashboard/format";
import { cn } from "@/lib/utils";

/** Sundays from ``start`` to ``end`` (YYYY-MM-DD), newest first. */
export function sundaysBetween(start: string, end: string): string[] {
  const d = new Date(`${start}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + ((7 - d.getUTCDay()) % 7));
  const out: string[] = [];
  while (d.toISOString().slice(0, 10) <= end) {
    out.push(d.toISOString().slice(0, 10));
    d.setUTCDate(d.getUTCDate() + 7);
  }
  return out.reverse();
}

/**
 * Optional "Attendance this month" on the member form (R-50 B, ADR-052): tick past Sundays the
 * person was at. Sundays checked at the gate are shown ticked and can't be changed here.
 * ``value`` is null until something is ticked, so an untouched form changes nothing.
 */
export function BackfillSundays({
  memberId,
  value,
  onChange,
}: {
  memberId?: string;
  value: string[] | null;
  onChange: (dates: string[]) => void;
}) {
  const win = useBackfillWindow(true);
  const mine = useMemberBackfill(memberId ?? null, !!memberId);
  if (!win.data || (memberId && !mine.data)) return null;
  const known = new Map((mine.data?.sundays ?? []).map((s) => [s.date, s]));
  const days = sundaysBetween(win.data.window.start, win.data.window.end);
  const current = value ?? days.filter((d) => known.get(d)?.present);
  const toggle = (d: string) =>
    onChange(current.includes(d) ? current.filter((x) => x !== d) : [...current, d]);
  return (
    <SectionCard
      title="Attendance this month"
      subtitle="Optional: tick past Sundays they came (this month and last)"
    >
      <ul aria-label="Past Sundays" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {days.map((d) => {
          const gate = known.get(d)?.present && known.get(d)?.method !== "backfill";
          const ticked = gate || current.includes(d);
          return (
            <li key={d}>
              <label
                className={cn(
                  "flex min-h-12 items-center gap-2 rounded-xl border-2 px-3 text-base font-bold",
                  ticked ? "border-success/50 bg-success-soft" : "border-border bg-surface",
                  gate && "opacity-80",
                )}
              >
                <input
                  type="checkbox"
                  className="accent-primary size-6"
                  checked={!!ticked}
                  disabled={!!gate}
                  onChange={() => toggle(d)}
                  aria-label={`Present on Sunday ${dayMonth(d)}`}
                />
                Sun {dayMonth(d)}
                {gate && <span className="text-sm font-normal">gate</span>}
              </label>
            </li>
          );
        })}
      </ul>
    </SectionCard>
  );
}
