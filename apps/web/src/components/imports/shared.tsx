"use client";

import { Check } from "lucide-react";

import { Field, SelectInput } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { Restricted } from "@/components/church/restricted";
import type { ImportBatchInfo } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { STATUS_TEXT, canImport, canImportMembers, type Step } from "@/lib/imports";
import { flattenDepartments } from "@/lib/members";
import { useDepartments } from "@/lib/queries";
import { cn } from "@/lib/utils";

/** Members nav + church-wide import permission (UI hint; the API enforces). */
export function RequireImport({ children }: { children: React.ReactNode }) {
  const { me } = useAuth();
  if (!canImport(me)) return <Restricted homeHref={me?.home ?? "/"} />;
  return <RequireNav nav="members">{children}</RequireNav>;
}

export type ImportOptionValues = { status: "member" | "visitor"; department_id: string };

export function defaultOptions(canMembers: boolean): ImportOptionValues {
  return { status: canMembers ? "member" : "visitor", department_id: "" };
}

export function appendOptions(form: FormData, v: ImportOptionValues): void {
  form.append("status", v.status);
  if (v.department_id) form.append("department_id", v.department_id);
}

/** Status for everyone in the batch, and an optional department to add them to. */
export function ImportOptions({
  value,
  onChange,
}: {
  value: ImportOptionValues;
  onChange: (v: ImportOptionValues) => void;
}) {
  const { me } = useAuth();
  const departments = useDepartments();
  const options = flattenDepartments(departments.data?.items ?? []);
  const canMembers = canImportMembers(me);
  return (
    <div className="flex flex-col gap-4">
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1.5 text-base font-bold">Add everyone as</legend>
        <div className="grid grid-cols-2 gap-2">
          {(
            [
              ["member", "Members", "Already part of the church"],
              ["visitor", "Visitors", "New people to follow up"],
            ] as const
          ).map(([key, label, hint]) => (
            <label
              key={key}
              className={cn(
                "flex min-h-16 cursor-pointer flex-col justify-center rounded-xl border-2 px-4 py-2",
                value.status === key
                  ? "border-primary bg-primary-soft"
                  : "border-border bg-surface",
                key === "member" && !canMembers && "cursor-not-allowed opacity-60",
              )}
            >
              <input
                type="radio"
                name="import-status"
                value={key}
                className="sr-only"
                checked={value.status === key}
                disabled={key === "member" && !canMembers}
                onChange={() => onChange({ ...value, status: key })}
              />
              <span className="text-lg font-bold">{label}</span>
              <span className="text-muted-foreground text-sm">{hint}</span>
            </label>
          ))}
        </div>
        {!canMembers && (
          <p className="text-muted-foreground text-sm">
            Only someone who confirms members can add full members.
          </p>
        )}
      </fieldset>
      <Field label="Add them to a department (optional)">
        {(p) => (
          <SelectInput
            {...p}
            value={value.department_id}
            onChange={(e) => onChange({ ...value, department_id: e.target.value })}
          >
            <option value="">No department</option>
            {options.map((d) => (
              <option key={d.id} value={d.id}>
                {d.label}
              </option>
            ))}
          </SelectInput>
        )}
      </Field>
    </div>
  );
}

const STEPS: { key: Step; label: string }[] = [
  { key: "upload", label: "Upload" },
  { key: "read", label: "Read" },
  { key: "review", label: "Review" },
  { key: "save", label: "Save" },
];

/** Upload — Read — Review — Save (v2 mockup). */
export function StepBar({ current }: { current: Step }) {
  const at = STEPS.findIndex((s) => s.key === current);
  return (
    <ol aria-label="Import steps" className="flex items-center gap-2 text-base">
      {STEPS.map((s, i) => {
        const done = i < at || current === "save";
        const active = i === at && current !== "save";
        return (
          <li key={s.key} className="flex min-w-0 flex-1 items-center gap-2 last:flex-none">
            <span
              aria-current={active ? "step" : undefined}
              className={cn(
                "flex shrink-0 items-center gap-1.5 font-bold",
                done ? "text-success" : active ? "text-primary" : "text-muted-foreground",
              )}
            >
              <span
                className={cn(
                  "flex size-7 items-center justify-center rounded-full text-sm",
                  done && "bg-success text-white",
                  active && "bg-primary text-primary-foreground",
                  !done && !active && "bg-muted",
                )}
              >
                {done ? <Check className="size-4" aria-hidden="true" /> : i + 1}
              </span>
              <span className={cn(!active && "max-sm:sr-only")}>{s.label}</span>
            </span>
            {i < STEPS.length - 1 && (
              <span
                aria-hidden="true"
                className={cn("h-0.5 min-w-3 flex-1", i < at ? "bg-success" : "bg-border")}
              />
            )}
          </li>
        );
      })}
    </ol>
  );
}

export function ImportStatusBadge({ status }: { status: ImportBatchInfo["status"] }) {
  const tone = {
    reading: "bg-primary-soft text-primary border-primary/30",
    review: "bg-warning-soft text-warning border-warning/40",
    completed: "bg-success-soft text-success border-success/40",
    undone: "bg-muted text-muted-foreground border-border",
    failed: "bg-error-soft text-error border-error/40",
    cancelled: "bg-muted text-muted-foreground border-border",
  }[status];
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-sm font-bold",
        tone,
      )}
    >
      {STATUS_TEXT[status]}
    </span>
  );
}
