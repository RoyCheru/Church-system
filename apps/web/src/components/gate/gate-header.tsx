"use client";

import { CloudOff, Loader2, RefreshCw, Wifi } from "lucide-react";

import type { Counts } from "@/lib/gate/search";
import { cn } from "@/lib/utils";

export function SyncBadge({
  reachable,
  pending,
  syncing,
  onSync,
}: {
  reachable: boolean;
  pending: number;
  syncing: boolean;
  onSync: () => void;
}) {
  const label = !reachable
    ? `Offline · ${pending} to sync`
    : pending > 0
      ? `${pending} to sync`
      : "All synced";
  const Icon = !reachable ? CloudOff : syncing ? Loader2 : pending > 0 ? RefreshCw : Wifi;
  return (
    <button
      type="button"
      onClick={onSync}
      aria-label={`${label}. Sync now`}
      className={cn(
        "flex min-h-12 shrink-0 items-center gap-1.5 rounded-full px-3 text-sm font-bold whitespace-nowrap sm:px-4 sm:text-base",
        !reachable || pending > 0 ? "bg-accent text-accent-foreground" : "bg-white/15 text-white",
      )}
    >
      <Icon className={cn("size-5", syncing && "animate-spin")} aria-hidden="true" />
      <span role="status">{label}</span>
    </button>
  );
}

function Tile({ n, label }: { n: number; label: string }) {
  return (
    <div className="flex flex-1 flex-col items-center rounded-xl bg-white/10 px-2 py-2">
      <span className="text-2xl font-bold tabular-nums">{n}</span>
      <span className="text-sm text-white/85">{label}</span>
    </div>
  );
}

export function GateHeader({
  title,
  counts,
  badge,
  extra,
}: {
  title: string;
  counts: Counts;
  badge: React.ReactNode;
  extra?: React.ReactNode;
}) {
  return (
    <section
      aria-label="Gate register"
      className="bg-primary text-primary-foreground flex flex-col gap-4 rounded-3xl px-5 pt-5 pb-6"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <span className="text-accent text-sm font-bold tracking-widest uppercase">
            Gate register
          </span>
          <h1 className="font-serif text-2xl leading-tight font-bold sm:text-3xl">{title}</h1>
        </div>
        {badge}
      </div>
      <div className="flex items-end gap-3">
        <div className="flex flex-col pr-1">
          <span
            className="text-5xl leading-none font-bold tabular-nums"
            data-testid="checked-in-total"
          >
            {counts.total}
          </span>
          <span className="text-base text-white/85">checked in</span>
        </div>
        <div className="flex flex-1 gap-2">
          <Tile n={counts.men} label="Men" />
          <Tile n={counts.women} label="Women" />
          <Tile n={counts.children} label="Children" />
        </div>
      </div>
      {extra}
    </section>
  );
}
