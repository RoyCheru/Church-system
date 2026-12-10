"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { ChoiceChips } from "@/components/followups/chips";
import { DeliveryBar } from "@/components/messages/message-card";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { plural } from "@/lib/dashboard/format";
import {
  SKIP_LABEL,
  STATUS_LABEL,
  audienceLabel,
  kes,
  progressText,
  when,
} from "@/lib/messages/format";
import { mk, useMessage, useRecipients } from "@/lib/messages/queries";
import type { Message, RecipientStatus } from "@/lib/messages/types";
import { formatPhone } from "@/lib/phone";
import { cn } from "@/lib/utils";

type Filter = RecipientStatus | "all";
const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "delivered", label: "Delivered" },
  { key: "sent", label: "Sent" },
  { key: "failed", label: "Failed" },
  { key: "queued", label: "Waiting" },
  { key: "skipped", label: "Not sent" },
];

const TONE: Partial<Record<RecipientStatus, string>> = {
  delivered: "text-success",
  failed: "text-error",
  skipped: "text-muted-foreground",
  cancelled: "text-muted-foreground",
};

function Body() {
  const { id } = useParams<{ id: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const raw = params.get("status") as Filter | null;
  const filter: Filter = raw && FILTERS.some((f) => f.key === raw) ? raw : "all";
  const msg = useMessage(id);
  const people = useRecipients(id, filter);
  const [error, setError] = useState<string | null>(null);

  const fail = (e: unknown) =>
    setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
  const resend = useMutation({
    mutationFn: () => api<Message>(`/api/v1/messages/${id}/resend-failed`, { method: "POST" }),
    onSuccess: (m) => {
      void qc.invalidateQueries({ queryKey: mk.all });
      router.push(`/messages/${m.id}`);
    },
    onError: fail,
  });
  const cancel = useMutation({
    mutationFn: () => api<Message>(`/api/v1/messages/${id}/cancel`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: mk.all }),
    onError: fail,
  });

  if (msg.error)
    return (
      <FormError
        message={msg.error instanceof ApiError ? msg.error.message : "Could not load the message."}
      />
    );
  const m = msg.data;
  if (!m) return <SectionCardSkeleton rows={4} />;
  const c = m.counts;

  return (
    <>
      <PageHeader
        title={m.title}
        subtitle={`${audienceLabel(m) !== m.title ? `${audienceLabel(m)} · ` : ""}${when(m.scheduled_for && m.status === "scheduled" ? m.scheduled_for : (m.started_at ?? m.created_at))}`}
        backHref="/messages"
      />
      <div className="flex flex-col gap-5">
        <SectionCard title="Message">
          <p className="text-foreground text-lg whitespace-pre-wrap">{m.body}</p>
          <p className="text-muted-foreground text-base">
            {m.created_by ? `By ${m.created_by} · ` : ""}
            {plural(m.units, "SMS", "SMS")}
            {m.cost_cents > 0 ? ` · ${kes(m.cost_cents)}` : ""}
          </p>
        </SectionCard>
        <SectionCard title="Delivery" subtitle={progressText(m)}>
          {m.status !== "scheduled" && m.status !== "cancelled" && <DeliveryBar m={m} />}
          <p className="flex flex-wrap gap-x-5 gap-y-1 text-base font-bold">
            <span className="text-success">● {c.delivered} delivered</span>
            <span className="text-primary">
              ● {c.sent - c.delivered + c.submitted + c.queued} pending
            </span>
            <span className="text-error">● {c.failed} failed</span>
            {c.skipped > 0 && <span className="text-muted-foreground">{c.skipped} not sent</span>}
          </p>
          <FormError message={error} />
          <div className="flex flex-wrap gap-2">
            {c.failed > 0 && (
              <Button
                size="lg"
                className="min-h-12 px-5 text-base font-bold"
                disabled={resend.isPending}
                onClick={() => {
                  setError(null);
                  if (
                    window.confirm(
                      `Send this message again to ${plural(c.failed, "failed number")}?`,
                    )
                  )
                    resend.mutate();
                }}
              >
                Resend to {plural(c.failed, "failed number")}
              </Button>
            )}
            {(m.status === "scheduled" || (m.status === "sending" && c.queued > 0)) && (
              <Button
                variant="outline"
                size="lg"
                className="min-h-12 px-5 text-base font-bold"
                disabled={cancel.isPending}
                onClick={() => {
                  setError(null);
                  if (window.confirm("Stop the messages not yet sent?")) cancel.mutate();
                }}
              >
                {m.status === "scheduled" ? "Cancel message" : "Stop sending the rest"}
              </Button>
            )}
          </div>
        </SectionCard>
        <SectionCard title="People">
          <ChoiceChips
            label="Filter by status"
            options={FILTERS}
            value={filter}
            onChange={(f) =>
              router.replace(f === "all" ? `/messages/${id}` : `/messages/${id}?status=${f}`)
            }
          />
          {!people.data && <SectionCardSkeleton rows={3} />}
          {people.data &&
            (people.data.items.length === 0 ? (
              <p className="text-muted-foreground text-base">Nobody here.</p>
            ) : (
              <ul className="divide-border flex flex-col divide-y" aria-label="People">
                {people.data.items.map((r) => (
                  <li key={r.id} className="flex items-start justify-between gap-3 py-3">
                    <span className="flex min-w-0 flex-col">
                      <span className="text-foreground text-base font-bold">{r.name}</span>
                      <span className="text-muted-foreground text-base">
                        {r.phone ? formatPhone(r.phone) : "No phone"}
                        {r.failure_reason && ` · ${r.failure_reason}`}
                        {r.skip_reason === "left_out"
                          ? ` · Left out by ${m.created_by ?? "the sender"}`
                          : r.skip_reason && ` · ${SKIP_LABEL[r.skip_reason]}`}
                      </span>
                    </span>
                    <span
                      className={cn(
                        "shrink-0 text-base font-bold",
                        TONE[r.status] ?? "text-primary",
                      )}
                    >
                      {STATUS_LABEL[r.status]}
                    </span>
                  </li>
                ))}
              </ul>
            ))}
          {people.data && people.data.total > people.data.items.length && (
            <p className="text-muted-foreground text-base">
              Showing {people.data.items.length} of {people.data.total}.
            </p>
          )}
        </SectionCard>
      </div>
    </>
  );
}

export default function MessagePage() {
  return (
    <RequireNav nav="messages">
      <Suspense fallback={<SectionCardSkeleton rows={4} />}>
        <Body />
      </Suspense>
    </RequireNav>
  );
}
