"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Field, FormError, Notice, SelectInput, Switch, TextInput } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { saveMemberBackfill } from "@/lib/attendance/queries";
import type { MemberDetail, MemberRef, MemberStatus, MemberSummary } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny, hasChurch } from "@/lib/auth/permissions";
import { categoryOf, flattenDepartments } from "@/lib/members";
import { formatPhone, normalisePhone } from "@/lib/phone";
import { qk, useDepartments, useLocations } from "@/lib/queries";
import { cn } from "@/lib/utils";

import { BackfillSundays } from "./backfill-sundays";
import { CategoryBadge } from "./member-bits";
import { MemberPicker } from "./member-picker";

type Consent = "pending" | "verbal" | "paper";

export type MemberFormValues = {
  full_name: string;
  gender: "male" | "female" | "";
  age_group: "adult" | "child";
  phone: string;
  location: string;
  birth_year: string;
  date_of_birth: string;
  status: MemberStatus;
  first_visit_date: string;
  department_ids: string[];
  guardian: MemberRef | null;
  invited_by: MemberRef | null;
  consent: Consent;
  sms_opt_out: boolean;
};

export function emptyValues(canConfirm: boolean): MemberFormValues {
  return {
    full_name: "",
    gender: "",
    age_group: "adult",
    phone: "",
    location: "",
    birth_year: "",
    date_of_birth: "",
    status: canConfirm ? "member" : "visitor",
    first_visit_date: "",
    department_ids: [],
    guardian: null,
    invited_by: null,
    consent: "pending",
    sms_opt_out: false,
  };
}

export function valuesFrom(m: MemberDetail): MemberFormValues {
  return {
    full_name: m.full_name,
    gender: m.gender,
    age_group: m.age_group,
    phone: m.phone ? formatPhone(m.phone) : "",
    location: m.location ?? "",
    birth_year: m.birth_year ? String(m.birth_year) : "",
    date_of_birth: m.date_of_birth ?? "",
    status: m.status,
    first_visit_date: m.first_visit_date ?? "",
    department_ids: m.departments.filter((d) => d.is_member).map((d) => d.id),
    guardian: m.guardian,
    invited_by: m.invited_by,
    consent: "pending",
    sms_opt_out: m.sms_opt_out,
  };
}

/** The JSON body the API expects. Exported for unit tests. */
export function toPayload(v: MemberFormValues, mode: "create" | "edit"): Record<string, unknown> {
  const body: Record<string, unknown> = {
    full_name: v.full_name.trim(),
    gender: v.gender || null,
    age_group: v.age_group,
    phone: v.phone.trim() || null,
    location: v.location.trim() || null,
    date_of_birth: v.date_of_birth || null,
    birth_year: v.date_of_birth ? null : v.birth_year ? Number(v.birth_year) : null,
    status: v.status,
    first_visit_date: v.first_visit_date || null,
    department_ids: v.department_ids,
    guardian_member_id: v.age_group === "child" ? (v.guardian?.id ?? null) : null,
    invited_by_member_id: v.invited_by?.id ?? null,
  };
  if (mode === "create") {
    body.consent_status = v.consent === "pending" ? "pending" : "given";
    if (v.consent !== "pending") body.consent_method = v.consent;
  } else {
    body.sms_opt_out = v.sms_opt_out;
  }
  return body;
}

