"use client";

import { AlertTriangle, Check } from "lucide-react";

import { CategoryBadge } from "@/components/members/member-bits";
import type { ImportDecision, ImportRowView, RowPatch } from "@/lib/api/types";
import { confidenceTone, leadIssue, rowTone } from "@/lib/imports";
import { formatPhone } from "@/lib/phone";
import { cn } from "@/lib/utils";

export type PatchRow = (row: ImportRowView, patch: RowPatch) => void;

const input =
  "min-h-12 w-full min-w-0 rounded-xl border-2 border-border bg-surface px-3 text-base text-foreground focus-visible:border-primary aria-invalid:border-error aria-invalid:bg-error-soft/40 disabled:opacity-70";

/** Text field that saves on blur (or Enter) when the value changed. */
function EditText({
  label,
  value,
  invalid,
  disabled,
  placeholder,
  onSave,
  className,
}: {
  label: string;
  value: string | null;
  invalid?: boolean;
  disabled?: boolean;
  placeholder?: string;
  onSave: (v: string) => void;
  className?: string;
}) {
  return (
    <input
      key={value ?? ""}
      aria-label={label}
      aria-invalid={invalid || undefined}
      defaultValue={value ?? ""}
      placeholder={placeholder}
      disabled={disabled}
      className={cn(input, className)}
      onBlur={(e) => {
        const v = e.target.value.trim();
        if (v !== (value ?? "")) onSave(v);
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") e.currentTarget.blur();
      }}
    />
  );
}

