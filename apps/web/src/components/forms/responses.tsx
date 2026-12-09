"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Field, FormError, Notice, SelectInput, TextInput } from "@/components/church/form";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { StatusBadge } from "@/components/church/status-badge";
import { ChoiceChips } from "@/components/followups/chips";
import { Button } from "@/components/ui/button";
import { ApiError, api, apiDownload } from "@/lib/api/client";
import { MATCH, REVIEW, answerText, changeText } from "@/lib/forms/format";
import { formKeys, useResponse, useResponses } from "@/lib/forms/queries";
import type { FormDetail, FormResponse } from "@/lib/forms/types";
import { when } from "@/lib/messages/format";

const FILTERS = [
  { key: "pending", label: "To review" },
  { key: "all", label: "All" },
] as const;

function who(r: FormResponse): string {
  return r.member?.full_name ?? r.suggested.full_name ?? r.answers[0]?.value ?? "Someone";
}

type Duplicate = { id: string; full_name: string; location: string | null };

type Added = { id: string; full_name: string };

function AddMember({ r, onAdded }: { r: FormResponse; onAdded: (m: Added) => void }) {
  const [name, setName] = useState(r.suggested.full_name ?? "");
  const [gender, setGender] = useState<"male" | "female" | "">(
    r.suggested.gender === "Male" ? "male" : r.suggested.gender === "Female" ? "female" : "",
  );
  const [age, setAge] = useState<"adult" | "child">("adult");
  const [status, setStatus] = useState<"visitor" | "member">("visitor");
  const [dups, setDups] = useState<Duplicate[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const add = useMutation({
    mutationFn: (confirm: boolean) =>
      api<{ member: { id: string; full_name: string } }>(`/api/v1/form-responses/${r.id}/convert`, {
        method: "POST",
        json: {
          full_name: name.trim(),
          gender: gender || undefined,
          age_group: age,
          status,
          confirm_duplicate: confirm,
        },
      }),
    onSuccess: (out) => onAdded(out.member),
    onError: (e) => {
      if (e instanceof ApiError && e.code === "duplicate_member") {
        setDups((e.details.matches as Duplicate[] | undefined) ?? []);
        return;
      }
      setError(e instanceof ApiError ? e.message : "Could not add them. Please try again.");
    },
  });
  return (
    <div className="border-border flex flex-col gap-4 rounded-xl border-2 border-dashed p-4">
      <p className="text-foreground text-lg font-bold">Add as a new member</p>
      <Field label="Full name">
        {(p) => <TextInput {...p} value={name} onChange={(e) => setName(e.target.value)} />}
      </Field>
      <Field label="Gender">
        {(p) => (
          <SelectInput
            {...p}
            value={gender}
            onChange={(e) => setGender(e.target.value as "male" | "female" | "")}
          >
            <option value="">Choose…</option>
            <option value="male">Male</option>
            <option value="female">Female</option>
          </SelectInput>
        )}
      </Field>
      <ChoiceChips
        label="Adult or child"
        options={[
          { key: "adult", label: "Adult" },
          { key: "child", label: "Child" },
        ]}
        value={age}
        onChange={setAge}
      />
      <ChoiceChips
        label="Add as"
        options={[
          { key: "visitor", label: "Visitor" },
          { key: "member", label: "Member" },
        ]}
        value={status}
        onChange={setStatus}
      />
      {dups && (
        <Notice tone="warning">
          Someone with this name is already on the list:{" "}
          {dups.map((d) => d.full_name + (d.location ? ` (${d.location})` : "")).join(", ")}. If
          this is a different person, add them anyway.
        </Notice>
      )}
      <FormError message={error} />
      <Button
        size="lg"
        className="min-h-12 self-start px-5 text-base font-bold"
        disabled={add.isPending || name.trim().length < 2 || !gender}
        onClick={() => {
          setError(null);
          add.mutate(!!dups);
        }}
      >
        {dups ? "Add anyway" : "Add to members"}
      </Button>
    </div>
  );
}

function Review({
  r0,
  form,
  onAdded,
}: {
  r0: FormResponse;
  form: FormDetail;
  onAdded: (m: Added) => void;
}) {
  const qc = useQueryClient();
  const [chosen, setChosen] = useState<string | null>(null);
  const detail = useResponse(r0.id, chosen, r0.match_status === "several" && !!chosen);
  const r = chosen && detail.data ? detail.data : r0;
  const changes = r.changes ?? [];
  const [off, setOff] = useState<Set<string>>(new Set());
  const [note, setNote] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: formKeys.all });
  };
  const fail = (e: unknown) =>
    setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
  const approve = useMutation({
    mutationFn: () =>
      api(`/api/v1/form-responses/${r.id}/approve`, {
        method: "POST",
        json: {
          apply: changes.map((c) => c.key).filter((k) => !off.has(k)),
          member_id: chosen ?? undefined,
        },
      }),
    onSuccess: refresh,
    onError: fail,
  });
  const reject = useMutation({
    mutationFn: () =>
      api(`/api/v1/form-responses/${r.id}/reject`, {
        method: "POST",
        json: { note: note.trim() || null },
      }),
    onSuccess: refresh,
    onError: fail,
  });
  const ticked = changes.filter((c) => !off.has(c.key)).length;
  const contact = form.kind === "contact_update";

  return (
    <div className="flex flex-col gap-4 pt-2">
      {contact && r0.match_status === "several" && (
        <Field label="This phone is shared. Who answered?">
          {(p) => (
            <SelectInput
              {...p}
              value={chosen ?? ""}
              onChange={(e) => setChosen(e.target.value || null)}
            >
              <option value="">Choose…</option>
              {r0.candidates.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.full_name}
                  {c.location ? ` · ${c.location}` : ""}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
      )}
      {contact && r.changes && (
        <fieldset className="flex flex-col gap-2">
          <legend className="text-foreground pb-2 text-lg font-bold">
            Changes for {r.member?.full_name}
          </legend>
          {changes.length === 0 ? (
            <p className="text-muted-foreground text-base">
              Nothing new: their details already match.
            </p>
          ) : (
            changes.map((c) => (
              <label
                key={c.key}
                className="border-border flex min-h-12 cursor-pointer items-center gap-3 rounded-xl border px-4 py-2"
              >
                <input
                  type="checkbox"
                  className="accent-primary size-6 shrink-0"
                  checked={!off.has(c.key)}
                  onChange={(e) => {
                    const next = new Set(off);
                    if (e.target.checked) next.delete(c.key);
                    else next.add(c.key);
                    setOff(next);
                  }}
                />
                <span className="flex flex-col">
                  <span className="text-muted-foreground text-sm font-bold">{c.label}</span>
                  <span className="text-foreground text-base">{changeText(c)}</span>
                </span>
              </label>
            ))
          )}
        </fieldset>
      )}
      {rejecting && (
        <TextInput
          aria-label="Why reject it? (optional)"
          placeholder="Why reject it? (optional)"
          value={note}
          maxLength={300}
          onChange={(e) => setNote(e.target.value)}
        />
      )}
      <FormError message={error} />
      <div className="flex flex-wrap gap-2">
        {r.can.approve && !rejecting && (contact ? !!r.changes : true) && (
          <Button
            size="lg"
            className="min-h-12 px-5 text-base font-bold"
            disabled={approve.isPending}
            onClick={() => {
              setError(null);
              approve.mutate();
            }}
          >
            {!contact
              ? "Mark reviewed"
              : ticked === 0
                ? "Approve, change nothing"
                : `Approve ${ticked} ${ticked === 1 ? "change" : "changes"}`}
          </Button>
        )}
        {r.can.reject && contact && (
          <Button
            variant={rejecting ? "destructive" : "ghost"}
            size="lg"
            className={
              rejecting
                ? "min-h-12 px-5 text-base font-bold"
                : "text-error min-h-12 px-5 text-base font-bold"
            }
            disabled={reject.isPending}
            onClick={() => {
              setError(null);
              if (rejecting) reject.mutate();
              else setRejecting(true);
            }}
          >
            Reject
          </Button>
        )}
        {rejecting && (
          <Button
            variant="ghost"
            size="lg"
            className="min-h-12 px-5 text-base"
            onClick={() => setRejecting(false)}
          >
            Cancel
          </Button>
        )}
      </div>
      {r.can.convert && !rejecting && (
        <AddMember
          r={r}
          onAdded={(m) => {
            onAdded(m);
            refresh();
          }}
        />
      )}
    </div>
  );
}

function ResponseCard({
  r,
  form,
  onAdded,
}: {
  r: FormResponse;
  form: FormDetail;
  onAdded: (m: Added) => void;
}) {
  const [open, setOpen] = useState(false);
  const review = REVIEW[r.review_status];
  const match = MATCH[r.match_status];
  const pending = r.review_status === "pending";
  return (
    <li className="border-border bg-surface flex flex-col gap-3 rounded-2xl border p-5 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <span className="flex flex-col">
          <span className="text-foreground text-lg font-bold">{who(r)}</span>
          <span className="text-muted-foreground text-base">{when(r.submitted_at)}</span>
        </span>
        <span className="flex flex-col items-end gap-1">
          <StatusBadge tone={review.tone}>{review.label}</StatusBadge>
          {pending && <StatusBadge tone={match.tone}>{match.label}</StatusBadge>}
        </span>
      </div>
      <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-base sm:grid-cols-2">
        {r.answers.map((a) => (
          <div key={a.field_id} className="flex min-w-0 flex-col">
            <dt className="text-muted-foreground text-sm">
              {a.label}
              {a.removed ? " (removed)" : ""}
            </dt>
            <dd className="text-foreground font-bold break-words">{answerText(a.type, a.value)}</dd>
          </div>
        ))}
      </dl>
      {r.member && !pending && (
        <p className="text-muted-foreground text-base">
          {REVIEW[r.review_status].label}
          {r.reviewed_by ? ` by ${r.reviewed_by}` : ""} ·{" "}
          <Link href={`/members/${r.member.id}`} className="text-primary font-bold hover:underline">
            {r.member.full_name}
          </Link>
          {r.applied?.changes?.length
            ? ` · ${r.applied.changes.map((c) => `${c.label}: ${changeText(c)}`).join("; ")}`
            : ""}
        </p>
      )}
      {!pending && r.review_note && (
        <p className="text-muted-foreground text-base">“{r.review_note}”</p>
      )}
      {pending && (r.can.approve || r.can.reject || r.can.convert) && (
        <>
          <Button
            variant={open ? "ghost" : "outline"}
            size="lg"
            aria-expanded={open}
            className="min-h-12 self-start px-5 text-base font-bold"
            onClick={() => setOpen(!open)}
          >
            {open ? "Close review" : "Review"}
          </Button>
          {open && <Review r0={r} form={form} onAdded={onAdded} />}
        </>
      )}
    </li>
  );
}

/** Responses tab: what came in, matched by phone, reviewed before anything changes (AC1). */
export function Responses({ form }: { form: FormDetail }) {
  const [filter, setFilter] = useState<"pending" | "all">(form.pending > 0 ? "pending" : "all");
  const list = useResponses(form.id, filter);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<Added | null>(null);
  return (
    <div className="flex flex-col gap-4">
      {added && (
        <Notice tone="success">
          {added.full_name} is now on the list.{" "}
          <Link href={`/members/${added.id}`} className="font-bold underline">
            Open profile
          </Link>
        </Notice>
      )}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ChoiceChips
          label="Show"
          options={FILTERS}
          value={filter}
          onChange={setFilter}
          counts={{ pending: form.pending, all: form.responses }}
        />
        <Button
          variant="outline"
          size="lg"
          className="min-h-12 px-4 text-base font-bold"
          disabled={busy || form.responses === 0}
          onClick={async () => {
            setBusy(true);
            setError(null);
            try {
              await apiDownload(`/api/v1/forms/${form.id}/responses.xlsx`, "responses.xlsx");
            } catch (e) {
              setError(e instanceof ApiError ? e.message : "The Excel file could not be made.");
            } finally {
              setBusy(false);
            }
          }}
        >
          <FileSpreadsheet className="size-5" aria-hidden="true" />
          Excel
        </Button>
      </div>
      <FormError message={error} />
      {!list.data && <SectionCardSkeleton rows={3} />}
      {list.data && list.data.items.length === 0 && (
        <p className="text-muted-foreground py-6 text-center text-lg">
          {filter === "pending" ? "Nothing waiting for review." : "No answers yet. Share the link."}
        </p>
      )}
      <ul className="flex flex-col gap-3" aria-label="Responses">
        {list.data?.items.map((r) => (
          <ResponseCard key={r.id} r={r} form={form} onAdded={setAdded} />
        ))}
      </ul>
    </div>
  );
}