function Toggle<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T | "";
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-base font-bold">{label}</legend>
      <div className="flex gap-2">
        {options.map((o) => (
          <label
            key={o.value}
            className={cn(
              "flex min-h-12 flex-1 cursor-pointer items-center justify-center rounded-xl border-2 px-4 text-base font-bold",
              value === o.value
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-surface",
            )}
          >
            <input
              type="radio"
              className="sr-only"
              checked={value === o.value}
              onChange={() => onChange(o.value)}
            />
            {o.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function MemberForm({
  mode,
  initial,
  memberId,
}: {
  mode: "create" | "edit";
  initial: MemberFormValues;
  memberId?: string;
}) {
  const router = useRouter();
  const qc = useQueryClient();
  const { me } = useAuth();
  const [v, setV] = useState<MemberFormValues>(initial);
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  const [duplicates, setDuplicates] = useState<MemberSummary[] | null>(null);
  const departments = useDepartments();
  const locations = useLocations();
  const canConfirm = hasAny(me, ["members.approve_membership"]);
  const canBackfill = hasChurch(me, "attendance.backfill");
  const [sundays, setSundays] = useState<string[] | null>(null);
  const category = categoryOf(v.gender, v.age_group);
  const set = <K extends keyof MemberFormValues>(k: K, value: MemberFormValues[K]) =>
    setV((prev) => ({ ...prev, [k]: value }));

  const save = useMutation({
    mutationFn: async (confirmDuplicate: boolean) => {
      const json = { ...toPayload(v, mode), confirm_duplicate: confirmDuplicate };
      const m = await (mode === "create"
        ? api<MemberDetail>("/api/v1/members", { method: "POST", json })
        : api<MemberDetail>(`/api/v1/members/${memberId}`, { method: "PATCH", json }));
      // Past Sundays ticked on the form (R-50 B): saved once the person exists.
      if (canBackfill && sundays !== null) await saveMemberBackfill(m.id, sundays);
      return m;
    },
    onSuccess: (m) => {
      void qc.invalidateQueries({ queryKey: qk.members });
      void qc.invalidateQueries({ queryKey: qk.departments });
      qc.setQueryData(qk.member(m.id), m);
      router.push(`/members/${m.id}`);
    },
    onError: (err) => {
      setDuplicates(null);
      if (err instanceof ApiError && err.code === "duplicate_member") {
        setDuplicates((err.details.matches as MemberSummary[] | undefined) ?? []);
        setError(null);
        return;
      }
      setFields(err instanceof ApiError ? err.fields : {});
      setError(err instanceof ApiError ? err.message : "Could not save.");
    },
  });

  const phoneError =
    v.phone.trim() && normalisePhone(v.phone) === null
      ? "Enter a Kenyan mobile number, e.g. 0712 345 678."
      : fields.phone;
  const deptOptions = flattenDepartments(departments.data?.items ?? []);

  return (
    <form
      className="flex flex-col gap-5"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        setFields({});
        if (!v.full_name.trim()) return setError("Enter the person's full name.");
        if (!v.gender) return setError("Choose male or female.");
        if (phoneError) return setError(phoneError);
        save.mutate(false);
      }}
    >
      <SectionCard title="Person" action={<CategoryBadge category={category} />}>
        <Field label="Full name" error={fields.full_name}>
          {(p) => (
            <TextInput
              {...p}
              value={v.full_name}
              autoComplete="name"
              onChange={(e) => set("full_name", e.target.value)}
            />
          )}
        </Field>
        <Toggle
          label="Gender"
          value={v.gender}
          options={[
            { value: "male", label: "Male" },
            { value: "female", label: "Female" },
          ]}
          onChange={(g) => set("gender", g)}
        />
        <Toggle
          label="Adult or child"
          value={v.age_group}
          options={[
            { value: "adult", label: "Adult" },
            { value: "child", label: "Child" },
          ]}
          onChange={(a) => set("age_group", a)}
        />
        <Field label="Phone" error={phoneError} hint="Optional. Any Kenyan format.">
          {(p) => (
            <TextInput
              {...p}
              type="tel"
              inputMode="tel"
              autoComplete="tel"
              value={v.phone}
              onChange={(e) => set("phone", e.target.value)}
            />
          )}
        </Field>
        <Field label="Location" hint="Estate or area, e.g. Banana Hill" error={fields.location}>
          {(p) => (
            <>
              <TextInput
                {...p}
                list="member-locations"
                value={v.location}
                onChange={(e) => set("location", e.target.value)}
              />
              <datalist id="member-locations">
                {(locations.data?.items ?? []).map((l) => (
                  <option key={l} value={l} />
                ))}
              </datalist>
            </>
          )}
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Year of birth" hint="Optional">
            {(p) => (
              <TextInput
                {...p}
                inputMode="numeric"
                maxLength={4}
                value={v.date_of_birth ? v.date_of_birth.slice(0, 4) : v.birth_year}
                disabled={Boolean(v.date_of_birth)}
                onChange={(e) => set("birth_year", e.target.value.replace(/\D/g, ""))}
              />
            )}
          </Field>
          <Field label="Full date of birth" hint="Optional. Needed for birthday SMS.">
            {(p) => (
              <TextInput
                {...p}
                type="date"
                value={v.date_of_birth}
                onChange={(e) => set("date_of_birth", e.target.value)}
              />
            )}
          </Field>
        </div>
        {v.age_group === "child" && (
          <MemberPicker
            label="Parent or guardian"
            value={v.guardian}
            onChange={(m) => set("guardian", m)}
            exclude={memberId ? [memberId] : []}
            hint="Messages for children go to the guardian."
            error={fields.guardian_member_id}
          />
        )}
      </SectionCard>

      <SectionCard title="Church">
        <Field label="Status">
          {(p) => (
            <SelectInput
              {...p}
              value={v.status}
              onChange={(e) => set("status", e.target.value as MemberStatus)}
            >
              <option value="visitor">Visitor</option>
              <option
                value="member"
                disabled={!canConfirm && !(mode === "edit" && initial.status === "member")}
              >
                Member{canConfirm ? "" : " (needs approval)"}
              </option>
              <option value="inactive">Inactive</option>
            </SelectInput>
          )}
        </Field>
        {v.status === "visitor" && (
          <Field label="First visit" hint="Leave empty for today.">
            {(p) => (
              <TextInput
                {...p}
                type="date"
                value={v.first_visit_date}
                onChange={(e) => set("first_visit_date", e.target.value)}
              />
            )}
          </Field>
        )}
        <MemberPicker
          label="Invited by"
          value={v.invited_by}
          onChange={(m) => set("invited_by", m)}
          exclude={memberId ? [memberId] : []}
          hint="Optional"
        />
        <fieldset className="flex flex-col gap-1.5">
          <legend className="mb-1.5 text-base font-bold">Departments</legend>
          {deptOptions.length === 0 ? (
            <p className="text-muted-foreground">No departments yet.</p>
          ) : (
            <div className="border-border flex max-h-72 flex-col overflow-y-auto rounded-xl border-2">
              {deptOptions.map((d) => {
                const checked = v.department_ids.includes(d.id);
                return (
                  <label
                    key={d.id}
                    className={cn(
                      "border-border flex min-h-12 cursor-pointer items-center gap-3 border-t px-4 first:border-t-0",
                      d.depth > 0 && "pl-10",
                    )}
                  >
                    <input
                      type="checkbox"
                      className="accent-primary size-5"
                      checked={checked}
                      onChange={() =>
                        set(
                          "department_ids",
                          checked
                            ? v.department_ids.filter((x) => x !== d.id)
                            : [...v.department_ids, d.id],
                        )
                      }
                    />
                    <span className="text-base">{d.label}</span>
                  </label>
                );
              })}
            </div>
          )}
        </fieldset>
      </SectionCard>

      {canBackfill && <BackfillSundays memberId={memberId} value={sundays} onChange={setSundays} />}

      <SectionCard title="Data consent">
        {mode === "create" ? (
          <Field label="Has this person agreed to us keeping their details?">
            {(p) => (
              <SelectInput
                {...p}
                value={v.consent}
                onChange={(e) => set("consent", e.target.value as Consent)}
              >
                <option value="pending">Not asked yet (pending)</option>
                <option value="verbal">Yes, they told me (verbal)</option>
                <option value="paper">Yes, on a paper form</option>
              </SelectInput>
            )}
          </Field>
        ) : (
          <>
            <p className="text-muted-foreground text-base">
              Record or withdraw consent from the profile&apos;s Data &amp; privacy card.
            </p>
            <div className="flex items-center justify-between gap-3">
              <span className="text-lg">No SMS messages</span>
              <Switch
                checked={v.sms_opt_out}
                label="No SMS messages"
                onChange={(x) => set("sms_opt_out", x)}
              />
            </div>
          </>
        )}
      </SectionCard>

      {duplicates && (
        <div
          role="alert"
          className="border-warning/40 bg-warning-soft flex flex-col gap-3 rounded-2xl border-2 p-4"
        >
          <p className="text-warning text-lg font-bold">
            This might be someone already on the list.
          </p>
          <ul className="flex flex-col gap-1">
            {duplicates.map((d) => (
              <li key={d.id}>
                <Link
                  href={`/members/${d.id}`}
                  className="text-primary text-base font-bold underline"
                >
                  {d.full_name}
                </Link>
                <span className="text-muted-foreground">
                  {" "}
                  {[d.phone ? formatPhone(d.phone) : null, d.location].filter(Boolean).join(" · ")}
                </span>
              </li>
            ))}
          </ul>
          <Button
            type="button"
            variant="outline"
            size="touch"
            disabled={save.isPending}
            onClick={() => save.mutate(true)}
          >
            It&apos;s a different person — save anyway
          </Button>
        </div>
      )}
      <FormError message={error} />
      {mode === "create" && !canConfirm && v.status === "member" && (
        <Notice tone="warning">Only someone who confirms members can add a full member.</Notice>
      )}
      <Button type="submit" size="xl" disabled={save.isPending}>
        {save.isPending ? "Saving…" : mode === "create" ? "Add member" : "Save changes"}
      </Button>
    </form>
  );
}
