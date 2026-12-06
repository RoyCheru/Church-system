"use client";

import { X } from "lucide-react";
import { useMemo, useState } from "react";

import { Field, FormError, TextInput } from "@/components/church/form";
import { Button } from "@/components/ui/button";
import type { GatePerson } from "@/lib/gate/db";
import type { NewVisitor } from "@/lib/gate/outbox";
import { searchPeople } from "@/lib/gate/search";
import { normalisePhone } from "@/lib/phone";
import { cn } from "@/lib/utils";

function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T | null;
  options: [T, string][];
  onChange: (v: T) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-base font-bold">{label}</legend>
      <div role="radiogroup" aria-label={label} className="bg-muted flex rounded-xl p-1">
        {options.map(([key, text]) => (
          <button
            key={key}
            type="button"
            role="radio"
            aria-checked={value === key}
            onClick={() => onChange(key)}
            className={cn(
              "min-h-12 flex-1 rounded-lg text-lg font-bold",
              value === key ? "bg-primary text-primary-foreground" : "text-muted-foreground",
            )}
          >
            {text}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

/** Quick-add at the gate: name, phone, invited by, plus two taps for the head-count. */
export function VisitorForm({
  people,
  onSave,
  onClose,
}: {
  people: GatePerson[];
  onSave: (v: NewVisitor) => Promise<void>;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [gender, setGender] = useState<"male" | "female" | null>(null);
  const [age, setAge] = useState<"adult" | "child">("adult");
  const [inviterQuery, setInviterQuery] = useState("");
  const [inviter, setInviter] = useState<GatePerson | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const matches = useMemo(
    () => (inviter ? [] : searchPeople(people, inviterQuery, 5)),
    [people, inviterQuery, inviter],
  );

  const save = async () => {
    const clean = name.replace(/\s+/g, " ").trim();
    if (clean.length < 2) return setError("Type the visitor's name.");
    if (!gender) return setError("Choose man or woman.");
    if (phone.trim() && !normalisePhone(phone)) {
      return setError("That phone number doesn't look right. Leave it empty if unsure.");
    }
    setSaving(true);
    try {
      await onSave({
        full_name: clean,
        phone: phone.trim() || null,
        gender,
        age_group: age,
        invited_by_member_id: inviter?.id ?? null,
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <section
      aria-label="New visitor"
      className="border-accent bg-surface flex flex-col gap-4 rounded-2xl border-2 p-4"
    >
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-bold">New visitor</h2>
        <button
          type="button"
          aria-label="Close"
          onClick={onClose}
          className="hover:bg-muted flex size-12 items-center justify-center rounded-full"
        >
          <X className="size-6" aria-hidden="true" />
        </button>
      </div>
      <Field label="Full name">
        {(p) => (
          <TextInput
            {...p}
            value={name}
            autoComplete="off"
            autoFocus
            onChange={(e) => setName(e.target.value)}
          />
        )}
      </Field>
      <Field label="Phone (optional)">
        {(p) => (
          <TextInput
            {...p}
            type="tel"
            inputMode="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
          />
        )}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Choice
          label="Man or woman"
          value={gender}
          options={[
            ["male", "Man"],
            ["female", "Woman"],
          ]}
          onChange={setGender}
        />
        <Choice
          label="Age"
          value={age}
          options={[
            ["adult", "Adult"],
            ["child", "Child"],
          ]}
          onChange={setAge}
        />
      </div>
      <Field label="Invited by (optional)">
        {(p) =>
          inviter ? (
            <div className="border-border flex min-h-12 items-center justify-between rounded-xl border-2 px-3">
              <span className="text-lg font-bold">{inviter.full_name}</span>
              <Button variant="ghost" size="touch" onClick={() => setInviter(null)}>
                Change
              </Button>
            </div>
          ) : (
            <TextInput
              {...p}
              placeholder="Type a member's name"
              value={inviterQuery}
              onChange={(e) => setInviterQuery(e.target.value)}
            />
          )
        }
      </Field>
      {matches.length > 0 && (
        <ul aria-label="Who invited them" className="-mt-2 flex flex-col gap-1">
          {matches.map((m) => (
            <li key={m.id}>
              <button
                type="button"
                onClick={() => setInviter(m)}
                className="hover:bg-primary-soft min-h-12 w-full rounded-xl px-3 text-left text-lg"
              >
                {m.full_name}
              </button>
            </li>
          ))}
        </ul>
      )}
      <FormError message={error} />
      <Button size="xl" disabled={saving} onClick={() => void save()}>
        Add and check in
      </Button>
    </section>
  );
}
