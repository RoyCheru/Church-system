"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useId } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { DashboardWidgets } from "@/components/dashboard/widgets";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { monthName } from "@/lib/dashboard/format";
import { useDashboard } from "@/lib/dashboard/queries";
import type { Dashboard } from "@/lib/dashboard/types";
import { firstName, greeting } from "@/lib/text";

function Switcher({ data }: { data: Dashboard }) {
  const id = useId();
  const router = useRouter();
  const pathname = usePathname();
  if (data.switcher.length < 2) return null;
  const value = data.viewing?.id ?? "";
  return (
    <div className="flex flex-wrap items-center gap-2">
      <label htmlFor={id} className="text-muted-foreground text-base">
        Viewing:
      </label>
      <select
        id={id}
        value={value}
        onChange={(e) => {
          const next = e.target.value;
          router.replace(next ? `${pathname}?department=${next}` : pathname);
        }}
        className="border-border bg-surface text-foreground focus-visible:border-primary min-h-12 rounded-xl border-2 px-4 text-base font-bold"
      >
        {data.switcher.map((o) => (
          <option key={o.id ?? "church"} value={o.id ?? ""}>
            {o.name}
          </option>
        ))}
      </select>
    </div>
  );
}

function Skeleton() {
  return (
    <div className="flex flex-col gap-5" aria-busy="true" aria-label="Loading the dashboard">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <div key={i} className="bg-muted h-32 animate-pulse rounded-2xl" />
        ))}
      </div>
      <SectionCardSkeleton rows={4} />
    </div>
  );
}

function DashboardBody() {
  const { me } = useAuth();
  const department = useSearchParams().get("department");
  const q = useDashboard(department);
  const data = q.data;
  const now = new Date().toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    timeZone: "Africa/Nairobi",
  });
  return (
    <div className="flex flex-col gap-5 lg:gap-6">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="text-foreground font-serif text-3xl leading-tight font-bold text-balance lg:text-4xl">
            {greeting()}, {firstName(me?.user.display_name ?? "")}
          </h1>
          <p className="text-muted-foreground text-lg">
            {now}
            {data && ` · figures for ${monthName(data.month)}`}
          </p>
        </div>
        {data && <Switcher data={data} />}
      </div>
      {data?.scope === "department" && data.viewing && data.switcher.length < 2 && (
        <p className="text-foreground text-lg font-bold">{data.viewing.name}</p>
      )}
      {q.error ? (
        <FormError
          message={
            q.error instanceof ApiError ? q.error.message : "The dashboard could not be loaded."
          }
        />
      ) : data ? (
        <div aria-busy={q.isFetching} className={q.isPlaceholderData ? "opacity-60" : undefined}>
          <DashboardWidgets widgets={data.widgets} scope={data.scope} />
        </div>
      ) : (
        <Skeleton />
      )}
    </div>
  );
}

export default function DashboardPage() {
  return (
    <RequireNav nav="dashboard">
      <Suspense fallback={<Skeleton />}>
        <DashboardBody />
      </Suspense>
    </RequireNav>
  );
}
