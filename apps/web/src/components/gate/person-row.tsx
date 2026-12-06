"use client";

import { Check } from "lucide-react";
import { useState } from "react";

import { MemberAvatar } from "@/components/members/member-bits";
import type { GatePerson, LocalCheckin } from "@/lib/gate/db";
import { personLine } from "@/lib/gate/search";
import { initials } from "@/lib/text";
import { cn } from "@/lib/utils";

export function timeOf(iso: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Africa/Nairobi",
  }).format(new Date(iso));
}

export function PersonRow({
  person,
  checkin,
  disabled,
  onPresent,
  onUndo,
}: {
  person: GatePerson;
  checkin: LocalCheckin | undefined;
  disabled?: boolean;
  onPresent: () => void;
  onUndo: () => void;
}) {
  const [confirm, setConfirm] = useState(false);
  return (
    <li
      aria-label={person.full_name}
      className={cn(
        "bg-surface flex min-h-20 items-center gap-3 rounded-2xl border px-3 py-2",
        checkin ? "border-success/40" : "border-border",
      )}
    >
      <span className="relative">
        <MemberAvatar
          name={person.full_name}
          category={person.category}
          status={person.status === "inactive" ? undefined : person.status}
        />
        <span className="sr-only">{initials(person.full_name)}</span>
      </span>
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-lg font-bold">{person.full_name}</span>
        <span className="text-muted-foreground truncate text-base">{personLine(person)}</span>
      </div>
      {!checkin ? (
        <button
          type="button"
          disabled={disabled}
          onClick={onPresent}
          aria-label={`Present: ${person.full_name}`}
          className="bg-primary text-primary-foreground min-h-12 shrink-0 rounded-xl px-5 text-lg font-bold disabled:opacity-50"
        >
          Present
        </button>
      ) : confirm ? (
        <div className="flex shrink-0 flex-col items-end gap-1">
          <button
            type="button"
            onClick={() => {
              setConfirm(false);
              onUndo();
            }}
            className="border-error/40 text-error min-h-12 rounded-xl border-2 px-3 text-base font-bold"
          >
            Remove check-in
          </button>
          <button
            type="button"
            onClick={() => setConfirm(false)}
            className="text-muted-foreground min-h-12 px-2 text-base"
          >
            Keep
          </button>
        </div>
      ) : (
        <button
          type="button"
          disabled={disabled}
          onClick={() => setConfirm(true)}
          aria-label={`Checked in at ${timeOf(checkin.at)}. Undo ${person.full_name}`}
          className="bg-success-soft text-success border-success/40 flex min-h-12 shrink-0 items-center gap-1.5 rounded-xl border-2 px-3 text-base font-bold disabled:opacity-60"
        >
          <Check className="size-5" aria-hidden="true" />
          {timeOf(checkin.at)}
          {checkin.method === "early_arrival_by_leader" && (
            <span className="text-sm font-normal">early</span>
          )}
          {checkin.pending && <span className="sr-only">(not synced yet)</span>}
        </button>
      )}
    </li>
  );
}
