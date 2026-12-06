"use client";

import type { GateService, ServiceCounts } from "@/lib/gate/remote";

export type ServiceSummary = {
  service: GateService;
  counts: ServiceCounts;
  early_arrivals: number;
  new_visitors: { id: string; full_name: string }[];
  day: { services: (GateService & { counts: ServiceCounts })[]; unique: ServiceCounts } | null;
};

function Line({ label, value }: { label: string; value: number }) {
  return (
    <div className="border-border flex items-center justify-between border-b py-3 last:border-0">
      <span className="text-lg">{label}</span>
      <span className="text-2xl font-bold tabular-nums">{value}</span>
    </div>
  );
}

export function SummaryCard({ summary }: { summary: ServiceSummary }) {
  const c = summary.counts;
  return (
    <section
      aria-label="Register summary"
      className="bg-surface border-border flex flex-col gap-4 rounded-2xl border p-5"
    >
      <div className="flex flex-col gap-1">
        <h2 className="font-serif text-2xl font-bold">{summary.service.title} summary</h2>
        <p className="text-muted-foreground text-base">
          {summary.service.status === "closed" ? "Register closed." : "Register still open."}
        </p>
      </div>
      <div className="flex flex-col">
        <Line label="Checked in" value={c.total} />
        <Line label="Men" value={c.men} />
        <Line label="Women" value={c.women} />
        <Line label="Children" value={c.children} />
        {summary.early_arrivals > 0 && (
          <Line label="Marked early by leaders" value={summary.early_arrivals} />
        )}
      </div>
      <div className="flex flex-col gap-2">
        <h3 className="text-lg font-bold">New visitors ({summary.new_visitors.length})</h3>
        {summary.new_visitors.length === 0 ? (
          <p className="text-muted-foreground text-base">No first-time visitors.</p>
        ) : (
          <ul className="flex flex-col gap-1 text-lg">
            {summary.new_visitors.map((v) => (
              <li key={v.id}>{v.full_name}</li>
            ))}
          </ul>
        )}
      </div>
      {summary.day && (
        <div className="bg-primary-soft text-primary flex flex-col gap-1 rounded-xl p-4">
          <h3 className="text-lg font-bold">The whole day</h3>
          {summary.day.services.map((s) => (
            <p key={s.id} className="text-base">
              {s.title} ({s.start_time}): {s.counts.total}
            </p>
          ))}
          <p className="text-base font-bold">
            {summary.day.unique.total} different people (anyone at two services counts once)
          </p>
        </div>
      )}
    </section>
  );
}
