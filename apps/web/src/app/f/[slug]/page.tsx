"use client";

import { useMutation } from "@tanstack/react-query";
import { CircleCheck, Cross } from "lucide-react";
import { useParams } from "next/navigation";
import { Suspense, useState } from "react";

import { Field, FormError, SelectInput, TextInput } from "@/components/church/form";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { checkAnswer } from "@/lib/forms/format";
import { usePublicForm } from "@/lib/forms/queries";
import type { PublicField } from "@/lib/forms/types";
import { cn } from "@/lib/utils";

function Question({
  f,
  value,
  error,
  onChange,
}: {
  f: PublicField;
  value: string;
  error?: string;
  onChange: (v: string) => void;
}) {
  const label = f.required ? f.label : `${f.label} (optional)`;
  if (f.type === "choice" && f.options.length <= 4)
    return (
      <fieldset className="flex flex-col gap-2">
        <legend className="text-foreground pb-2 text-lg font-bold">{label}</legend>
        <div className="flex flex-wrap gap-2">
          {f.options.map((o) => (
            <button
              key={o}
              type="button"
              aria-pressed={value === o}
              onClick={() => onChange(value === o ? "" : o)}
              className={cn(
                "min-h-14 rounded-full border-2 px-6 text-lg font-bold",
                value === o
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-surface text-primary",
              )}
            >
              {o}
            </button>
          ))}
        </div>
        {error && <p className="text-error text-base font-bold">{error}</p>}
      </fieldset>
    );
  if (f.type === "rating")
    return (
      <fieldset className="flex flex-col gap-2">
        <legend className="text-foreground pb-2 text-lg font-bold">{label}</legend>
        <div className="flex gap-1">
          {[1, 2, 3, 4, 5].map((n) => (
            <button
              key={n}
              type="button"
              aria-label={`${n} of 5`}
              aria-pressed={value === String(n)}
              onClick={() => onChange(String(n))}
              className={cn(
                "flex size-14 items-center justify-center text-4xl",
                Number(value) >= n ? "text-accent-foreground" : "text-muted-foreground/40",
              )}
            >
              ★
            </button>
          ))}
        </div>
        {error && <p className="text-error text-base font-bold">{error}</p>}
      </fieldset>
    );
  return (
    <Field label={label} error={error}>
      {(p) =>
        f.type === "choice" ? (
          <SelectInput {...p} value={value} onChange={(e) => onChange(e.target.value)}>
            <option value="">Choose…</option>
            {f.options.map((o) => (
              <option key={o} value={o}>
                {o}
              </option>
            ))}
          </SelectInput>
        ) : (
          <TextInput
            {...p}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            type={f.type === "date" ? "date" : f.type === "phone" ? "tel" : "text"}
            inputMode={f.type === "number" ? "numeric" : f.type === "phone" ? "tel" : undefined}
            autoComplete={f.type === "phone" ? "tel" : undefined}
            placeholder={f.type === "phone" ? "0712 345 678" : undefined}
            maxLength={f.type === "short_text" ? 300 : undefined}
          />
        )
      }
    </Field>
  );
}

function PublicForm() {
  const { slug } = useParams<{ slug: string }>();
  const form = usePublicForm(slug);
  const [values, setValues] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [honey, setHoney] = useState("");
  const [error, setError] = useState<string | null>(null);
  const send = useMutation({
    mutationFn: () =>
      api<{ ok: boolean }>(`/api/v1/public/forms/${slug}/responses`, {
        method: "POST",
        json: { answers: values, website: honey || undefined },
      }),
    onError: (e) => {
      if (e instanceof ApiError) {
        setErrors(e.fields);
        setError(e.message);
      } else setError("Could not send. Check your connection and try again.");
    },
  });
  const f = form.data;

  return (
    <main id="main" className="flex min-h-dvh justify-center px-4 py-8">
      <div className="flex w-full max-w-xl flex-col gap-6">
        <div className="flex items-center gap-3">
          <span className="bg-primary text-accent flex size-12 items-center justify-center rounded-full">
            <Cross className="size-6" strokeWidth={2.5} aria-hidden="true" />
          </span>
          <span className="text-foreground font-serif text-xl font-bold">
            {f?.church_name ?? "Banana Hills"}
          </span>
        </div>
        {form.isLoading && (
          <div className="bg-muted h-64 animate-pulse rounded-2xl" aria-hidden="true" />
        )}
        {form.error && (
          <div className="border-border bg-surface rounded-2xl border p-6 text-lg">
            {form.error instanceof ApiError && form.error.status === 404
              ? "This form doesn't exist. Check the link you were sent."
              : "Could not open the form. Check your connection and try again."}
          </div>
        )}
        {f && send.isSuccess && (
          <div
            role="status"
            className="border-success/40 bg-success-soft text-success flex flex-col items-center gap-3 rounded-2xl border-2 p-8 text-center"
          >
            <CircleCheck className="size-12" aria-hidden="true" />
            <h1 className="text-2xl font-bold">Thank you!</h1>
            <p className="text-lg">Your answers have been sent to the church office.</p>
          </div>
        )}
        {f && !send.isSuccess && (
          <form
            noValidate
            aria-labelledby="form-title"
            className="border-border bg-surface flex flex-col gap-6 rounded-2xl border p-6 shadow-sm"
            onSubmit={(e) => {
              e.preventDefault();
              setError(null);
              const found: Record<string, string> = {};
              for (const q of f.fields) {
                const msg = checkAnswer(q, values[q.id] ?? "");
                if (msg) found[q.id] = msg;
              }
              setErrors(found);
              if (Object.keys(found).length)
                return setError("Please check the answers marked in red.");
              send.mutate();
            }}
          >
            <div className="flex flex-col gap-2">
              <h1 id="form-title" className="text-primary text-3xl font-bold text-balance">
                {f.title}
              </h1>
              {f.description && <p className="text-foreground text-lg">{f.description}</p>}
            </div>
            {!f.open ? (
              <p className="text-foreground text-lg">
                This form is closed. Thank you for your interest.
              </p>
            ) : (
              <>
                {f.fields.map((q) => (
                  <Question
                    key={q.id}
                    f={q}
                    value={values[q.id] ?? ""}
                    error={errors[q.id]}
                    onChange={(v) => setValues({ ...values, [q.id]: v })}
                  />
                ))}
                {/* Honeypot: hidden from people; bots fill it in. */}
                <div aria-hidden="true" className="absolute -left-[9999px] h-0 overflow-hidden">
                  <label>
                    Website
                    <input
                      tabIndex={-1}
                      autoComplete="off"
                      value={honey}
                      onChange={(e) => setHoney(e.target.value)}
                    />
                  </label>
                </div>
                <FormError message={error} />
                <Button
                  type="submit"
                  size="lg"
                  className="min-h-14 rounded-2xl text-lg font-bold"
                  disabled={send.isPending}
                >
                  Send
                </Button>
                <p className="text-muted-foreground text-base">
                  Your answers go only to the church office. If you are a member, the office checks
                  them before updating your record.
                </p>
              </>
            )}
          </form>
        )}
      </div>
    </main>
  );
}

export default function PublicFormPage() {
  return (
    <Suspense fallback={<main id="main" className="min-h-dvh" />}>
      <PublicForm />
    </Suspense>
  );
}
