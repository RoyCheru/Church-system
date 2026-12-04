"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Field, FormError, SelectInput, TextInput } from "@/components/church/form";
import { PageHeader } from "@/components/church/page-header";
import { Restricted } from "@/components/church/restricted";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { ChurchSettings, ServiceTime } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { qk, useChurchSettings } from "@/lib/queries";

const WEEKDAYS = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

function ProfileForm({ initial }: { initial: ChurchSettings }) {
  const router = useRouter();
  const qc = useQueryClient();
  const [name, setName] = useState(initial.name);
  const [branch, setBranch] = useState(initial.branch ?? "");
  const [location, setLocation] = useState(initial.location ?? "");
  const [sender, setSender] = useState(initial.sms_sender_id ?? "");
  const [times, setTimes] = useState<ServiceTime[]>(initial.service_times);
  const save = useMutation({
    mutationFn: () =>
      api<ChurchSettings>("/api/v1/settings", {
        method: "PATCH",
        json: { name, branch, location, sms_sender_id: sender, service_times: times },
      }),
    onSuccess: (data) => {
      qc.setQueryData(qk.settings, data);
      router.push("/settings");
    },
  });
  const err = save.error instanceof ApiError ? save.error : null;
  const setTime = (i: number, patch: Partial<ServiceTime>) =>
    setTimes((ts) => ts.map((t, j) => (j === i ? { ...t, ...patch } : t)));

  return (
    <form
      className="flex flex-col gap-5"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <FormError message={err?.message} />
      <SectionCard title="Church profile">
        <Field label="Church name" error={err?.fields.name}>
          {(p) => <TextInput {...p} value={name} onChange={(e) => setName(e.target.value)} />}
        </Field>
        <Field label="Branch" error={err?.fields.branch}>
          {(p) => <TextInput {...p} value={branch} onChange={(e) => setBranch(e.target.value)} />}
        </Field>
        <Field label="Location" error={err?.fields.location}>
          {(p) => (
            <TextInput {...p} value={location} onChange={(e) => setLocation(e.target.value)} />
          )}
        </Field>
        <Field
          label="SMS sender name"
          hint="Up to 11 letters or numbers, as registered with Africa's Talking."
          error={err?.fields.sms_sender_id}
        >
          {(p) => (
            <TextInput
              {...p}
              maxLength={11}
              value={sender}
              onChange={(e) => setSender(e.target.value.toUpperCase())}
            />
          )}
        </Field>
      </SectionCard>
      <SectionCard
        title="Service times"
        subtitle="Sunday services are created from these (Phase 4)."
      >
        {times.map((t, i) => (
          <fieldset key={i} className="border-border flex flex-col gap-3 rounded-xl border-2 p-4">
            <legend className="px-1 text-base font-bold">Service {i + 1}</legend>
            <Field label="Title" error={err?.fields[`service_times.${i}.title`]}>
              {(p) => (
                <TextInput
                  {...p}
                  value={t.title}
                  onChange={(e) => setTime(i, { title: e.target.value })}
                />
              )}
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Day">
                {(p) => (
                  <SelectInput
                    {...p}
                    value={t.weekday}
                    onChange={(e) => setTime(i, { weekday: e.target.value })}
                  >
                    {WEEKDAYS.map((d) => (
                      <option key={d} value={d}>
                        {d.charAt(0).toUpperCase() + d.slice(1)}
                      </option>
                    ))}
                  </SelectInput>
                )}
              </Field>
              <Field label="Time" error={err?.fields[`service_times.${i}.time`]}>
                {(p) => (
                  <TextInput
                    {...p}
                    type="time"
                    value={t.time}
                    onChange={(e) => setTime(i, { time: e.target.value })}
                  />
                )}
              </Field>
            </div>
            {times.length > 1 && (
              <Button
                type="button"
                variant="danger"
                size="touch"
                onClick={() => setTimes((ts) => ts.filter((_, j) => j !== i))}
              >
                <Trash2 className="size-5" aria-hidden="true" /> Remove service
              </Button>
            )}
          </fieldset>
        ))}
        <Button
          type="button"
          variant="outline"
          size="touch"
          onClick={() =>
            setTimes((ts) => [...ts, { weekday: "sunday", time: "11:00", title: "Second service" }])
          }
        >
          <Plus className="size-5" aria-hidden="true" /> Add service
        </Button>
      </SectionCard>
      <Button type="submit" size="xl" disabled={save.isPending}>
        {save.isPending ? "Saving…" : "Save changes"}
      </Button>
    </form>
  );
}

export default function ProfilePage() {
  const { me } = useAuth();
  const { data } = useChurchSettings();
  if (!me || !("settings.manage" in me.permissions)) return <Restricted homeHref={me?.home} />;
  return (
    <>
      <PageHeader title="Church profile" backHref="/settings" />
      {data ? <ProfileForm initial={data} /> : <SectionCardSkeleton rows={4} />}
    </>
  );
}
