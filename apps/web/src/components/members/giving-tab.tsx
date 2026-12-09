"use client";

import { FileText, Lock } from "lucide-react";
import { useState } from "react";

import { FormError, SelectInput } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Button } from "@/components/ui/button";
import { ApiError, apiDownload } from "@/lib/api/client";
import { dayMonth, monthName } from "@/lib/dashboard/format";
import { amount, kes, nairobiToday } from "@/lib/finance/format";
import { useGiving } from "@/lib/finance/queries";

/** A member's verified giving (finance.view_individual). Every load is audited (AC3). */
export function GivingTab({ memberId, name }: { memberId: string; name: string }) {
  const [year, setYear] = useState(Number(nairobiToday().slice(0, 4)));
  const giving = useGiving(memberId, year);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const g = giving.data;
  const max = Math.max(1, ...(g?.months.map((m) => m.total_cents) ?? [1]));

  return (
    <div className="flex flex-col gap-5">
      <p className="text-muted-foreground flex items-center gap-2 text-base">
        <Lock className="size-4" aria-hidden="true" />
        Private. Each time this is opened, it is recorded in the finance audit log.
      </p>
      {giving.error && (
        <FormError
          message={
            giving.error instanceof ApiError ? giving.error.message : "Could not load giving."
          }
        />
      )}
      {!g && !giving.error && <SectionCardSkeleton rows={3} />}
      {g && (
        <>
          <SectionCard
            title={`Giving in ${g.year}`}
            subtitle={`${kes(g.total_cents)} verified`}
            action={
              <SelectInput
                aria-label="Year"
                value={year}
                onChange={(e) => setYear(Number(e.target.value))}
                className="w-28"
              >
                {g.years.map((y) => (
                  <option key={y} value={y}>
                    {y}
                  </option>
                ))}
              </SelectInput>
            }
          >
            <ul className="flex items-end gap-1" aria-label="By month">
              {g.months.map((m) => (
                <li key={m.month} className="flex flex-1 flex-col items-center gap-1">
                  <span
                    className="bg-primary w-full rounded-t"
                    style={{ height: `${Math.max(2, (m.total_cents / max) * 96)}px` }}
                    title={`${monthName(`${m.month}-01`)}: ${kes(m.total_cents)}`}
                  />
                  <span className="text-muted-foreground text-xs">
                    {monthName(`${m.month}-01`).slice(0, 1)}
                  </span>
                </li>
              ))}
            </ul>
            {g.by_type.length > 0 && (
              <ul className="flex flex-col gap-1 text-base">
                {g.by_type.map((t) => (
                  <li key={t.type} className="flex justify-between">
                    <span>{t.label}</span>
                    <strong>{amount(t.total_cents)}</strong>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>
          <SectionCard title="Gifts">
            {g.gifts.length === 0 ? (
              <p className="text-muted-foreground text-base">No named gifts in {g.year}.</p>
            ) : (
              <ul className="divide-border flex flex-col divide-y" aria-label="Gifts">
                {g.gifts.slice(0, 20).map((x) => (
                  <li key={x.id} className="flex justify-between gap-3 py-3 text-base">
                    <span>
                      <strong>{x.type_label}</strong>
                      <span className="text-muted-foreground">
                        {" "}
                        · {dayMonth(x.date)} · {x.method === "mpesa" ? "M-Pesa" : "Cash"}
                      </span>
                    </span>
                    <strong>{kes(x.amount_cents)}</strong>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>
          <Button
            size="xl"
            variant="outline"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await apiDownload(
                  `/api/v1/members/${memberId}/giving/statement.pdf?year=${year}`,
                  `giving-${name}-${year}.pdf`,
                );
              } catch (e) {
                setError(e instanceof ApiError ? e.message : "The statement could not be made.");
              } finally {
                setBusy(false);
              }
            }}
          >
            <FileText className="size-5" aria-hidden="true" />
            Download {year} statement (PDF)
          </Button>
          <FormError message={error} />
        </>
      )}
    </div>
  );
}
