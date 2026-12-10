"use client";

import { useQueryClient } from "@tanstack/react-query";
import { MessageSquare, Phone } from "lucide-react";
import { useState } from "react";

import { FormError, TextInput } from "@/components/church/form";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { ChoiceChips } from "@/components/followups/chips";
import { LogFollowupForm } from "@/components/followups/log-form";
import { MemberAvatar } from "@/components/members/member-bits";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import {
  ABSENCE_FILTERS,
  ABSENCE_REASONS,
  filterAbsent,
  type AbsenceFilter,
  type AbsentPerson,
} from "@/lib/attendance/format";
import { ak, setAbsenceReason, useAbsent } from "@/lib/attendance/queries";
import { dayMonth } from "@/lib/dashboard/format";
import { cn } from "@/lib/utils";

type Reason = (typeof ABSENCE_REASONS)[number]["value"];
const REASON_CHIPS = ABSENCE_REASONS.map((r) => ({ key: r.value as Reason, label: r.label }));

function ReasonForm({
  serviceId,
  person,
  onDone,
}: {
  serviceId: string;
  person: AbsentPerson;
  onDone: () => void;
}) {
  const qc = useQueryClient();
  const [reason, setReason] = useState<Reason | null>(
    (person.reason?.reason as Reason | undefined) ?? null,
  );
  const [note, setNote] = useState(person.reason?.note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      aria-label={`Reason for ${person.full_name}`}
      className="border-border bg-muted/40 flex flex-col gap-3 rounded-xl border-2 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!reason) return setError("Choose a reason.");
        if (reason === "other" && !note.trim()) return setError("Add a note for “Other”.");
        setBusy(true);
        setError(null);
        setAbsenceReason(serviceId, person.id, reason, note.trim() || null)
          .then(() => {
            void qc.invalidateQueries({ queryKey: ak.all });
            onDone();
          })
          .catch((err) => setError(err instanceof ApiError ? err.message : "Could not save."))
          .finally(() => setBusy(false));
      }}
    >
      <ChoiceChips label="Reason" options={REASON_CHIPS} value={reason} onChange={setReason} />
      <TextInput
        aria-label="Note"
        placeholder={reason === "other" ? "What happened? (needed)" : "Note (optional)"}
        maxLength={300}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <FormError message={error} />
      <div className="flex gap-2">
        <Button type="submit" size="touch" disabled={busy}>
          Save reason
        </Button>
        <Button type="button" variant="ghost" size="touch" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

function AbsentRow({ person, serviceId }: { person: AbsentPerson; serviceId: string }) {
  const [mode, setMode] = useState<"none" | "reason" | "log">("none");
  const p = person;
  const missed =
    p.consecutive_missed === 1 ? "Missed 1 Sunday" : `Missed ${p.consecutive_missed} Sundays`;
  return (
    <li
      aria-label={p.full_name}
      className={cn(
        "bg-surface flex flex-col gap-3 rounded-2xl border-2 px-3 py-3",
        p.consecutive_missed >= 3 ? "border-error/50" : "border-border",
      )}
    >
      <div className="flex items-start gap-3">
        <MemberAvatar name={p.full_name} category={p.category} status={p.status} />
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <span className="text-lg font-bold">{p.full_name}</span>
          <span className="text-muted-foreground text-base">
            {missed}
            {p.last_seen ? ` · last seen ${dayMonth(p.last_seen)}` : " · not seen yet"}
          </span>
          <div className="flex flex-wrap gap-1.5">
            {p.status === "visitor" && (
              <span className="bg-accent/20 text-foreground rounded-full px-2.5 py-0.5 text-sm font-bold">
                Visitor · {p.visits ?? 0} {p.visits === 1 ? "visit" : "visits"}
              </span>
            )}
            {p.reason ? (
              <span className="bg-success-soft text-success rounded-full px-2.5 py-0.5 text-sm font-bold">
                {p.reason.label}
                {p.reason.note ? `: ${p.reason.note}` : ""}
              </span>
            ) : (
              <span className="bg-warning/15 text-foreground rounded-full px-2.5 py-0.5 text-sm font-bold">
                No reason
              </span>
            )}
            {p.departments.map((d) => (
              <span
                key={d.id}
                className="border-border text-muted-foreground rounded-full border px-2.5 py-0.5 text-sm"
              >
                {d.name}
              </span>
            ))}
          </div>
        </div>
      </div>
      {mode === "reason" ? (
        <ReasonForm serviceId={serviceId} person={p} onDone={() => setMode("none")} />
      ) : mode === "log" && p.followup_id ? (
        <LogFollowupForm
          followupId={p.followup_id}
          name={p.full_name}
          sunday
          onDone={() => setMode("none")}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          {p.phone && (
            <>
              <a
                href={`tel:${p.phone}`}
                className="border-border inline-flex min-h-12 items-center gap-2 rounded-xl border-2 px-4 text-base font-bold"
                aria-label={`Call ${p.full_name}`}
              >
                <Phone className="size-5" aria-hidden="true" /> Call
              </a>
              <a
                href={`sms:${p.phone}`}
                className="border-border inline-flex min-h-12 items-center gap-2 rounded-xl border-2 px-4 text-base font-bold"
                aria-label={`SMS ${p.full_name}`}
              >
                <MessageSquare className="size-5" aria-hidden="true" /> SMS
              </a>
            </>
          )}
          {p.followup_id && (
            <Button variant="outline" size="touch" onClick={() => setMode("log")}>
              Log follow-up
            </Button>
          )}
          {p.can_add_reason && (
            <Button
              variant="outline"
              size="touch"
              aria-label={`${p.reason ? "Change reason" : "Add reason"} for ${p.full_name}`}
              onClick={() => setMode("reason")}
            >
              {p.reason ? "Change reason" : "Add reason"}
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

export function AbsentList({
  serviceId,
  departmentId,
}: {
  serviceId: string;
  departmentId: string | null;
}) {
  const q = useAbsent(serviceId, departmentId);
  const [filter, setFilter] = useState<AbsenceFilter>("all");
  if (q.error) {
    return (
      <FormError
        message={q.error instanceof ApiError ? q.error.message : "Could not load the list."}
      />
    );
  }
  if (!q.data) return <SectionCardSkeleton rows={5} />;
  const all = q.data.people;
  const counts = Object.fromEntries(
    ABSENCE_FILTERS.map((f) => [f.value, filterAbsent(all, f.value).length]),
  ) as Record<AbsenceFilter, number>;
  const shown = filterAbsent(all, filter);
  return (
    <div className="flex flex-col gap-4">
      <p className="text-muted-foreground text-base">
        Members, and visitors seen in the last {q.data.visitor_weeks} weeks, who came to no service
        that day.
      </p>
      <ChoiceChips
        label="Show"
        options={ABSENCE_FILTERS.map((f) => ({ key: f.value, label: f.label }))}
        value={filter}
        onChange={setFilter}
        counts={counts}
      />
      {shown.length === 0 ? (
        <p className="text-muted-foreground text-lg">
          {all.length === 0 ? "Nobody was missing." : "Nobody in this filter."}
        </p>
      ) : (
        <ul aria-label="Absent" className="flex flex-col gap-3">
          {shown.map((p) => (
            <AbsentRow key={p.id} person={p} serviceId={serviceId} />
          ))}
        </ul>
      )}
    </div>
  );
}
