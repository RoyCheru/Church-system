"use client";

import { ChevronRight, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { ChoiceChips } from "@/components/followups/chips";
import { FollowupCard } from "@/components/followups/followup-card";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { plural } from "@/lib/dashboard/format";
import { KIND_LABEL } from "@/lib/followups/format";
import { useFollowupSummary, useFollowups } from "@/lib/followups/queries";
import type { FollowupKind } from "@/lib/followups/types";

type KindFilter = FollowupKind | "all";
const KINDS: { key: KindFilter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "member_absent_sundays", label: "Members absent" },
  { key: "visitor_not_returned", label: "Visitors" },
  { key: "dept_meetings_missed", label: "Team meetings" },
  { key: "membership_suggestion", label: "Ready to join" },
];
const STATUSES = [
  { key: "open", label: "Open" },
  { key: "closed", label: "Closed" },
] as const;

function isKind(v: string | null): v is FollowupKind {
  return !!v && v in KIND_LABEL;
}

function FollowupsBody() {
  const { me } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const canView = hasAny(me, ["followups.view"]);
  const rawKind = params.get("kind");
  const kind = isKind(rawKind) ? rawKind : null;
  const status = params.get("status") === "closed" ? "closed" : "open";
  const department = params.get("department");
  const list = useFollowups(status, kind, department, canView);
  const summary = useFollowupSummary(canView);

  const go = (next: Record<string, string | null>) => {
    const p = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    const q = p.toString();
    router.replace(q ? `${pathname}?${q}` : pathname);
  };

  const counts: Partial<Record<KindFilter, number>> | undefined =
    status === "open" && summary.data
      ? { all: summary.data.total, ...summary.data.open }
      : undefined;
  const need = summary.data?.open.visitor_not_returned ?? 0;

  return (
    <>
      <PageHeader
        title="Follow-up"
        subtitle={
          summary.data
            ? `${plural(summary.data.total, "person", "people")} to follow up`
            : undefined
        }
      />
      <div className="flex flex-col gap-5">
        <Link
          href="/visitors"
          className="border-border bg-surface hover:bg-primary-soft flex min-h-16 items-center gap-4 rounded-2xl border-2 p-4 shadow-sm"
        >
          <span className="bg-primary-soft text-primary flex size-12 shrink-0 items-center justify-center rounded-full">
            <Users className="size-6" aria-hidden="true" />
          </span>
          <span className="flex flex-1 flex-col">
            <span className="text-foreground text-lg font-bold">Visitors</span>
            <span className="text-muted-foreground text-base">
              {need > 0
                ? `${plural(need, "visitor")} need follow-up`
                : "Visits, the last 6 Sundays, follow-up"}
            </span>
          </span>
          <ChevronRight className="text-muted-foreground size-6" aria-hidden="true" />
        </Link>
        {!canView ? null : (
          <>
            <ChoiceChips
              label="Open or closed"
              options={STATUSES}
              value={status}
              onChange={(s) => go({ status: s === "open" ? null : s })}
            />
            <ChoiceChips
              label="Kind of follow-up"
              options={KINDS}
              value={kind ?? "all"}
              counts={counts}
              onChange={(k) => go({ kind: k === "all" ? null : k, department: null })}
            />
            {list.error && (
              <FormError
                message={
                  list.error instanceof ApiError ? list.error.message : "Could not load follow-ups."
                }
              />
            )}
            {!list.data && !list.error && <SectionCardSkeleton rows={3} />}
            {list.data &&
              (list.data.items.length === 0 ? (
                <p className="border-border bg-success-soft text-foreground rounded-2xl border-2 p-6 text-center text-lg">
                  {status === "open"
                    ? "Everyone is accounted for. Nothing to follow up."
                    : "No closed follow-ups yet."}
                </p>
              ) : (
                <ul className="flex flex-col gap-4" aria-label="Follow-ups">
                  {list.data.items.map((f) => (
                    <FollowupCard
                      key={f.id}
                      f={f}
                      canLog={hasAny(me, ["followups.manage"])}
                      canConfirm={hasAny(me, ["members.approve_membership"])}
                    />
                  ))}
                </ul>
              ))}
            {list.data && list.data.total > list.data.items.length && (
              <p className="text-muted-foreground text-base">
                Showing the latest {list.data.items.length} of {list.data.total}.
              </p>
            )}
          </>
        )}
      </div>
    </>
  );
}

export default function FollowupsPage() {
  return (
    <RequireNav nav="followups">
      <Suspense fallback={<SectionCardSkeleton rows={3} />}>
        <FollowupsBody />
      </Suspense>
    </RequireNav>
  );
}
