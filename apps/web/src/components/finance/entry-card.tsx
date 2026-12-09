"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { FormError, TextInput } from "@/components/church/form";
import { StatusBadge } from "@/components/church/status-badge";
import { RecordForm } from "@/components/finance/record-form";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { entryDetail, kes, statusBadge } from "@/lib/finance/format";
import { fk } from "@/lib/finance/queries";
import type { Collection } from "@/lib/finance/types";
import { cn } from "@/lib/utils";

export function EntryCard({ c, highlight }: { c: Collection; highlight?: boolean }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"view" | "edit" | "reject">("view");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const badge = statusBadge(c);
  const done = () => {
    void qc.invalidateQueries({ queryKey: fk.all });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
    setMode("view");
  };
  const fail = (e: unknown) =>
    setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
  const verify = useMutation({
    mutationFn: () => api(`/api/v1/collections/${c.id}/verify`, { method: "POST" }),
    onSuccess: done,
    onError: fail,
  });
  const reject = useMutation({
    mutationFn: () =>
      api(`/api/v1/collections/${c.id}/reject`, {
        method: "POST",
        json: { reason: reason.trim() },
      }),
    onSuccess: done,
    onError: fail,
  });

  if (mode === "edit")
    return (
      <li className="border-border bg-surface rounded-2xl border p-5 shadow-sm">
        <RecordForm initial={c} onDone={done} />
      </li>
    );

  return (
    <li
      id={`collection-${c.id}`}
      className={cn(
        "border-border bg-surface flex flex-col gap-2 rounded-2xl border p-5 shadow-sm",
        highlight && "border-primary border-2",
        c.status === "rejected" && "opacity-80",
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <span className="text-foreground text-lg font-bold">{c.type_label}</span>
        <span
          className={cn(
            "text-primary text-xl font-bold",
            c.status === "rejected" && "text-muted-foreground line-through",
          )}
        >
          {kes(c.amount_cents)}
        </span>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-muted-foreground text-base">{entryDetail(c)}</span>
        <StatusBadge tone={badge.tone}>{badge.label}</StatusBadge>
      </div>
      {c.note && <p className="text-muted-foreground text-base">“{c.note}”</p>}

      {mode === "reject" && (
        <div className="flex flex-col gap-2">
          <TextInput
            aria-label="Why is it rejected?"
            value={reason}
            maxLength={300}
            placeholder="e.g. Counted twice, the envelope says 3,000"
            onChange={(e) => setReason(e.target.value)}
          />
        </div>
      )}
      <FormError message={error} />
      {(c.can.verify || c.can.edit || c.can.reject) && (
        <div className="flex flex-wrap gap-2 pt-1">
          {mode === "reject" ? (
            <>
              <Button
                variant="destructive"
                size="lg"
                className="min-h-12 px-5 text-base font-bold"
                disabled={reject.isPending || reason.trim().length < 3}
                onClick={() => {
                  setError(null);
                  reject.mutate();
                }}
              >
                {c.status === "verified" ? "Reject this verified entry" : "Reject"}
              </Button>
              <Button
                variant="ghost"
                size="lg"
                className="min-h-12 px-5 text-base"
                onClick={() => setMode("view")}
              >
                Cancel
              </Button>
            </>
          ) : (
            <>
              {c.can.verify && (
                <Button
                  size="lg"
                  className="min-h-12 px-5 text-base font-bold"
                  disabled={verify.isPending}
                  onClick={() => {
                    setError(null);
                    verify.mutate();
                  }}
                >
                  Confirm {kes(c.amount_cents)}
                </Button>
              )}
              {c.can.edit && (
                <Button
                  variant="outline"
                  size="lg"
                  className="min-h-12 px-5 text-base font-bold"
                  onClick={() => setMode("edit")}
                >
                  Edit
                </Button>
              )}
              {c.can.reject && c.status === "pending_verification" && (
                <Button
                  variant="ghost"
                  size="lg"
                  className="text-error min-h-12 px-5 text-base font-bold"
                  onClick={() => setMode("reject")}
                >
                  Reject
                </Button>
              )}
              {c.can.reject && c.status === "verified" && (
                <button
                  type="button"
                  onClick={() => setMode("reject")}
                  className="text-muted-foreground min-h-12 text-base underline underline-offset-4"
                >
                  Something wrong? Reject and re-record
                </button>
              )}
            </>
          )}
        </div>
      )}
    </li>
  );
}
