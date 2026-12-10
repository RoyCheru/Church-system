"use client";

import { ChevronDown, ChevronUp } from "lucide-react";
import { useMemo, useState } from "react";

import { SectionCardSkeleton } from "@/components/church/skeletons";
import { plural } from "@/lib/dashboard/format";
import { nameKey } from "@/lib/gate/db";
import { reviewCounts } from "@/lib/messages/format";
import { useAudiencePeople } from "@/lib/messages/queries";
import type { Audience } from "@/lib/messages/types";
import { formatPhone } from "@/lib/phone";

const WHY = {
  opted_out: "Asked for no SMS",
  consent_withdrawn: "Withdrew consent",
  no_phone: "No phone number",
} as const;

/**
 * "Review recipients": everyone in the chosen audience, with a tick beside each person who can
 * get SMS. Unticking leaves them out of this message only (R-51, ADR-054).
 */
export function ReviewRecipients({
  audience,
  leftOut,
  onChange,
}: {
  audience: Audience;
  leftOut: ReadonlySet<string>;
  onChange: (next: Set<string>) => void;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const people = useAudiencePeople(audience, open);
  const items = useMemo(() => people.data?.items ?? [], [people.data]);
  const shown = useMemo(() => {
    const key = nameKey(search);
    return key ? items.filter((p) => nameKey(p.full_name).includes(key)) : items;
  }, [items, search]);
  const { reachable, ticked } = reviewCounts(items, leftOut);

  const toggle = (id: string, on: boolean) => {
    const next = new Set(leftOut);
    if (on) next.delete(id);
    else next.add(id);
    onChange(next);
  };

  return (
    <div className="flex flex-col gap-3">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="text-primary flex min-h-12 items-center gap-2 self-start text-base font-bold underline-offset-4 hover:underline"
      >
        {open ? (
          <ChevronUp className="size-5" aria-hidden="true" />
        ) : (
          <ChevronDown className="size-5" aria-hidden="true" />
        )}
        Review recipients
        {leftOut.size > 0 && ` · ${leftOut.size} left out`}
      </button>
      {open && (
        <div className="border-border flex flex-col gap-3 rounded-xl border p-3">
          {!people.data ? (
            <SectionCardSkeleton rows={3} />
          ) : (
            <>
              <p className="text-muted-foreground text-base" aria-live="polite">
                {ticked} of {plural(reachable, "person", "people")} ticked. Untick anyone this
                message should not go to.
              </p>
              <input
                type="search"
                aria-label="Find a person"
                placeholder="Find a person…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="border-border bg-surface text-foreground focus-visible:border-primary min-h-12 rounded-xl border-2 px-4 text-lg"
              />
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={leftOut.size === 0}
                  onClick={() => onChange(new Set())}
                  className="text-primary min-h-12 px-2 text-base font-bold hover:underline disabled:opacity-50"
                >
                  Tick all
                </button>
                <button
                  type="button"
                  disabled={ticked === 0}
                  onClick={() =>
                    onChange(new Set(items.filter((p) => !p.skip_reason).map((p) => p.id)))
                  }
                  className="text-primary min-h-12 px-2 text-base font-bold hover:underline disabled:opacity-50"
                >
                  Untick all
                </button>
              </div>
              <ul
                aria-label="Recipients"
                className="divide-border flex max-h-96 flex-col divide-y overflow-y-auto"
              >
                {shown.map((p) => {
                  const can = p.skip_reason === null;
                  const on = can && !leftOut.has(p.id);
                  return (
                    <li key={p.id} aria-label={p.full_name}>
                      <label
                        className={
                          can
                            ? "flex min-h-14 cursor-pointer items-center gap-3 py-2"
                            : "text-muted-foreground flex min-h-14 items-center gap-3 py-2"
                        }
                      >
                        <input
                          type="checkbox"
                          className="size-6 shrink-0"
                          checked={on}
                          disabled={!can}
                          onChange={(e) => toggle(p.id, e.target.checked)}
                        />
                        <span className="flex min-w-0 flex-col">
                          <span className="text-base font-bold">{p.full_name}</span>
                          <span className="text-muted-foreground text-base">
                            {can
                              ? p.phone
                                ? formatPhone(p.phone)
                                : ""
                              : `${WHY[p.skip_reason!]} · not sent`}
                          </span>
                        </span>
                      </label>
                    </li>
                  );
                })}
                {shown.length === 0 && (
                  <li className="text-muted-foreground py-3 text-base">Nobody matches.</li>
                )}
              </ul>
            </>
          )}
        </div>
      )}
    </div>
  );
}
