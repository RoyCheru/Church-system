"use client";

import Link from "next/link";

import { audienceLabel, barShares, progressText, when } from "@/lib/messages/format";
import type { Message } from "@/lib/messages/types";

export function DeliveryBar({ m }: { m: Message }) {
  const b = barShares(m);
  return (
    <div
      className="bg-muted flex h-3 w-full overflow-hidden rounded-full"
      role="img"
      aria-label={progressText(m)}
    >
      <span className="bg-success h-full" style={{ width: `${b.delivered}%` }} />
      <span className="bg-primary/40 h-full" style={{ width: `${b.pending}%` }} />
      <span className="bg-error h-full" style={{ width: `${b.failed}%` }} />
    </div>
  );
}

export function MessageCard({ m }: { m: Message }) {
  const c = m.counts;
  const pending = c.sent - c.delivered + c.submitted + c.queued;
  const stamp =
    m.scheduled_for && m.status === "scheduled" ? m.scheduled_for : (m.started_at ?? m.created_at);
  return (
    <li className="border-border bg-surface flex flex-col gap-3 rounded-2xl border p-5 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col">
          <Link
            href={`/messages/${m.id}`}
            className="text-foreground text-lg font-bold hover:underline"
          >
            {m.title}
          </Link>
          <span className="text-muted-foreground text-base">
            {audienceLabel(m) !== m.title ? `${audienceLabel(m)} · ` : ""}
            {m.status === "scheduled" ? "Scheduled " : ""}
            {when(stamp)}
          </span>
        </div>
        <span className="bg-primary-soft text-primary shrink-0 rounded-lg px-3 py-1 text-sm font-bold">
          SMS
        </span>
      </div>
      {m.status === "scheduled" || m.status === "cancelled" ? (
        <p className="text-muted-foreground text-base font-bold">{progressText(m)}</p>
      ) : (
        <>
          <DeliveryBar m={m} />
          {m.status === "sending" && (
            <p className="text-foreground text-base font-bold">{progressText(m)}</p>
          )}
          <p className="flex flex-wrap gap-x-5 gap-y-1 text-base font-bold">
            <span className="text-success">● {c.delivered} delivered</span>
            <span className="text-primary">● {pending} pending</span>
            <span className="text-error">● {c.failed} failed</span>
          </p>
        </>
      )}
      {c.failed > 0 ? (
        <Link
          href={`/messages/${m.id}?status=failed`}
          className="text-primary flex min-h-12 items-center text-base font-bold hover:underline"
        >
          View failed numbers &amp; resend →
        </Link>
      ) : (
        <Link
          href={`/messages/${m.id}`}
          className="text-primary flex min-h-12 items-center text-base font-bold hover:underline"
        >
          Details →
        </Link>
      )}
    </li>
  );
}
