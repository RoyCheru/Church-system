"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";

import { monthName } from "@/lib/dashboard/format";
import { TYPE_COLOUR, amount, changeVs, kes, shares } from "@/lib/finance/format";
import type { FinanceSummary } from "@/lib/finance/types";
import { cn } from "@/lib/utils";

/** The navy month card from the mockup: verified total, change, bar and totals by type. */
export function MonthCard({
  s,
  onMonth,
  canNext,
}: {
  s: FinanceSummary;
  onMonth: (step: number) => void;
  canNext: boolean;
}) {
  const vs = changeVs(s.change_percent, s.previous_month);
  const parts = shares(s.by_type);
  const shown = s.by_type.filter((t) => t.total_cents > 0);
  return (
    <section
      aria-label={`${monthName(s.month, true)} collections`}
      className="bg-primary text-primary-foreground flex flex-col gap-4 rounded-3xl p-5 shadow-sm"
    >
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          aria-label="Previous month"
          onClick={() => onMonth(-1)}
          className="hover:bg-on-primary-muted/20 flex size-12 items-center justify-center rounded-full"
        >
          <ChevronLeft className="size-6" aria-hidden="true" />
        </button>
        <div className="flex flex-1 flex-wrap items-baseline justify-between gap-x-3">
          <span className="text-on-primary-muted text-lg">{monthName(s.month, true)}</span>
          {vs && (
            <span
              className={cn(
                "text-base font-bold",
                (s.change_percent ?? 0) >= 0 ? "text-success-soft" : "text-warning-soft",
              )}
            >
              {vs}
            </span>
          )}
        </div>
        <button
          type="button"
          aria-label="Next month"
          disabled={!canNext}
          onClick={() => onMonth(1)}
          className="hover:bg-on-primary-muted/20 flex size-12 items-center justify-center rounded-full disabled:opacity-30"
        >
          <ChevronRight className="size-6" aria-hidden="true" />
        </button>
      </div>
      <p className="text-4xl font-bold tracking-tight">{kes(s.total_cents)}</p>
      {parts.length > 0 && (
        <div
          className="flex h-3 w-full overflow-hidden rounded-full bg-white/20"
          aria-hidden="true"
        >
          {parts.map((p) => (
            <span
              key={p.type}
              className={cn("h-full", TYPE_COLOUR[p.type])}
              style={{ width: `${p.percent}%` }}
            />
          ))}
        </div>
      )}
      {shown.length === 0 ? (
        <p className="text-on-primary-muted text-base">No verified collections this month yet.</p>
      ) : (
        <ul className="flex flex-col gap-1 text-lg">
          {shown.map((t) => (
            <li key={t.type} className="flex items-center justify-between gap-3">
              <span className="flex items-center gap-2">
                <span className={cn("size-4 rounded", TYPE_COLOUR[t.type])} aria-hidden="true" />
                {t.label}
              </span>
              <span className="font-bold">{amount(t.total_cents)}</span>
            </li>
          ))}
        </ul>
      )}
      {s.pending_count > 0 && (
        <p className="text-on-primary-muted text-base">
          Plus {kes(s.pending_cents)} awaiting verification ({s.pending_count}{" "}
          {s.pending_count === 1 ? "entry" : "entries"}).
        </p>
      )}
    </section>
  );
}
