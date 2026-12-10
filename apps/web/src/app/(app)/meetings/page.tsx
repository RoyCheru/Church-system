"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, ChevronRight, Lock } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { Field, FormError, Notice, SelectInput, TextInput } from "@/components/church/form";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { MeetingsGuard } from "@/components/meetings/guard";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { DepartmentNode } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { gateDb, type LocalMark, type MeetingType } from "@/lib/gate/db";
import { useLive, useMeetingsSync } from "@/lib/gate/hooks";
import type { MeetingSummary } from "@/lib/gate/meetings";
import {
  MEETING_TYPES,
  meetingWhen,
  nairobiDay,
  outsideText,
  registerCounts,
} from "@/lib/meetings/format";
import { useDepartments } from "@/lib/queries";
import { cn } from "@/lib/utils";

function flatten(nodes: DepartmentNode[], prefix = ""): { id: string; name: string }[] {
  return nodes.flatMap((n) => [
    { id: n.id, name: `${prefix}${n.name}` },
    ...flatten(n.sub_teams, `${prefix}${n.name} › `),
  ]);
}

function statusLine(m: MeetingSummary, now: Date): string | null {
  const c = m.counts;
  if (c.marked === 0) return new Date(m.starts_at) > now ? null : "Register not taken";
  return `${c.present} of ${c.total} present${outsideText(c.outside_guests)}`;
}

function MeetingRow({ m, now }: { m: MeetingSummary; now: Date }) {
  const taken = m.counts.marked > 0;
  const status = statusLine(m, now);
  return (
    <li className="border-border border-t first:border-t-0">
      <Link
        href={`/meetings/register?id=${m.id}`}
        className="hover:bg-primary-soft/50 flex min-h-16 items-center gap-3 py-3"
      >
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="text-lg font-bold">{m.title}</span>
          <span className="text-muted-foreground text-base">
            {m.department_name} · {meetingWhen(m.starts_at)}
            {m.venue && ` · ${m.venue}`}
          </span>
          {(status || m.locked) && (
            <span
              className={cn(
                "flex items-center gap-1 text-base font-bold",
                taken ? "text-success" : "text-muted-foreground",
              )}
            >
              {m.locked && <Lock className="size-4" aria-label="Locked" />}
              {status ?? "Locked"}
            </span>
          )}
        </span>
        <ChevronRight className="text-muted-foreground size-5 shrink-0" aria-hidden="true" />
      </Link>
    </li>
  );
}