function Segmented<T extends string>({
  label,
  options,
  value,
  invalid,
  disabled,
  onChange,
}: {
  label: string;
  options: [T, string][];
  value: T | null;
  invalid?: boolean;
  disabled?: boolean;
  onChange: (v: T) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={cn("bg-muted flex shrink-0 rounded-xl p-1", invalid && "ring-error ring-2")}
    >
      {options.map(([key, text]) => (
        <button
          key={key}
          type="button"
          role="radio"
          aria-checked={value === key}
          disabled={disabled}
          onClick={() => value !== key && onChange(key)}
          className={cn(
            "min-h-11 min-w-12 rounded-lg px-3 text-base font-bold",
            value === key ? "bg-primary text-primary-foreground" : "text-muted-foreground",
          )}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

function Confidence({ value }: { value: number | null }) {
  const tone = confidenceTone(value);
  if (tone === null) return null;
  return (
    <span
      title="How sure the reading is"
      className={cn(
        "text-base font-bold tabular-nums",
        tone === "good" && "text-success",
        tone === "fair" && "text-warning",
        tone === "poor" && "text-error",
      )}
    >
      {value}%
    </span>
  );
}

function DecisionControl({
  row,
  disabled,
  compact,
  onChange,
}: {
  row: ImportRowView;
  disabled?: boolean;
  compact?: boolean;
  onChange: (d: ImportDecision) => void;
}) {
  if (row.duplicate) {
    return (
      <select
        aria-label={`What to do with ${row.full_name ?? "this row"}`}
        value={row.decision}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value as ImportDecision)}
        className={cn(input, "w-auto appearance-auto font-bold")}
      >
        <option value="skip">{compact ? "Skip" : "Skip (already listed)"}</option>
        <option value="import">{compact ? "Add new" : "Add as a new person"}</option>
        {row.duplicate.member && (
          <option value="merge">
            {compact ? "Fill in existing" : "Fill in the existing member"}
          </option>
        )}
      </select>
    );
  }
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={() => onChange(row.decision === "skip" ? "import" : "skip")}
      className="text-muted-foreground hover:text-foreground min-h-12 px-2 text-base font-bold underline-offset-4 hover:underline"
    >
      {row.decision === "skip"
        ? compact
          ? "Include"
          : "Include this row"
        : compact
          ? "Skip"
          : "Skip this row"}
    </button>
  );
}

function hasIssue(row: ImportRowView, ...codes: string[]): boolean {
  return row.issues.some((i) => codes.includes(i.code));
}

function needsConfirm(row: ImportRowView): boolean {
  return !row.confirmed && row.issues.some((i) => i.level === "warning");
}

const GENDERS: ["male" | "female", string][] = [
  ["male", "M"],
  ["female", "F"],
];
const AGES: ["adult" | "child", string][] = [
  ["adult", "Adult"],
  ["child", "Child"],
];

/** Mobile review card (v2 Mobile · Import Review). */
export function RowCard({
  row,
  editable,
  onPatch,
}: {
  row: ImportRowView;
  editable: boolean;
  onPatch: PatchRow;
}) {
  const tone = rowTone(row);
  const lead = leadIssue(row);
  const others = row.issues.filter((i) => i !== lead);
  const skipped = row.decision === "skip";
  const name = row.full_name ?? "Unnamed row";
  return (
    <li
      aria-label={name}
      className={cn(
        "bg-surface flex flex-col gap-3 rounded-2xl border-2 p-4",
        tone === "error" && "border-error/50",
        tone === "warning" && "border-warning/60",
        tone === "none" && "border-border",
        skipped && "opacity-75",
      )}
    >
      {lead && tone !== "none" && (
        <p
          className={cn(
            "flex items-start gap-2 rounded-xl px-3 py-2 text-base font-bold",
            tone === "error" ? "bg-error-soft text-error" : "bg-warning-soft text-warning",
          )}
        >
          <AlertTriangle className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
          {lead.message}
        </p>
      )}
      {others.length > 0 && (
        <ul className="text-muted-foreground -mt-1 text-sm">
          {others.map((i) => (
            <li key={i.code}>{i.message}</li>
          ))}
        </ul>
      )}
      <div className="flex items-center gap-2">
        <EditText
          label="Full name"
          value={row.full_name}
          invalid={hasIssue(row, "name_missing")}
          disabled={!editable}
          onSave={(v) => onPatch(row, { full_name: v || null })}
          className="text-lg font-bold"
        />
        <CategoryBadge category={row.category} />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <EditText
          label="Phone"
          value={row.phone ? formatPhone(row.phone) : row.phone_raw}
          invalid={hasIssue(row, "phone_unreadable")}
          disabled={!editable}
          placeholder="Phone"
          onSave={(v) => onPatch(row, { phone: v || null })}
        />
        <EditText
          label="Location"
          value={row.location}
          disabled={!editable}
          placeholder="Location"
          onSave={(v) => onPatch(row, { location: v || null })}
        />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Gender"
          options={GENDERS}
          value={row.gender}
          invalid={hasIssue(row, "gender_missing", "gender_unknown")}
          disabled={!editable}
          onChange={(gender) => onPatch(row, { gender })}
        />
        <Segmented
          label="Age group"
          options={AGES}
          value={row.age_group}
          invalid={hasIssue(row, "age_group_missing")}
          disabled={!editable}
          onChange={(age_group) => onPatch(row, { age_group })}
        />
        <span className="ml-auto">
          <Confidence value={row.confidence} />
        </span>
      </div>
      {editable && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          {needsConfirm(row) && !skipped ? (
            <button
              type="button"
              onClick={() => onPatch(row, { confirm: true })}
              className="bg-success-soft text-success border-success/40 flex min-h-12 items-center gap-2 rounded-xl border-2 px-4 text-base font-bold"
            >
              <Check className="size-5" aria-hidden="true" /> Looks right
            </button>
          ) : (
            <span />
          )}
          <DecisionControl row={row} onChange={(decision) => onPatch(row, { decision })} />
        </div>
      )}
      {(row.section_heading || row.page) && (
        <p className="text-muted-foreground text-sm">
          {[row.page ? `Page ${row.page}` : `Row ${row.row_no}`, row.section_heading]
            .filter(Boolean)
            .join(" · ")}
        </p>
      )}
    </li>
  );
}

/** Desktop review table (v2 Desktop · Import Review); every cell is editable. */
export function RowTable({
  rows,
  editable,
  onPatch,
}: {
  rows: ImportRowView[];
  editable: boolean;
  onPatch: PatchRow;
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[1000px] border-collapse text-left text-base">
        <thead className="bg-muted/60 text-muted-foreground">
          <tr>
            {["Name", "Phone", "Location", "Gender", "Age group", "Category", "Confidence", ""].map(
              (h) => (
                <th key={h} scope="col" className="px-3 py-3 font-bold">
                  {h}
                </th>
              ),
            )}
          </tr>
        </thead>
        {rows.map((row) => {
          const tone = rowTone(row);
          const lead = leadIssue(row);
          const issueText = lead && tone !== "none" ? lead.message : null;
          return (
            <tbody key={row.id} aria-label={row.full_name ?? "Unnamed row"}>
              {issueText && (
                <tr
                  className={cn(
                    "border-border border-t",
                    tone === "error" && "bg-error-soft/40 text-error",
                    tone === "warning" && "bg-warning-soft/50 text-warning",
                  )}
                >
                  <td colSpan={8} className="px-3 pt-2 text-base font-bold">
                    <AlertTriangle
                      className="mr-2 inline size-5 align-text-bottom"
                      aria-hidden="true"
                    />
                    {issueText}
                  </td>
                </tr>
              )}
              <tr
                className={cn(
                  "align-middle",
                  !issueText && "border-border border-t",
                  tone === "error" && "bg-error-soft/40",
                  tone === "warning" && "bg-warning-soft/50",
                  row.decision === "skip" && "opacity-75",
                )}
              >
                <td className="px-2 py-2">
                  <EditText
                    label="Full name"
                    value={row.full_name}
                    invalid={hasIssue(row, "name_missing")}
                    disabled={!editable}
                    onSave={(v) => onPatch(row, { full_name: v || null })}
                    className="min-w-44 font-bold"
                  />
                </td>
                <td className="px-2 py-2">
                  <EditText
                    label="Phone"
                    value={row.phone ? formatPhone(row.phone) : row.phone_raw}
                    invalid={hasIssue(row, "phone_unreadable")}
                    disabled={!editable}
                    className="min-w-32"
                    onSave={(v) => onPatch(row, { phone: v || null })}
                  />
                </td>
                <td className="px-2 py-2">
                  <EditText
                    label="Location"
                    value={row.location}
                    disabled={!editable}
                    className="min-w-28"
                    onSave={(v) => onPatch(row, { location: v || null })}
                  />
                </td>
                <td className="px-2 py-2">
                  <Segmented
                    label="Gender"
                    options={GENDERS}
                    value={row.gender}
                    invalid={hasIssue(row, "gender_missing", "gender_unknown")}
                    disabled={!editable}
                    onChange={(gender) => onPatch(row, { gender })}
                  />
                </td>
                <td className="px-2 py-2">
                  <Segmented
                    label="Age group"
                    options={AGES}
                    value={row.age_group}
                    invalid={hasIssue(row, "age_group_missing")}
                    disabled={!editable}
                    onChange={(age_group) => onPatch(row, { age_group })}
                  />
                </td>
                <td className="px-2 py-2">
                  <CategoryBadge category={row.category} />
                </td>
                <td className="px-2 py-2">
                  <Confidence value={row.confidence} />
                </td>
                <td className="px-2 py-2">
                  {editable && (
                    <div className="flex items-center gap-1">
                      {needsConfirm(row) && row.decision !== "skip" && (
                        <button
                          type="button"
                          aria-label={`Looks right: ${row.full_name ?? "row"}`}
                          onClick={() => onPatch(row, { confirm: true })}
                          className="text-success hover:bg-success-soft flex size-12 items-center justify-center rounded-xl"
                        >
                          <Check className="size-6" aria-hidden="true" />
                        </button>
                      )}
                      <DecisionControl
                        compact
                        row={row}
                        onChange={(decision) => onPatch(row, { decision })}
                      />
                    </div>
                  )}
                </td>
              </tr>
            </tbody>
          );
        })}
      </table>
    </div>
  );
}
