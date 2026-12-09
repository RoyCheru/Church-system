"use client";

import { StatusBadge } from "@/components/church/status-badge";
import { formMeta } from "@/lib/forms/format";
import type { FormSummary } from "@/lib/forms/types";
import { cn } from "@/lib/utils";

/** The forms as cards (mockup): title, responses and close date, Open / Closed. */
export function FormList({
  items,
  selected,
  onSelect,
}: {
  items: FormSummary[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  if (items.length === 0)
    return (
      <p className="border-border bg-surface text-muted-foreground rounded-2xl border p-6 text-center text-lg">
        No forms yet. Make one with “New form”.
      </p>
    );
  return (
    <ul className="flex flex-col gap-3" aria-label="Forms">
      {items.map((f) => (
        <li key={f.id}>
          <button
            type="button"
            aria-current={f.id === selected ? "true" : undefined}
            onClick={() => onSelect(f.id)}
            className={cn(
              "bg-surface flex min-h-20 w-full items-center justify-between gap-3 rounded-2xl border p-5 text-left shadow-sm",
              f.id === selected ? "border-primary border-2" : "border-border",
            )}
          >
            <span className="flex min-w-0 flex-col gap-1">
              <span className="text-foreground text-lg font-bold">{f.title}</span>
              <span className="text-muted-foreground text-base">{formMeta(f)}</span>
            </span>
            <span className="flex shrink-0 flex-col items-end gap-1">
              <StatusBadge tone={f.open ? "success" : "neutral"}>
                {f.open ? "Open" : "Closed"}
              </StatusBadge>
              {f.pending > 0 && (
                <span className="text-warning text-sm font-bold">{f.pending} to review</span>
              )}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}
