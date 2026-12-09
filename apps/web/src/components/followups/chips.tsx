"use client";

import { cn } from "@/lib/utils";

/** A row of single-choice chips (≥48 px targets), as on the member list. */
export function ChoiceChips<T extends string>({
  label,
  options,
  value,
  onChange,
  counts,
}: {
  label: string;
  options: readonly { key: T; label: string }[];
  value: T | null;
  onChange: (value: T) => void;
  counts?: Partial<Record<T, number>>;
}) {
  return (
    <div role="group" aria-label={label} className="-mx-1 flex gap-2 overflow-x-auto px-1 pb-1">
      {options.map((o) => {
        const on = value === o.key;
        const n = counts?.[o.key];
        return (
          <button
            key={o.key}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(o.key)}
            className={cn(
              "min-h-12 shrink-0 rounded-full border-2 px-5 text-base font-bold",
              on
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-surface text-primary",
            )}
          >
            {o.label}
            {n !== undefined && ` ${n}`}
          </button>
        );
      })}
    </div>
  );
}
