"use client";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { when } from "@/lib/messages/format";
import { kes } from "@/lib/finance/format";
import { useFinanceAudit } from "@/lib/finance/queries";

const ACTION: Record<string, string> = {
  "collection.created": "Recorded",
  "collection.updated": "Changed",
  "collection.verified": "Verified",
  "collection.rejected": "Rejected",
  "giving.viewed": "Viewed a member's giving",
  "giving.statement_downloaded": "Downloaded a giving statement",
};

function detail(after: Record<string, unknown> | null): string {
  if (!after) return "";
  const parts: string[] = [];
  if (typeof after.type === "string") parts.push(after.type.replace("_", " "));
  if (typeof after.amount_cents === "number") parts.push(kes(after.amount_cents));
  if (typeof after.reason === "string") parts.push(`“${after.reason}”`);
  if (typeof after.year === "number") parts.push(String(after.year));
  return parts.join(" · ");
}

export default function FinanceAuditPage() {
  const { me } = useAuth();
  const allowed = hasAny(me, ["finance.view_totals"]);
  const log = useFinanceAudit(allowed);
  return (
    <RequireNav nav="finance">
      <PageHeader title="Finance audit log" backHref="/finance" />
      {!allowed ? (
        <FormError message="Only the Bishop can see the finance audit log." />
      ) : (
        <SectionCard title="Every change and every look at someone's giving">
          {!log.data && <SectionCardSkeleton rows={4} />}
          <ul className="divide-border flex flex-col divide-y" aria-label="Finance audit log">
            {log.data?.items.map((a) => (
              <li key={a.id} className="flex flex-col py-3">
                <span className="text-foreground text-base font-bold">
                  {ACTION[a.action] ?? a.action} · {a.actor ?? "System"}
                </span>
                <span className="text-muted-foreground text-base">
                  {when(a.at)}
                  {detail(a.after) && ` · ${detail(a.after)}`}
                </span>
              </li>
            ))}
          </ul>
        </SectionCard>
      )}
    </RequireNav>
  );
}
