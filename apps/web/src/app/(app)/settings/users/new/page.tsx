"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { Field, FormError, SelectInput, TextInput } from "@/components/church/form";
import { PageHeader } from "@/components/church/page-header";
import { Restricted } from "@/components/church/restricted";
import { SectionCard } from "@/components/church/section-card";
import { TemporaryPassword } from "@/components/settings/temp-password";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { User } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { isSensitive } from "@/lib/auth/permissions";
import { qk, useRoles } from "@/lib/queries";

type InviteResult = { user: User; temporary_password: string };

export default function InvitePage() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const canInvite = !!me && "roles.manage" in me.permissions;
  const roles = useRoles(canInvite);
  const [fullName, setFullName] = useState("");
  const [gender, setGender] = useState<"" | "male" | "female">("");
  const [location, setLocation] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [roleId, setRoleId] = useState("");
  const invite = useMutation({
    mutationFn: () =>
      api<InviteResult>("/api/v1/users", {
        method: "POST",
        json: {
          full_name: fullName,
          gender: gender || null,
          location: location || null,
          phone: phone || null,
          email: email || null,
          role: roleId ? { role_id: roleId, scope: "church" } : null,
        },
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.users }),
  });

  if (!canInvite) return <Restricted homeHref={me?.home} />;
  const err = invite.error instanceof ApiError ? invite.error : null;
  // Leader roles come from department leadership; sensitive roles are granted by their holders.
  const assignable = (roles.data?.items ?? []).filter(
    (r) =>
      !["department_leader", "assistant_department_leader"].includes(r.system_key ?? "") &&
      !r.permissions.some(isSensitive),
  );

  if (invite.data) {
    return (
      <>
        <PageHeader title="Invitation ready" backHref="/settings" />
        <div className="flex flex-col gap-4">
          <TemporaryPassword
            name={invite.data.user.display_name}
            password={invite.data.temporary_password}
          />
          <Link
            href={`/settings/users/${invite.data.user.id}`}
            className="text-primary text-lg font-bold underline"
          >
            Open {invite.data.user.display_name}
          </Link>
        </div>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Invite a user" backHref="/settings" />
      <form
        className="flex flex-col gap-5"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          invite.mutate();
        }}
      >
        <FormError message={err?.message} />
        <SectionCard
          title="Who is it?"
          subtitle="A member record is created for them (every user is a member)."
        >
          <Field label="Full name" error={err?.fields.full_name}>
            {(p) => (
              <TextInput
                {...p}
                autoComplete="name"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            )}
          </Field>
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-base font-bold">Gender</legend>
            <div className="flex gap-3">
              {(["male", "female"] as const).map((g) => (
                <label
                  key={g}
                  className="border-border has-checked:border-primary has-checked:bg-primary-soft flex min-h-12 flex-1 items-center gap-3 rounded-xl border-2 px-4"
                >
                  <input
                    type="radio"
                    name="gender"
                    value={g}
                    checked={gender === g}
                    onChange={() => setGender(g)}
                    className="size-5"
                  />
                  {g === "male" ? "Male" : "Female"}
                </label>
              ))}
            </div>
          </fieldset>
          <Field label="Location (optional)">
            {(p) => (
              <TextInput
                {...p}
                value={location}
                onChange={(e) => setLocation(e.target.value)}
                placeholder="e.g. Ruaka"
              />
            )}
          </Field>
        </SectionCard>
        <SectionCard title="How they log in" subtitle="A phone number, an email, or both.">
          <Field label="Phone number" error={err?.fields.phone}>
            {(p) => (
              <TextInput
                {...p}
                type="tel"
                inputMode="tel"
                autoComplete="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="0712 345 678"
              />
            )}
          </Field>
          <Field label="Email (optional)" error={err?.fields.email}>
            {(p) => (
              <TextInput
                {...p}
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            )}
          </Field>
        </SectionCard>
        <SectionCard
          title="Role"
          subtitle="Department leaders get their access from Departments. Finance roles are given by the Bishop."
        >
          <Field label="Role">
            {(p) => (
              <SelectInput {...p} value={roleId} onChange={(e) => setRoleId(e.target.value)}>
                <option value="">No role yet</option>
                {assignable.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
              </SelectInput>
            )}
          </Field>
        </SectionCard>
        <Button type="submit" size="xl" disabled={invite.isPending}>
          {invite.isPending ? "Inviting…" : "Invite"}
        </Button>
      </form>
    </>
  );
}
