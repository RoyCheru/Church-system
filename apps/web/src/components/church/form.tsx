"use client";

import { useId } from "react";

import { cn } from "@/lib/utils";

const control =
  "min-h-12 w-full rounded-xl border-2 border-border bg-surface px-4 text-base text-foreground placeholder:text-muted-foreground focus-visible:border-primary aria-invalid:border-error";

type FieldProps = {
  label: string;
  error?: string;
  hint?: string;
  children: (props: {
    id: string;
    "aria-invalid"?: boolean;
    "aria-describedby"?: string;
  }) => React.ReactNode;
};

export function Field({ label, error, hint, children }: FieldProps) {
  const id = useId();
  const descId = `${id}-desc`;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="text-foreground text-base font-bold">
        {label}
      </label>
      {children({
        id,
        "aria-invalid": error ? true : undefined,
        "aria-describedby": error || hint ? descId : undefined,
      })}
      {(error || hint) && (
        <p
          id={descId}
          className={cn("text-sm", error ? "text-error font-bold" : "text-muted-foreground")}
        >
          {error ?? hint}
        </p>
      )}
    </div>
  );
}

export function TextInput(props: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cn(control, props.className)} />;
}

export function SelectInput(props: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cn(control, "appearance-auto", props.className)} />;
}

export function FormError({ message }: { message?: string | null }) {
  if (!message) return null;
  return (
    <p
      role="alert"
      className="border-error/40 bg-error-soft text-error rounded-xl border-2 px-4 py-3 text-base font-bold"
    >
      {message}
    </p>
  );
}

export function Notice({
  children,
  tone = "neutral",
}: {
  children: React.ReactNode;
  tone?: "neutral" | "success" | "warning";
}) {
  const tones = {
    neutral: "border-primary/30 bg-primary-soft text-primary",
    success: "border-success/40 bg-success-soft text-success",
    warning: "border-warning/40 bg-warning-soft text-warning",
  };
  return (
    <div role="status" className={cn("rounded-xl border-2 px-4 py-3 text-base", tones[tone])}>
      {children}
    </div>
  );
}

/** Accessible on/off switch (≥48px target). */
export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className="flex min-h-12 min-w-16 items-center justify-center disabled:cursor-not-allowed disabled:opacity-50"
    >
      <span
        className={cn(
          "relative inline-flex h-8 w-14 items-center rounded-full border-2 transition-colors",
          checked ? "border-success bg-success" : "border-border bg-muted",
        )}
      >
        <span
          className={cn(
            "bg-surface inline-block size-6 rounded-full shadow transition-transform",
            checked ? "translate-x-6" : "translate-x-0.5",
          )}
        />
      </span>
    </button>
  );
}
