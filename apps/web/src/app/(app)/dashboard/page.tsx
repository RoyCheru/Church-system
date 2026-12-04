"use client";

import { ClipboardCheck, WifiOff } from "lucide-react";
import Link from "next/link";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { useChurchSettings } from "@/lib/queries";
import { firstName, greeting } from "@/lib/text";

function nextServiceLabel(times: { weekday: string; time: string; title: string }[] | undefined) {
  const first = times?.[0];
  if (!first) return null;
  const [h = "0", m = "00"] = first.time.split(":");
  const hour = Number(h);
  const label = `${hour % 12 || 12}:${m} ${hour < 12 ? "am" : "pm"}`;
  const day = first.weekday.charAt(0).toUpperCase() + first.weekday.slice(1);
  return `${first.title} · ${day}s ${label}`;
}

export default function DashboardPage() {
  const { me } = useAuth();
  const { data: settings } = useChurchSettings();
  const next = nextServiceLabel(settings?.service_times);
  return (
    <RequireNav nav="dashboard">
      <div className="flex flex-col gap-5 lg:gap-6">
        <div className="flex flex-col gap-1">
          <h1 className="text-foreground font-serif text-3xl leading-tight font-bold text-balance lg:text-4xl">
            {greeting()}, {firstName(me?.user.display_name ?? "")}
          </h1>
          {next && <p className="text-muted-foreground text-lg">Next service · {next}</p>}
        </div>

        {hasAny(me, ["attendance.gate"]) && (
          <section
            aria-labelledby="check-in-heading"
            className="bg-primary text-primary-foreground flex flex-col gap-5 rounded-2xl p-5 shadow-md lg:flex-row lg:items-center lg:justify-between lg:p-7"
          >
            <div className="flex flex-col gap-2">
              <p className="text-accent text-sm font-bold tracking-[0.16em] uppercase">
                Sunday check-in
              </p>
              <h2 id="check-in-heading" className="text-2xl leading-tight font-bold lg:text-3xl">
                Gate register
              </h2>
              <p className="text-on-primary-muted flex items-center gap-1 text-base">
                <WifiOff className="size-4" aria-hidden="true" />
                works offline
              </p>
            </div>
            <Link
              href="/gate"
              className="bg-accent text-accent-foreground flex min-h-14 w-full items-center justify-center gap-3 rounded-xl px-6 text-lg font-bold shadow-sm hover:brightness-95 lg:w-auto lg:min-w-72"
            >
              <ClipboardCheck className="size-6" strokeWidth={2.5} aria-hidden="true" />
              Start Gate Register
            </Link>
          </section>
        )}

        <ComingSoon what="dashboard figures" phase={6} />
      </div>
    </RequireNav>
  );
}
