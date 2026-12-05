"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FormError, Notice } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { Button } from "@/components/ui/button";
import { ApiError, api, apiDownload } from "@/lib/api/client";
import type { DeletionRequest, MemberDetail } from "@/lib/api/types";
import { formatDate } from "@/lib/members";
import { qk } from "@/lib/queries";

const CONSENT_TEXT = {
  pending: "Not asked yet",
  given: "Given",
  withdrawn: "Withdrawn",
} as const;

const METHOD_TEXT = { form: "form", verbal: "told us", paper: "paper form", app: "app" } as const;

/** Consent, data-access export and delete-on-request (ADR-014, ADR-021, ADR-032). */
export function PrivacyCard({ member }: { member: MemberDetail }) {
  const qc = useQueryClient();
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [confirmApprove, setConfirmApprove] = useState(false);
  const onError = (e: unknown) => setError(e instanceof ApiError ? e.message : "Could not save.");
  const refresh = (m?: MemberDetail) => {
    setError(null);
    if (m) qc.setQueryData(qk.member(member.id), m);
    else void qc.invalidateQueries({ queryKey: qk.member(member.id) });
    void qc.invalidateQueries({ queryKey: qk.deletionRequests });
  };

  const consent = useMutation({
    mutationFn: (json: { status: "given" | "withdrawn"; method?: "verbal" | "paper" }) =>
      api<MemberDetail>(`/api/v1/members/${member.id}/consent`, { method: "POST", json }),
    onSuccess: refresh,
    onError,
  });
  const exportData = useMutation({
    mutationFn: () => apiDownload(`/api/v1/members/${member.id}/export`, "member-data.json"),
    onError,
  });
  const request = useMutation({
    mutationFn: () =>
      api<DeletionRequest>(`/api/v1/members/${member.id}/deletion-requests`, {
        method: "POST",
        json: { reason },
      }),
    onSuccess: () => {
      setAsking(false);
      setReason("");
      refresh();
    },
    onError,
  });
  const decide = useMutation({
    mutationFn: (action: "approve" | "reject") =>
      api<DeletionRequest>(`/api/v1/deletion-requests/${member.deletion_request?.id}/${action}`, {
        method: "POST",
        json: { note: note || null },
      }),
    onSuccess: (_r, action) => {
      void qc.invalidateQueries({ queryKey: qk.members });
      void qc.invalidateQueries({ queryKey: qk.deletionRequests });
      if (action === "approve") router.push("/members");
      else refresh();
    },
    onError,
  });

  const c = member.consent;
  const pending = member.deletion_request;

  return (
    <SectionCard title="Data & privacy" id="privacy">
      <div className="flex items-start gap-3">
        <ShieldCheck
          className={c.status === "given" ? "text-success size-6" : "text-warning size-6"}
          aria-hidden="true"
        />
        <div className="flex flex-col">
          <p className="text-lg font-bold">
            Consent: {CONSENT_TEXT[c.status]}
            {c.status === "given" && c.given_at && ` · ${formatDate(c.given_at)}`}
          </p>
          <p className="text-muted-foreground text-base">
            {c.status === "given" && c.method && `How: ${METHOD_TEXT[c.method]}. `}
            {c.recorded_by && `Recorded by ${c.recorded_by}.`}
            {member.sms_opt_out && " Does not want SMS."}
          </p>
        </div>
      </div>
      {member.can.edit && (
        <div className="flex flex-wrap gap-2">
          {c.status !== "given" && (
            <>
              <Button
                variant="outline"
                size="touch"
                disabled={consent.isPending}
                onClick={() => consent.mutate({ status: "given", method: "verbal" })}
              >
                They agreed (verbal)
              </Button>
              <Button
                variant="outline"
                size="touch"
                disabled={consent.isPending}
                onClick={() => consent.mutate({ status: "given", method: "paper" })}
              >
                They signed a form
              </Button>
            </>
          )}
          {c.status !== "withdrawn" && (
            <Button
              variant="ghost"
              size="touch"
              disabled={consent.isPending}
              onClick={() => consent.mutate({ status: "withdrawn" })}
            >
              Consent withdrawn
            </Button>
          )}
        </div>
      )}

      {member.can.export && (
        <Button
          variant="outline"
          size="touch"
          className="self-start"
          disabled={exportData.isPending}
          onClick={() => exportData.mutate()}
        >
          <Download className="size-5" aria-hidden="true" />
          {exportData.isPending ? "Preparing…" : "Download their data"}
        </Button>
      )}

      {pending && (
        <div className="border-warning/40 bg-warning-soft flex flex-col gap-3 rounded-xl border-2 p-4">
          <p className="text-warning text-lg font-bold">Deletion requested</p>
          <p className="text-base">
            {pending.requested_by ?? "Someone"} on {formatDate(pending.created_at)}:{" "}
            <q>{pending.reason}</q>
          </p>
          {member.can.approve_deletion ? (
            <>
              <label className="flex flex-col gap-1.5">
                <span className="text-base font-bold">Note (optional)</span>
                <input
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  className="border-border bg-surface min-h-12 rounded-xl border-2 px-4 text-base"
                />
              </label>
              {confirmApprove ? (
                <div className="flex flex-col gap-2">
                  <Notice tone="warning">
                    This removes {member.full_name}&apos;s name, phone, location, birth date, notes
                    and family links for good. Attendance and giving totals stay as &ldquo;Removed
                    member&rdquo;.
                  </Notice>
                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="danger"
                      size="touch"
                      disabled={decide.isPending}
                      onClick={() => decide.mutate("approve")}
                    >
                      Yes, remove their data
                    </Button>
                    <Button variant="outline" size="touch" onClick={() => setConfirmApprove(false)}>
                      Cancel
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button variant="danger" size="touch" onClick={() => setConfirmApprove(true)}>
                    Approve deletion
                  </Button>
                  <Button
                    variant="outline"
                    size="touch"
                    disabled={decide.isPending}
                    onClick={() => decide.mutate("reject")}
                  >
                    Don&apos;t approve
                  </Button>
                </div>
              )}
            </>
          ) : (
            <p className="text-muted-foreground text-base">Waiting for the Bishop.</p>
          )}
        </div>
      )}

      {member.can.request_deletion &&
        (asking ? (
          <form
            className="flex flex-col gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              request.mutate();
            }}
          >
            <label htmlFor="deletion-reason" className="text-base font-bold">
              Why? (who asked, and when)
            </label>
            <textarea
              id="deletion-reason"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="border-border bg-surface min-h-24 rounded-xl border-2 p-3 text-base"
            />
            <p className="text-muted-foreground text-sm">
              The Bishop must approve. Their data is then removed for good.
            </p>
            <div className="flex gap-2">
              <Button
                type="submit"
                variant="danger"
                size="touch"
                disabled={request.isPending || reason.trim().length < 3}
              >
                Send request
              </Button>
              <Button type="button" variant="outline" size="touch" onClick={() => setAsking(false)}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <Button
            variant="ghost"
            size="touch"
            className="text-error self-start"
            onClick={() => setAsking(true)}
          >
            Ask to delete their data
          </Button>
        ))}
      <FormError message={error} />
    </SectionCard>
  );
}
