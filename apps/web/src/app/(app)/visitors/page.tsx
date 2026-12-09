"use client";

import { Bell } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { ChoiceChips } from "@/components/followups/chips";
import { VisitorCard } from "@/components/followups/visitor-card";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { dayMonth, plural } from "@/lib/dashboard/format";
import { useVisitors } from "@/lib/followups/queries";
import type { VisitorFilter, VisitorList } from "@/lib/followups/types";

const FILTERS: { key: VisitorFilter; label: string }[] = [
  { key: "need", label: "Need follow-up" },
  { key: "attending", label: "Attending" },
  { key: "followed", label: "Followed up" },
  { key: "all", label: "All" },
];

function isFilter(v: string | null): v is VisitorFilter {
  return FILTERS.some((f) => f.key === v);
}

function alertTime(iso: string): string {
  const d = new Date(iso);
  const day = d.toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "Africa/Nairobi",
  });
  const time = d.toLocaleTimeString("en-GB", {
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Africa/Nairobi",
  });
  return `${day}, ${time}`;
}

function AlertBanner({ alert }: { alert: NonNullable<VisitorList["alert"]> }) {
  return (
    <section
      aria-label="Follow-up alert"
      className="bg-primary text-primary-foreground flex gap-4 rounded-2xl p-5 shadow-sm"
    >
      <span className="bg-accent text-accent-foreground flex size-12 shrink-0 items-center justify-center rounded-xl">
        <Bell className="size-6" aria-hidden="true" />
      </span>
      <div className="flex flex-col gap-1">
        <p className="text-accent text-base font-bold">Follow-up alert · {alertTime(alert.at)}</p>
        <p className="text-lg font-bold text-balance">{alert.title}</p>
        <p className="text-primary-foreground/80 text-base">
          Sent in the app{alert.body ? ` · ${alert.body}` : ""}
        </p>
      </div>
    </section>
  );
}

function VisitorsBody() {
  const { me } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("filter");
  const filter: VisitorFilter = isFilter(raw) ? raw : "need";
  const q = useVisitors(filter);
  const data = q.data;
  const canLog = hasAny(me, ["followups.manage"]);
  const canConfirm = hasAny(me, ["members.approve_membership"]);
  const canSettings = hasAny(me, ["settings.manage", "settings.rules"]);
  const latest = data?.window[data.window.length - 1] ?? null;

  const subtitle = data
    ? `${plural(data.counts.all, "visitor")} in the last ${data.window.length} Sundays`
    : "Loading…";

  return (
    <>
      <PageHeader title="Visitors" subtitle={subtitle} backHref="/followups" />
      <div className="flex flex-col gap-5">
        {data?.alert && <AlertBanner alert={data.alert} />}
        <ChoiceChips
          label="Show visitors"
          options={FILTERS}
          value={filter}
          counts={data?.counts}
          onChange={(f) => router.replace(`${pathname}?filter=${f}`)}
        />
        {q.error && (
          <FormError
            message={q.error instanceof ApiError ? q.error.message : "Could not load visitors."}
          />
        )}
        {!data && !q.error && <SectionCardSkeleton rows={3} />}
        {data && (
          <>
            {data.window.length > 0 && (
              <p className="text-muted-foreground flex justify-between text-sm font-bold tracking-wide uppercase">
                <span>Last {data.window.length} Sundays</span>
                <span>
                  {dayMonth(data.window[0]!)} → {dayMonth(latest!)}
                </span>
              </p>
            )}
            {data.items.length === 0 ? (
              <p className="border-border bg-surface text-muted-foreground rounded-2xl border-2 p-6 text-center text-lg">
                {filter === "need"
                  ? "No visitor needs follow-up right now."
                  : "No visitors to show here."}
              </p>
            ) : (
              <ul className="flex flex-col gap-4" aria-label="Visitors">
                {data.items.map((v) => (
                  <VisitorCard
                    key={v.id}
                    v={v}
                    latestSunday={latest}
                    canLog={canLog}
                    canConfirm={canConfirm}
                  />
                ))}
              </ul>
            )}
            <aside className="border-warning/60 bg-warning-soft text-foreground rounded-2xl border-2 border-dashed p-5 text-base">
              <strong>Alert rule:</strong> notify the pastor when a visitor misses{" "}
              <strong>{plural(data.rule.visitor_missed_sundays, "Sunday")} in a row</strong> after a
              visit. Alerts close automatically when the visitor checks in again.
              {canSettings && (
                <>
                  {" "}
                  <Link
                    href="/settings#rules-heading"
                    className="text-primary font-bold underline-offset-4 hover:underline"
                  >
                    Change in Settings
                  </Link>
                </>
              )}
            </aside>
          </>
        )}
      </div>
    </>
  );
}

export default function VisitorsPage() {
  return (
    <RequireNav nav="followups">
      <Suspense fallback={<SectionCardSkeleton rows={3} />}>
        <VisitorsBody />
      </Suspense>
    </RequireNav>
  );
}
