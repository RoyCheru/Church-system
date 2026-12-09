"use client";

import { Lock } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { StatusBadge } from "@/components/church/status-badge";
import { EntryCard } from "@/components/finance/entry-card";
import { MonthCard } from "@/components/finance/month-card";
import { RecordForm } from "@/components/finance/record-form";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { monthName } from "@/lib/dashboard/format";
import { kes, longDay, nairobiToday, shiftMonth } from "@/lib/finance/format";
import { useAwaitingMe, useCollections, useFinanceSummary } from "@/lib/finance/queries";
import type { Collection } from "@/lib/finance/types";

function byDay(items: Collection[]): [string, Collection[]][] {
  const out = new Map<string, Collection[]>();
  for (const c of items) out.set(c.date, [...(out.get(c.date) ?? []), c]);
  return [...out.entries()];
}

function FinanceBody() {
  const { me } = useAuth();
  const params = useSearchParams();
  const focus = params.get("collection");
  const thisMonth = nairobiToday().slice(0, 7);
  const [month, setMonth] = useState(thisMonth);
  const canTotals = hasAny(me, ["finance.view_totals"]);
  const canRecord = hasAny(me, ["finance.record"]);
  const canVerify = hasAny(me, ["finance.verify"]);
  const summary = useFinanceSummary(month, canTotals);
  const list = useCollections(month);
  const mine = useAwaitingMe(canVerify);
  const waiting = mine.data?.items ?? [];
  const days = byDay(list.data?.items ?? []);

  return (
    <>
      <PageHeader
        title="Finance"
        backHref="/dashboard"
        action={
          <StatusBadge tone="warning" className="min-h-10 text-base">
            <Lock className="size-4" aria-hidden="true" />
            {canTotals ? "Bishop only" : "Restricted"}
          </StatusBadge>
        }
      />
      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-start">
        <div className="flex flex-col gap-6">
          {canTotals &&
            (summary.data ? (
              <MonthCard
                s={summary.data}
                canNext={month < thisMonth}
                onMonth={(n) => setMonth((m) => shiftMonth(m, n))}
              />
            ) : (
              <SectionCardSkeleton rows={3} />
            ))}
          {waiting.length > 0 && (
            <section aria-labelledby="verify-heading" className="flex flex-col gap-3">
              <h2 id="verify-heading" className="text-foreground text-2xl font-bold">
                Waiting for you to verify
              </h2>
              <ul className="flex flex-col gap-3" aria-label="Waiting for you to verify">
                {waiting.map((c) => (
                  <EntryCard key={c.id} c={c} highlight={c.id === focus} />
                ))}
              </ul>
            </section>
          )}
          {canRecord && (
            <SectionCard id="record" title="Record a collection">
              <RecordForm />
            </SectionCard>
          )}
        </div>

        <section aria-labelledby="entries-heading" className="flex flex-col gap-4">
          <div className="flex items-baseline justify-between gap-3">
            <h2 id="entries-heading" className="text-foreground text-2xl font-bold">
              {canTotals ? monthName(`${month}-01`, true) : "This month"}
            </h2>
            {canTotals && (
              <Link
                href="/finance/audit"
                className="text-primary flex min-h-12 items-center text-base font-bold hover:underline"
              >
                Audit log →
              </Link>
            )}
          </div>
          {list.error && (
            <FormError
              message={
                list.error instanceof ApiError ? list.error.message : "Could not load entries."
              }
            />
          )}
          {!list.data && !list.error && <SectionCardSkeleton rows={3} />}
          {list.data && days.length === 0 && (
            <p className="border-border bg-surface text-muted-foreground rounded-2xl border p-6 text-center text-lg">
              Nothing recorded this month yet.
            </p>
          )}
          {days.map(([day, items]) => (
            <div key={day} className="flex flex-col gap-3">
              <h3 className="text-foreground flex items-baseline justify-between text-lg font-bold">
                <span>{longDay(day)}</span>
                <span className="text-muted-foreground text-base font-normal">
                  {kes(
                    items
                      .filter((c) => c.status === "verified")
                      .reduce((s, c) => s + c.amount_cents, 0),
                  )}{" "}
                  verified
                </span>
              </h3>
              <ul className="flex flex-col gap-3" aria-label={`Entries ${longDay(day)}`}>
                {items.map((c) => (
                  <EntryCard key={c.id} c={c} highlight={c.id === focus} />
                ))}
              </ul>
            </div>
          ))}
        </section>
      </div>
    </>
  );
}

export default function FinancePage() {
  return (
    <RequireNav nav="finance">
      <Suspense fallback={<SectionCardSkeleton rows={4} />}>
        <FinanceBody />
      </Suspense>
    </RequireNav>
  );
}
