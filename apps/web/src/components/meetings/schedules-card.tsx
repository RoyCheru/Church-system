"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Field, FormError, SelectInput, TextInput } from "@/components/church/form";
import { SectionCard } from "@/components/church/section-card";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import type { MeetingType } from "@/lib/gate/db";
import { canTakeRegisters } from "@/lib/gate/session";
import { MEETING_TYPES, WEEKDAYS } from "@/lib/meetings/format";

type Schedule = {
  id: string;
  department_id: string;
  title: string;
  type: MeetingType;
  weekday: number;
  time: string;
  venue: string | null;
  active: boolean;
};

function timeLabel(hhmm: string): string {
  const [h, m] = hhmm.split(":").map(Number);
  const suffix = h >= 12 ? "pm" : "am";
  return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")} ${suffix}`;
}

function AddSchedule({ departmentId, onDone }: { departmentId: string; onDone: () => void }) {
  const [form, setForm] = useState({
    title: "",
    type: "practice" as MeetingType,
    weekday: "5",
    time: "16:00",
    venue: "",
  });
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      api(`/api/v1/departments/${departmentId}/meeting-schedules`, {
        method: "POST",
        json: { ...form, weekday: Number(form.weekday), venue: form.venue || null },
      }),
    onSuccess: onDone,
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not save."),
  });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  return (
    <form
      aria-label="New weekly meeting"
      className="border-border flex flex-col gap-4 border-t pt-4"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        save.mutate();
      }}
    >
      <Field label="Title">
        {(p) => (
          <TextInput
            {...p}
            required
            minLength={2}
            maxLength={80}
            placeholder="Worship practice"
            value={form.title}
            onChange={set("title")}
          />
        )}
      </Field>
      <Field label="Type">
        {(p) => (
          <SelectInput {...p} value={form.type} onChange={set("type")}>
            {MEETING_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </SelectInput>
        )}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Every">
          {(p) => (
            <SelectInput {...p} value={form.weekday} onChange={set("weekday")}>
              {WEEKDAYS.map((d, i) => (
                <option key={d} value={i}>
                  {d}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
        <Field label="Time">
          {(p) => (
            <TextInput {...p} type="time" required value={form.time} onChange={set("time")} />
          )}
        </Field>
      </div>
      <Field label="Venue (optional)">
        {(p) => <TextInput {...p} maxLength={120} value={form.venue} onChange={set("venue")} />}
      </Field>
      <FormError message={error} />
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="xl" disabled={save.isPending}>
          Save weekly meeting
        </Button>
        <Button type="button" variant="ghost" size="xl" onClick={onDone}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

/** Department page: weekly meetings (schedules) and a way into the registers. */
export function MeetingSchedulesCard({ departmentId }: { departmentId: string }) {
  const { me } = useAuth();
  const canManage = hasAny(me, ["meetings.manage"]);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const qc = useQueryClient();
  const key = ["meeting-schedules", departmentId];
  const query = useQuery({
    queryKey: key,
    queryFn: () =>
      api<{ items: Schedule[] }>(`/api/v1/departments/${departmentId}/meeting-schedules`),
    enabled: canTakeRegisters(me),
  });
  const refresh = () => {
    setError(null);
    void qc.invalidateQueries({ queryKey: key });
    void qc.invalidateQueries({ queryKey: ["meetings"] });
  };
  const onError = (e: unknown) => setError(e instanceof ApiError ? e.message : "Could not save.");
  const toggle = useMutation({
    mutationFn: (s: Schedule) =>
      api(`/api/v1/meeting-schedules/${s.id}`, { method: "PATCH", json: { active: !s.active } }),
    onSuccess: refresh,
    onError,
  });
  const remove = useMutation({
    mutationFn: (s: Schedule) => api(`/api/v1/meeting-schedules/${s.id}`, { method: "DELETE" }),
    onSuccess: refresh,
    onError,
  });
  if (!canTakeRegisters(me) || query.isError) return null;
  const items = query.data?.items ?? [];
  return (
    <SectionCard title="Meetings" subtitle="Weekly meetings appear on their own, two weeks ahead.">
      <ul aria-label="Weekly meetings">
        {items.length === 0 && !query.isLoading && (
          <li className="text-muted-foreground text-base">No weekly meetings yet.</li>
        )}
        {items.map((s) => (
          <li
            key={s.id}
            className="border-border flex flex-wrap items-center gap-3 border-t py-3 first:border-t-0"
          >
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="text-lg font-bold">
                {s.title}
                {!s.active && <span className="text-muted-foreground font-normal"> · paused</span>}
              </span>
              <span className="text-muted-foreground text-base">
                Every {WEEKDAYS[s.weekday]} · {timeLabel(s.time)}
                {s.venue && ` · ${s.venue}`}
              </span>
            </span>
            {canManage && (
              <span className="flex gap-2">
                <Button
                  variant="outline"
                  size="touch"
                  aria-label={`${s.active ? "Pause" : "Resume"} ${s.title}`}
                  onClick={() => toggle.mutate(s)}
                >
                  {s.active ? "Pause" : "Resume"}
                </Button>
                <Button
                  variant="ghost"
                  size="touch"
                  aria-label={`Remove ${s.title}`}
                  onClick={() => {
                    if (window.confirm(`Remove "${s.title}"? Past registers are kept.`)) {
                      remove.mutate(s);
                    }
                  }}
                >
                  Remove
                </Button>
              </span>
            )}
          </li>
        ))}
      </ul>
      <FormError message={error} />
      {adding ? (
        <AddSchedule
          departmentId={departmentId}
          onDone={() => {
            setAdding(false);
            refresh();
          }}
        />
      ) : (
        <div className="flex flex-wrap gap-2">
          {canManage && (
            <Button variant="outline" size="touch" onClick={() => setAdding(true)}>
              <Plus className="size-5" aria-hidden="true" /> Add weekly meeting
            </Button>
          )}
          <Link
            href={`/meetings?department_id=${departmentId}`}
            className="border-border hover:bg-primary-soft flex min-h-12 items-center gap-2 rounded-xl border-2 px-4 font-bold"
          >
            Open registers <ChevronRight className="size-5" aria-hidden="true" />
          </Link>
        </div>
      )}
    </SectionCard>
  );
}
