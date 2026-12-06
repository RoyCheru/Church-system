"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Phone } from "lucide-react";
import { useState } from "react";

import { FormError, Notice } from "@/components/church/form";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { MemberAvatar } from "@/components/members/member-bits";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { Category } from "@/lib/api/types";
import type { GateService } from "@/lib/gate/remote";
import { formatPhone } from "@/lib/phone";
import { cn } from "@/lib/utils";

import { timeOf } from "./person-row";

type LivePerson = {
  id: string;
  full_name: string;
  category: Category;
  phone: string | null;
  arrived_at: string | null;
  method: "gate" | "early_arrival_by_leader" | null;
};

type LiveView = {
  date: string;
  services: GateService[];
  teams: { id: string; name: string; arrived: number; total: number }[];
  detail: {
    id: string;
    name: string;
    can_mark_early: boolean;
    arrived: number;
    total: number;
    people: LivePerson[];
  } | null;
};

/** "Worship Team today: 18 of 24 arrived", who hasn't come, call buttons, early arrivals. */
export function LiveTeams() {
  const [teamId, setTeamId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();
  const key = ["live", teamId];
  const query = useQuery({
    queryKey: key,
    queryFn: () =>
      api<LiveView>(`/api/v1/services/today/live${teamId ? `?department_id=${teamId}` : ""}`),
    refetchInterval: 30_000,
  });
  const view = query.data;
  const openService = view?.services.find((s) => s.status === "open");

  const early = useMutation({
    mutationFn: (memberId: string) =>
      api(`/api/v1/services/${openService?.id}/early-arrivals`, {
        method: "POST",
        json: { member_id: memberId },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not mark the arrival."),
  });

  if (query.isLoading) return <SectionCardSkeleton rows={5} />;
  if (query.error || !view) {
    return (
      <Notice tone="warning">
        {query.error instanceof ApiError && query.error.status === 0
          ? "You're offline. Today's arrivals show when you're back online."
          : "Could not load today's arrivals."}
      </Notice>
    );
  }
  if (view.teams.length === 0) {
    return <Notice>You don&apos;t lead a team yet, so there&apos;s nothing to show here.</Notice>;
  }

  const d = view.detail;
  const notArrived = d?.people.filter((p) => !p.arrived_at) ?? [];
  const arrived = d?.people.filter((p) => p.arrived_at) ?? [];

  return (
    <div className="flex flex-col gap-4">
      {view.services.length === 0 && <Notice>There is no service today.</Notice>}
      {(view.teams.length > 1 || !d) && (
        <ul aria-label="Teams" className="flex flex-col gap-2">
          {view.teams.map((t) => (
            <li key={t.id}>
              <button
                type="button"
                aria-pressed={d?.id === t.id}
                onClick={() => setTeamId(t.id)}
                className={cn(
                  "flex min-h-14 w-full items-center justify-between rounded-2xl border-2 px-4 text-left",
                  d?.id === t.id ? "border-primary bg-primary-soft" : "border-border bg-surface",
                )}
              >
                <span className="text-lg font-bold">{t.name}</span>
                <span className="text-base tabular-nums">
                  {t.arrived} of {t.total}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {d && (
        <>
          <div className="bg-primary text-primary-foreground rounded-2xl p-5">
            <p className="text-xl font-bold">
              {d.name} today: {d.arrived} of {d.total} arrived
            </p>
            <div className="mt-3 h-3 overflow-hidden rounded-full bg-white/20" aria-hidden="true">
              <div
                className="bg-accent h-full rounded-full"
                style={{ width: `${d.total ? Math.round((d.arrived / d.total) * 100) : 0}%` }}
              />
            </div>
          </div>
          <FormError message={error} />
          <section aria-label="Not arrived yet" className="flex flex-col gap-2">
            <h2 className="text-lg font-bold">Not arrived yet ({notArrived.length})</h2>
            {notArrived.length === 0 && (
              <p className="text-muted-foreground text-base">Everyone is here.</p>
            )}
            <ul className="flex flex-col gap-2">
              {notArrived.map((p) => (
                <li
                  key={p.id}
                  aria-label={p.full_name}
                  className="bg-surface border-border flex min-h-20 items-center gap-3 rounded-2xl border px-3 py-2"
                >
                  <MemberAvatar name={p.full_name} category={p.category} />
                  <div className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-lg font-bold">{p.full_name}</span>
                    {p.phone && (
                      <span className="text-muted-foreground text-base">
                        {formatPhone(p.phone)}
                      </span>
                    )}
                  </div>
                  {p.phone && (
                    <a
                      href={`tel:${p.phone}`}
                      aria-label={`Call ${p.full_name}`}
                      className="border-border hover:bg-primary-soft flex size-12 items-center justify-center rounded-full border-2"
                    >
                      <Phone className="size-5" aria-hidden="true" />
                    </a>
                  )}
                  {d.can_mark_early && openService && (
                    <Button
                      variant="outline"
                      size="touch"
                      disabled={early.isPending}
                      onClick={() => {
                        setError(null);
                        early.mutate(p.id);
                      }}
                    >
                      Arrived early
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </section>
          <section aria-label="Arrived" className="flex flex-col gap-2">
            <h2 className="text-lg font-bold">Arrived ({arrived.length})</h2>
            <ul className="flex flex-col gap-1">
              {arrived.map((p) => (
                <li key={p.id} className="flex min-h-12 items-center justify-between text-lg">
                  <span>{p.full_name}</span>
                  <span className="text-muted-foreground text-base tabular-nums">
                    {p.arrived_at && timeOf(p.arrived_at)}
                    {p.method === "early_arrival_by_leader" && " · early"}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}
