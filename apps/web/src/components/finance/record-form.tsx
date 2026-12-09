"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useState } from "react";

import { Field, FormError, Notice, SelectInput, TextInput } from "@/components/church/form";
import { ChoiceChips } from "@/components/followups/chips";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { TYPES, formatAmountInput, kes, nairobiToday, parseAmount } from "@/lib/finance/format";
import { fk, useFinanceOptions, useGiverSearch } from "@/lib/finance/queries";
import type { Collection, CollectionType, Method } from "@/lib/finance/types";
import { cn } from "@/lib/utils";

const METHODS: { key: Method; label: string }[] = [
  { key: "cash", label: "Cash" },
  { key: "mpesa", label: "M-Pesa" },
];

function GiverPicker({
  value,
  onChange,
}: {
  value: { id: string; name: string } | null;
  onChange: (v: { id: string; name: string } | null) => void;
}) {
  const [q, setQ] = useState("");
  const found = useGiverSearch(q, !value);
  if (value)
    return (
      <div className="border-border bg-primary-soft text-primary flex min-h-12 items-center justify-between gap-2 rounded-xl border-2 px-4">
        <span className="text-base font-bold">{value.name}</span>
        <button
          type="button"
          aria-label={`Remove ${value.name}`}
          onClick={() => onChange(null)}
          className="flex size-10 items-center justify-center"
        >
          <X className="size-5" aria-hidden="true" />
        </button>
      </div>
    );
  return (
    <div className="flex flex-col gap-1">
      <TextInput
        aria-label="Member (for named tithes)"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Search member or leave blank for envelope"
        autoComplete="off"
      />
      {q.trim().length >= 2 && found.data && (
        <ul
          aria-label="Matching members"
          className="border-border bg-surface flex flex-col rounded-xl border-2"
        >
          {found.data.items.length === 0 ? (
            <li className="text-muted-foreground px-4 py-3 text-base">Nobody by that name.</li>
          ) : (
            found.data.items.map((m) => (
              <li key={m.id}>
                <button
                  type="button"
                  onClick={() => {
                    onChange(m);
                    setQ("");
                  }}
                  className="hover:bg-primary-soft min-h-12 w-full px-4 text-left text-base"
                >
                  {m.name}
                </button>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

/** Record a collection (mockup), or the counter's edit of a pending one (R-44). */
export function RecordForm({ initial, onDone }: { initial?: Collection; onDone?: () => void }) {
  const qc = useQueryClient();
  const [date, setDate] = useState(initial?.date ?? nairobiToday());
  const options = useFinanceOptions(date);
  const [serviceId, setServiceId] = useState<string | null>(initial?.service_id ?? null);
  const [type, setType] = useState<CollectionType>(initial?.type ?? "tithe");
  const [text, setText] = useState(
    initial ? formatAmountInput(String(initial.amount_cents / 100)) : "",
  );
  const [method, setMethod] = useState<Method>(initial?.method ?? "cash");
  const [ref, setRef] = useState(initial?.mpesa_ref ?? "");
  const [giver, setGiver] = useState<{ id: string; name: string } | null>(
    initial?.member_id && initial.member_name
      ? { id: initial.member_id, name: initial.member_name }
      : null,
  );
  const [verifier, setVerifier] = useState(initial?.verified_by.id ?? "");
  const [note, setNote] = useState(initial?.note ?? "");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  const services = options.data?.services ?? [];
  const service = serviceId ?? (services.length === 1 ? services[0]!.id : null);
  const verifiers = options.data?.verifiers ?? [];

  const save = useMutation({
    mutationFn: () => {
      const body = {
        date,
        service_id: service,
        type,
        amount_cents: parseAmount(text),
        method,
        mpesa_ref: method === "mpesa" ? ref.trim() : null,
        member_id: giver?.id ?? null,
        verifier_id: verifier,
        note: note.trim() || null,
      };
      return initial
        ? api<Collection>(`/api/v1/collections/${initial.id}`, { method: "PATCH", json: body })
        : api<Collection>("/api/v1/collections", { method: "POST", json: body });
    },
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: fk.all });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
      if (initial) return onDone?.();
      setSaved(
        `${c.type_label} of ${kes(c.amount_cents)} saved. ${c.verified_by.name ?? "The verifier"} has been asked to verify it.`,
      );
      setText("");
      setRef("");
      setGiver(null);
      setNote("");
    },
    onError: (e) =>
      setError(e instanceof ApiError ? e.message : "Could not save. Please try again."),
  });
  const err = save.error instanceof ApiError ? save.error : null;

  return (
    <form
      aria-label={initial ? "Edit collection" : "Record a collection"}
      className="flex flex-col gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        setSaved(null);
        if (!parseAmount(text)) return setError("Enter the amount in shillings.");
        if (method === "mpesa" && !ref.trim()) return setError("Enter the M-Pesa reference.");
        if (!verifier) return setError("Choose who verifies it.");
        save.mutate();
      }}
    >
      <div className="grid grid-cols-2 gap-3">
        <Field label="Date" error={err?.fields.date}>
          {(p) => (
            <TextInput
              {...p}
              type="date"
              max={nairobiToday()}
              value={date}
              onChange={(e) => {
                setDate(e.target.value);
                setServiceId(null);
              }}
            />
          )}
        </Field>
        <Field label="Service" error={err?.fields.service_id}>
          {(p) => (
            <SelectInput
              {...p}
              value={service ?? ""}
              onChange={(e) => setServiceId(e.target.value || null)}
            >
              <option value="">
                {services.length ? "Not for a service" : "No service that day"}
              </option>
              {services.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
      </div>

      <div className="flex flex-col gap-2">
        <p className="text-foreground text-base font-bold">Type</p>
        <div role="group" aria-label="Type" className="flex flex-wrap gap-2">
          {TYPES.map((t) => (
            <button
              key={t.key}
              type="button"
              aria-pressed={type === t.key}
              onClick={() => setType(t.key)}
              className={cn(
                "min-h-12 rounded-full border-2 px-5 text-base font-bold",
                type === t.key
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-surface text-primary",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <Field label="Amount (KES)" error={err?.fields.amount_cents}>
        {(p) => (
          <TextInput
            {...p}
            inputMode="decimal"
            value={text}
            placeholder="0"
            onChange={(e) => setText(formatAmountInput(e.target.value))}
            className="border-primary min-h-16 text-3xl font-bold"
          />
        )}
      </Field>

      <div className="flex flex-col gap-2">
        <p className="text-foreground text-base font-bold">Method</p>
        <ChoiceChips label="Method" options={METHODS} value={method} onChange={setMethod} />
      </div>
      {method === "mpesa" && (
        <Field label="M-Pesa reference" error={err?.fields.mpesa_ref}>
          {(p) => (
            <TextInput
              {...p}
              value={ref}
              maxLength={12}
              placeholder="e.g. SLK4H7Q2TX"
              autoCapitalize="characters"
              onChange={(e) => setRef(e.target.value.toUpperCase())}
            />
          )}
        </Field>
      )}

      <div className="flex flex-col gap-2">
        <p className="text-foreground text-base font-bold">Member (for named tithes)</p>
        <GiverPicker value={giver} onChange={setGiver} />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <Field label="Counted by">
          {(p) => <TextInput {...p} value={options.data?.me.name ?? "You"} readOnly />}
        </Field>
        <Field label="Verified by" error={err?.fields.verifier_id}>
          {(p) => (
            <SelectInput {...p} value={verifier} onChange={(e) => setVerifier(e.target.value)}>
              <option value="">Choose…</option>
              {verifiers.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
      </div>
      {options.data && verifiers.length === 0 && (
        <Notice tone="warning">
          Nobody else can verify collections yet. Ask the Bishop to give someone the Treasurer role.
        </Notice>
      )}
      <p className="text-muted-foreground -mt-3 text-base">
        The verifier gets a notification and must confirm the amount. They must be a different
        person.
      </p>
      <Field label="Note (optional)">
        {(p) => (
          <TextInput
            {...p}
            value={note}
            maxLength={300}
            onChange={(e) => setNote(e.target.value)}
          />
        )}
      </Field>

      <FormError message={error} />
      {saved && <Notice tone="success">{saved}</Notice>}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="lg"
          disabled={save.isPending}
          className="min-h-14 flex-1 rounded-2xl text-lg font-bold"
        >
          {initial ? "Save changes" : "Save & send for verification"}
        </Button>
        {initial && (
          <Button
            type="button"
            variant="ghost"
            size="lg"
            className="min-h-14 px-5 text-base"
            onClick={onDone}
          >
            Cancel
          </Button>
        )}
      </div>
    </form>
  );
}
