"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { FormError, Switch } from "@/components/church/form";
import { ChoiceChips } from "@/components/followups/chips";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { ABSENCE_REASONS } from "@/lib/attendance/format";
import { METHOD_LABEL, OUTCOME_LABEL } from "@/lib/followups/format";
import { fk } from "@/lib/followups/queries";
import type { LogMethod, LogOutcome } from "@/lib/followups/types";

const METHODS = (Object.keys(METHOD_LABEL) as LogMethod[]).map((key) => ({
  key,
  label: METHOD_LABEL[key],
}));
const OUTCOMES = (Object.keys(OUTCOME_LABEL) as LogOutcome[]).map((key) => ({
  key,
  label: OUTCOME_LABEL[key],
}));
type Reason = (typeof ABSENCE_REASONS)[number]["value"];
const REASON_CHIPS = ABSENCE_REASONS.map((r) => ({ key: r.value as Reason, label: r.label }));

/** Log what was done (R-37: closes the follow-up unless "Keep open"), or dismiss it. */
export function LogFollowupForm({
  followupId,
  name,
  onDone,
  sunday = false,
}: {
  followupId: string;
  name: string;
  onDone: () => void;
  /** A Sunday follow-up: offer "why they missed" (R-50 C, sets the absence reason). */
  sunday?: boolean;
}) {
  const [reason, setReason] = useState<Reason | null>(null);
  const qc = useQueryClient();
  const [method, setMethod] = useState<LogMethod>("call");
  const [outcome, setOutcome] = useState<LogOutcome | null>(null);
  const [note, setNote] = useState("");
  const [keepOpen, setKeepOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const finish = () => {
    void qc.invalidateQueries({ queryKey: fk.all });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
    onDone();
  };
  const fail = (e: unknown) =>
    setError(e instanceof ApiError ? e.message : "Could not save. Please try again.");

  const save = useMutation({
    mutationFn: () =>
      api(`/api/v1/followups/${followupId}/logs`, {
        method: "POST",
        json: {
          method,
          outcome,
          note: note.trim() || null,
          keep_open: keepOpen,
          ...(sunday && reason ? { absence_reason: reason } : {}),
        },
      }),
    onSuccess: finish,
    onError: fail,
  });
  const dismiss = useMutation({
    mutationFn: () =>
      api(`/api/v1/followups/${followupId}/dismiss`, {
        method: "POST",
        json: { note: note.trim() || null },
      }),
    onSuccess: finish,
    onError: fail,
  });

  return (
    <form
      aria-label={`Log follow-up for ${name}`}
      className="border-border bg-muted/40 flex flex-col gap-4 rounded-xl border-2 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        if (!outcome) {
          setError("Choose how it went.");
          return;
        }
        if (reason === "other" && !note.trim()) {
          setError("Add a note for “Other”.");
          return;
        }
        save.mutate();
      }}
    >
      <div className="flex flex-col gap-2">
        <p className="text-foreground text-base font-bold">How did you reach {name}?</p>
        <ChoiceChips label="Method" options={METHODS} value={method} onChange={setMethod} />
      </div>
      <div className="flex flex-col gap-2">
        <p className="text-foreground text-base font-bold">How did it go?</p>
        <ChoiceChips label="Outcome" options={OUTCOMES} value={outcome} onChange={setOutcome} />
      </div>
      {sunday && (
        <div className="flex flex-col gap-2">
          <p className="text-foreground text-base font-bold">
            Why did they miss Sunday? <span className="font-normal">(optional)</span>
          </p>
          <ChoiceChips
            label="Absence reason"
            options={REASON_CHIPS}
            value={reason}
            onChange={setReason}
          />
        </div>
      )}
      <label className="flex flex-col gap-2">
        <span className="text-foreground text-base font-bold">Note (optional)</span>
        <textarea
          value={note}
          maxLength={500}
          rows={2}
          onChange={(e) => setNote(e.target.value)}
          placeholder="e.g. Was travelling, will come next Sunday"
          className="border-border bg-surface text-foreground focus-visible:border-primary min-h-20 w-full rounded-xl border-2 px-4 py-3 text-base"
        />
      </label>
      <div className="flex items-center justify-between gap-3">
        <span className="text-foreground text-base">
          Keep open
          <span className="text-muted-foreground block text-sm">
            Otherwise it moves to &ldquo;Followed up&rdquo;
          </span>
        </span>
        <Switch checked={keepOpen} onChange={setKeepOpen} label="Keep open" />
      </div>
      <FormError message={error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="xl" disabled={save.isPending}>
          Save
        </Button>
        <Button type="button" variant="ghost" size="xl" onClick={onDone}>
          Cancel
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="xl"
          className="text-muted-foreground ml-auto"
          disabled={dismiss.isPending}
          onClick={() => {
            if (window.confirm(`Dismiss this follow-up for ${name}?`)) dismiss.mutate();
          }}
        >
          Dismiss
        </Button>
      </div>
    </form>
  );
}
