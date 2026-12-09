"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Field, FormError, TextInput } from "@/components/church/form";
import { ChoiceChips } from "@/components/followups/chips";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { formKeys } from "@/lib/forms/queries";
import type { FormDetail, FormKind } from "@/lib/forms/types";

const KINDS: { key: FormKind; label: string }[] = [
  { key: "contact_update", label: "Contact update" },
  { key: "general", label: "Other (registration, feedback…)" },
];

export function NewForm({
  onMade,
  onCancel,
}: {
  onMade: (id: string) => void;
  onCancel: () => void;
}) {
  const qc = useQueryClient();
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<FormKind>("general");
  const [closes, setCloses] = useState("");
  const [error, setError] = useState<string | null>(null);
  const make = useMutation({
    mutationFn: () =>
      api<FormDetail>("/api/v1/forms", {
        method: "POST",
        json: { title: title.trim(), kind, closes_on: closes || null },
      }),
    onSuccess: (f) => {
      qc.setQueryData(formKeys.one(f.id), f);
      void qc.invalidateQueries({ queryKey: formKeys.list });
      onMade(f.id);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not make the form."),
  });
  return (
    <form
      aria-label="New form"
      className="border-primary bg-surface flex flex-col gap-4 rounded-2xl border-2 p-5 shadow-sm"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        if (title.trim().length < 2) return setError("Give the form a title.");
        make.mutate();
      }}
    >
      <h2 className="text-foreground text-xl font-bold">New form</h2>
      <Field label="Title">
        {(p) => (
          <TextInput
            {...p}
            value={title}
            maxLength={120}
            placeholder="e.g. Youth camp registration"
            onChange={(e) => setTitle(e.target.value)}
          />
        )}
      </Field>
      <div className="flex flex-col gap-2">
        <p className="text-foreground text-base font-bold">Kind</p>
        <ChoiceChips label="Kind" options={KINDS} value={kind} onChange={setKind} />
        <p className="text-muted-foreground text-base">
          {kind === "contact_update"
            ? "Members update their own details. Nothing changes until you approve it."
            : "Answers are kept and matched to members by phone, but change nothing."}
        </p>
      </div>
      <Field label="Close date (optional)">
        {(p) => (
          <TextInput
            {...p}
            type="date"
            value={closes}
            onChange={(e) => setCloses(e.target.value)}
          />
        )}
      </Field>
      <FormError message={error} />
      <div className="flex gap-2">
        <Button
          type="submit"
          size="lg"
          className="min-h-12 flex-1 text-base font-bold"
          disabled={make.isPending}
        >
          Make form
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="lg"
          className="min-h-12 px-5 text-base"
          onClick={onCancel}
        >
          Cancel
        </Button>
      </div>
    </form>
  );
}