function NewMeeting({ onDone }: { onDone: () => void }) {
  const depts = useDepartments();
  const options = useMemo(() => flatten(depts.data?.items ?? []), [depts.data]);
  const [form, setForm] = useState({
    department_id: "",
    title: "",
    type: "meeting" as MeetingType,
    date: nairobiDay(new Date()),
    time: "18:00",
    venue: "",
  });
  const [error, setError] = useState<string | null>(null);
  const router = useRouter();
  const save = useMutation({
    mutationFn: () =>
      api<{ id: string }>("/api/v1/meetings", {
        method: "POST",
        json: { ...form, department_id: form.department_id || options[0]?.id },
      }),
    onSuccess: (m) => {
      onDone();
      router.push(`/meetings/register?id=${m.id}`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not create the meeting."),
  });
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  return (
    <SectionCard
      title="New meeting"
      subtitle="A one-off meeting. Weekly ones are set up on the department page."
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          save.mutate();
        }}
      >
        <Field label="Department">
          {(p) => (
            <SelectInput
              {...p}
              value={form.department_id || options[0]?.id || ""}
              onChange={set("department_id")}
            >
              {options.map((o) => (
                <option key={o.id} value={o.id}>
                  {o.name}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
        <Field label="Title">
          {(p) => (
            <TextInput
              {...p}
              required
              minLength={2}
              maxLength={80}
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
          <Field label="Date">
            {(p) => (
              <TextInput {...p} type="date" required value={form.date} onChange={set("date")} />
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
          <Button type="submit" size="xl" disabled={save.isPending || options.length === 0}>
            Create meeting
          </Button>
          <Button type="button" variant="ghost" size="xl" onClick={onDone}>
            Cancel
          </Button>
        </div>
      </form>
    </SectionCard>
  );
}

/** Offline: what this phone has (the meetings pack), with counts from local marks. */
function useLocalSummaries(): MeetingSummary[] {
  const meetings = useLive(() => gateDb().meetings.orderBy("starts_at").toArray(), [], []);
  const marks = useLive(() => gateDb().marks.toArray(), [], [] as LocalMark[]);
  return useMemo(
    () =>
      meetings.map((m) => {
        const c = registerCounts(
          marks.filter((x) => x.meeting_id === m.id),
          m.people.length,
        );
        return {
          id: m.id,
          department_id: m.department_id,
          department_name: m.department.name,
          schedule_id: m.schedule_id,
          title: m.title,
          type: m.type,
          starts_at: m.starts_at,
          venue: m.venue,
          locked: m.locked,
          locks_at: m.locks_at,
          counts: {
            present: c.came,
            late: c.late,
            absent: c.absentWithReason + c.needsReason,
            marked: c.marked,
            total: c.total,
            outside_guests: m.outside_guests?.length ?? 0,
          },
        };
      }),
    [meetings, marks],
  );
}

function MeetingsList() {
  const { me } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const deptFilter = params.get("department_id");
  const sync = useMeetingsSync(true);
  const [adding, setAdding] = useState(false);
  const qc = useQueryClient();
  const canManage = hasAny(me, ["meetings.manage"]);
  const query = useQuery({
    queryKey: ["meetings", deptFilter],
    queryFn: () =>
      api<{ items: MeetingSummary[] }>(
        `/api/v1/meetings${deptFilter ? `?department_id=${deptFilter}` : ""}`,
      ),
    refetchInterval: 60_000,
  });
  const local = useLocalSummaries();
  const offline = query.isError && query.error instanceof ApiError && query.error.status === 0;
  const items = useMemo(() => {
    const source = query.data?.items ?? (offline ? local : []);
    return deptFilter ? source.filter((m) => m.department_id === deptFilter) : source;
  }, [query.data, offline, local, deptFilter]);
  const departments = useMemo(() => {
    const map = new Map<string, string>();
    for (const m of query.data?.items ?? local) map.set(m.department_id, m.department_name);
    return [...map.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  }, [query.data, local]);

  const now = new Date();
  const today = nairobiDay(now);
  const groups: [string, MeetingSummary[]][] = [
    ["Today", items.filter((m) => nairobiDay(m.starts_at) === today)],
    ["Coming up", items.filter((m) => nairobiDay(m.starts_at) > today)],
    ["Earlier", items.filter((m) => nairobiDay(m.starts_at) < today).reverse()],
  ];

  return (
    <>
      <PageHeader
        title="Meetings"
        subtitle="Practices, fellowships and meetings in your departments."
        action={
          canManage && !adding && sync.reachable ? (
            <Button size="touch" onClick={() => setAdding(true)}>
              <CalendarPlus className="size-5" aria-hidden="true" /> New meeting
            </Button>
          ) : undefined
        }
      />
      <div className="flex flex-col gap-5">
        {!sync.reachable && (
          <Notice tone="warning">
            You&apos;re offline. Registers on this phone still work and sync later.
          </Notice>
        )}
        {adding && (
          <NewMeeting
            onDone={() => {
              setAdding(false);
              void qc.invalidateQueries({ queryKey: ["meetings"] });
            }}
          />
        )}
        {departments.length > 1 && (
          <div role="group" aria-label="Department" className="flex flex-wrap gap-2">
            {[["", "All"] as [string, string], ...departments].map(([id, name]) => {
              const on = (deptFilter ?? "") === id;
              return (
                <button
                  key={id || "all"}
                  type="button"
                  aria-pressed={on}
                  onClick={() => router.replace(id ? `/meetings?department_id=${id}` : "/meetings")}
                  className={cn(
                    "min-h-12 rounded-full px-4 text-base font-bold",
                    on ? "bg-primary text-primary-foreground" : "bg-primary-soft text-primary",
                  )}
                >
                  {name}
                </button>
              );
            })}
          </div>
        )}
        {query.isLoading ? (
          <SectionCardSkeleton rows={4} />
        ) : query.isError && !offline ? (
          <Notice tone="warning">Could not load meetings.</Notice>
        ) : items.length === 0 ? (
          <Notice>
            No meetings yet. Set up a weekly meeting on the department page
            {canManage ? ", or add a one-off meeting" : ""}.
          </Notice>
        ) : (
          groups.map(([title, list]) =>
            list.length === 0 ? null : (
              <SectionCard key={title} title={title}>
                <ul aria-label={title}>
                  {list.map((m) => (
                    <MeetingRow key={m.id} m={m} now={now} />
                  ))}
                </ul>
              </SectionCard>
            ),
          )
        )}
      </div>
    </>
  );
}

export default function MeetingsPage() {
  return (
    <MeetingsGuard>
      <Suspense fallback={<SectionCardSkeleton rows={4} />}>
        <MeetingsList />
      </Suspense>
    </MeetingsGuard>
  );
}
