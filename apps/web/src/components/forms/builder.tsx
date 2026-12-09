"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, CircleCheck, GripVertical, Trash2 } from "lucide-react";
import { useState } from "react";

import { Field, FormError, Notice, SelectInput, Switch, TextInput } from "@/components/church/form";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import {
  FIELD_TYPES,
  LINKS,
  TYPE_LABEL,
  draftKey,
  fieldSummary,
  linksFor,
  move,
  newDraft,
} from "@/lib/forms/format";
import { formKeys } from "@/lib/forms/queries";
import type { DraftField, FieldType, FormDetail, MapsTo } from "@/lib/forms/types";
import { cn } from "@/lib/utils";

const FIXED_CHOICES: Partial<Record<MapsTo, string>> = {
  gender: "Male, Female",
  department: "The church's departments",
};

function toDraft(f: FormDetail["fields"][number]): DraftField {
  return { ...f, key: draftKey() };
}

function FieldEditor({
  f,
  kind,
  taken,
  onChange,
  onDone,
}: {
  f: DraftField;
  kind: FormDetail["kind"];
  taken: Set<MapsTo>;
  onChange: (f: DraftField) => void;
  onDone: () => void;
}) {
  const locked = !!f.has_answers;
  const links = linksFor(kind).filter((l) => l.key === f.maps_to || !taken.has(l.key));
  const fixed = f.maps_to ? FIXED_CHOICES[f.maps_to] : undefined;
  const phoneLocked = kind === "contact_update" && f.maps_to === "phone";
  return (
    <div className="flex flex-col gap-4 pt-2">
      <Field label="Question">
        {(p) => (
          <TextInput
            {...p}
            value={f.label}
            maxLength={200}
            onChange={(e) => onChange({ ...f, label: e.target.value })}
          />
        )}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Type" hint={locked ? "Answered: can't change" : undefined}>
          {(p) => (
            <SelectInput
              {...p}
              value={f.type}
              disabled={locked || !!f.maps_to}
              onChange={(e) =>
                onChange({
                  ...f,
                  type: e.target.value as FieldType,
                  options: e.target.value === "choice" ? ["Option 1", "Option 2"] : [],
                })
              }
            >
              {FIELD_TYPES.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.label}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
        <Field label="Fills in">
          {(p) => (
            <SelectInput
              {...p}
              value={f.maps_to ?? ""}
              disabled={locked}
              onChange={(e) => {
                const key = (e.target.value || null) as MapsTo | null;
                const link = LINKS.find((l) => l.key === key);
                onChange({
                  ...f,
                  maps_to: key,
                  type: link ? link.type : f.type,
                  options: link ? [] : f.options,
                  required: key === "phone" && kind === "contact_update" ? true : f.required,
                });
              }}
            >
              <option value="">Nothing (just an answer)</option>
              {links.map((l) => (
                <option key={l.key} value={l.key}>
                  {l.label}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
      </div>
      {f.type === "choice" &&
        (fixed ? (
          <p className="text-muted-foreground text-base">Choices: {fixed}.</p>
        ) : (
          <Field label="Choices (one per line)">
            {(p) => (
              <textarea
                {...p}
                rows={4}
                value={f.options.join("\n")}
                onChange={(e) => onChange({ ...f, options: e.target.value.split("\n") })}
                className="border-border bg-surface focus-visible:border-primary min-h-24 w-full rounded-xl border-2 px-4 py-3 text-base outline-none"
              />
            )}
          </Field>
        ))}
      <div className="flex items-center justify-between gap-3">
        <span className="text-foreground text-base font-bold">Required</span>
        <Switch
          label="Required"
          checked={f.required}
          disabled={phoneLocked}
          onChange={(v) => onChange({ ...f, required: v })}
        />
      </div>
      <Button
        type="button"
        variant="outline"
        size="lg"
        className="min-h-12 self-start px-5 text-base font-bold"
        onClick={onDone}
      >
        Done
      </Button>
    </div>
  );
}

/** Builder tab (mockup): questions with Required / Optional, order, add a field. */
export function Builder({ form }: { form: FormDetail }) {
  const qc = useQueryClient();
  const [fields, setFields] = useState<DraftField[]>(() => form.fields.map(toDraft));
  const [editing, setEditing] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const taken = new Set(fields.map((f) => f.maps_to).filter(Boolean) as MapsTo[]);
  const linked = fields.some((f) => f.maps_to && f.maps_to !== "consent");

  const change = (next: DraftField[]) => {
    setFields(next);
    setDirty(true);
    setSaved(false);
  };
  const save = useMutation({
    mutationFn: () =>
      api<FormDetail>(`/api/v1/forms/${form.id}`, {
        method: "PATCH",
        json: {
          fields: fields
            .filter((f) => !f.system)
            .map((f) => ({
              id: f.id,
              label: f.label,
              type: f.type,
              options: f.options.map((o) => o.trim()).filter(Boolean),
              required: f.required,
              maps_to: f.maps_to,
            })),
        },
      }),
    onSuccess: (d) => {
      qc.setQueryData(formKeys.one(form.id), d);
      void qc.invalidateQueries({ queryKey: formKeys.list });
      setFields(d.fields.map(toDraft));
      setDirty(false);
      setSaved(true);
      setEditing(null);
    },
    onError: (e) => {
      if (e instanceof ApiError) {
        const first = Object.values(e.fields)[0];
        setError(first ? `${e.message} ${first}` : e.message);
      } else setError("Could not save. Please try again.");
    },
  });

  return (
    <div className="flex flex-col gap-4">
      <ul className="flex flex-col gap-3" aria-label="Questions">
        {fields.map((f, i) => (
          <li
            key={f.key}
            className="border-border bg-surface flex flex-col rounded-2xl border px-4 py-3"
          >
            <button
              type="button"
              aria-label={f.system ? undefined : `Edit ${f.label}`}
              aria-expanded={f.system ? undefined : editing === f.key}
              disabled={f.system}
              onClick={() => setEditing(editing === f.key ? null : f.key)}
              className="flex min-h-14 w-full items-center gap-2 text-left disabled:cursor-default"
            >
              <GripVertical className="text-muted-foreground size-5 shrink-0" aria-hidden="true" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="text-foreground text-lg font-bold">{f.label || "Untitled"}</span>
                <span className="text-muted-foreground text-base">{fieldSummary(f)}</span>
              </span>
              <span
                className={cn(
                  "shrink-0 text-base font-bold",
                  f.required ? "text-primary" : "text-muted-foreground",
                )}
              >
                {f.required ? "Required" : "Optional"}
              </span>
            </button>
            {f.system && (
              <p className="text-muted-foreground pl-7 text-base">
                Always asked on contact forms, so consent is recorded.
              </p>
            )}
            {editing === f.key && !f.system && (
              <div className="border-border mt-2 flex flex-wrap items-center gap-1 border-t pt-2">
                <button
                  type="button"
                  aria-label={`Move ${f.label} up`}
                  disabled={i === 0}
                  onClick={() => change(move(fields, i, -1))}
                  className="text-primary flex size-12 items-center justify-center rounded-full disabled:opacity-30"
                >
                  <ArrowUp className="size-5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  aria-label={`Move ${f.label} down`}
                  disabled={i >= fields.length - 1 || !!fields[i + 1]?.system}
                  onClick={() => change(move(fields, i, 1))}
                  className="text-primary flex size-12 items-center justify-center rounded-full disabled:opacity-30"
                >
                  <ArrowDown className="size-5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  aria-label={`Remove ${f.label}`}
                  onClick={() => {
                    change(fields.filter((x) => x.key !== f.key));
                    setEditing(null);
                  }}
                  className="text-error ml-auto flex min-h-12 items-center gap-1 rounded-full px-3 text-base font-bold"
                >
                  <Trash2 className="size-4" aria-hidden="true" />
                  Remove
                </button>
              </div>
            )}
            {editing === f.key && !f.system && (
              <FieldEditor
                f={f}
                kind={form.kind}
                taken={taken}
                onChange={(n) => change(fields.map((x) => (x.key === f.key ? n : x)))}
                onDone={() => setEditing(null)}
              />
            )}
          </li>
        ))}
      </ul>

      <div className="flex flex-col gap-2">
        <p className="text-muted-foreground text-base font-bold">Add a field</p>
        <div className="flex flex-wrap gap-2">
          {FIELD_TYPES.map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => {
                const d = newDraft(t.key);
                const at = fields.findIndex((f) => f.system);
                change(at < 0 ? [...fields, d] : [...fields.slice(0, at), d, ...fields.slice(at)]);
                setEditing(d.key);
              }}
              className="border-primary/60 text-primary min-h-12 rounded-full border-2 border-dashed px-5 text-base font-bold"
            >
              + {TYPE_LABEL[t.key]}
            </button>
          ))}
        </div>
      </div>

      {form.kind === "contact_update" && linked && (
        <div className="bg-primary-soft text-primary flex gap-3 rounded-2xl p-4 text-base">
          <CircleCheck className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
          <p>
            <strong>Linked to member records.</strong> Answers are matched by phone number and
            update the member’s details after review.
          </p>
        </div>
      )}
      {fields.some((f) => f.has_answers) && (
        <Notice>
          Removing a question people have answered hides it from the form; their answers are kept.
        </Notice>
      )}
      <FormError message={error} />
      {saved && !dirty && (
        <Notice tone="success">Saved. The public form shows these questions now.</Notice>
      )}
      {dirty && (
        <Button
          size="lg"
          className="min-h-14 rounded-2xl text-lg font-bold"
          disabled={save.isPending}
          onClick={() => {
            setError(null);
            save.mutate();
          }}
        >
          Save questions
        </Button>
      )}
    </div>
  );
}
