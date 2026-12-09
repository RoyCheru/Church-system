"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bell, Check, ChevronLeft, ChevronRight, Pencil, Plus } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { Field, FormError, Notice, SelectInput, TextInput } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api/client";
import { eventParts, monthName } from "@/lib/dashboard/format";
import { dk, useEvents } from "@/lib/dashboard/queries";
import type { EventItem, EventList } from "@/lib/dashboard/types";
import { monthGrid, nairobiToday, shiftMonth } from "@/lib/events/calendar";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { cn } from "@/lib/utils";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function Calendar({
  month,
  onMonth,
  events,
  selected,
  onSelect,
}: {
  month: string;
  onMonth: (m: string) => void;
  events: EventItem[];
  selected: string | null;
  onSelect: (day: string | null) => void;
}) {
  const today = nairobiToday();
  const days = useMemo(() => new Set(events.map((e) => eventParts(e.starts_at).date)), [events]);
  const weeks = monthGrid(month);
  const label = monthName(`${month}-01`, true);
  return (
    <section
      aria-label={`Calendar, ${label}`}
      className="border-border bg-surface flex flex-col gap-3 rounded-2xl border p-4 shadow-sm"
    >
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => onMonth(shiftMonth(month, -1))}
          aria-label="Previous month"
          className="border-border hover:bg-primary-soft flex size-12 items-center justify-center rounded-xl border-2"
        >
          <ChevronLeft className="size-6" aria-hidden="true" />
        </button>
        <h2 className="text-primary text-xl font-bold" aria-live="polite">
          {label}
        </h2>
        <button
          type="button"
          onClick={() => onMonth(shiftMonth(month, 1))}
          aria-label="Next month"
          className="border-border hover:bg-primary-soft flex size-12 items-center justify-center rounded-xl border-2"
        >
          <ChevronRight className="size-6" aria-hidden="true" />
        </button>
      </div>
      <table className="w-full table-fixed border-collapse text-center">
        <thead>
          <tr>
            {WEEKDAYS.map((d) => (
              <th key={d} scope="col" className="text-muted-foreground pb-1 text-sm font-normal">
                {d}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {weeks.map((week, i) => (
            <tr key={i}>
              {week.map((cell, j) =>
                cell ? (
                  <td key={cell.date} className="p-0.5">
                    <button
                      type="button"
                      onClick={() => onSelect(selected === cell.date ? null : cell.date)}
                      aria-pressed={selected === cell.date}
                      aria-label={`${cell.day} ${label}${days.has(cell.date) ? ", has events" : ""}${cell.date === today ? ", today" : ""}`}
                      className={cn(
                        "relative flex h-12 w-full flex-col items-center justify-center rounded-xl text-lg",
                        cell.weekday === 6 ? "text-primary font-bold" : "text-foreground",
                        cell.date === today && "bg-accent/25 font-bold",
                        selected === cell.date && "bg-primary text-primary-foreground",
                      )}
                    >
                      {cell.day}
                      {days.has(cell.date) && (
                        <span
                          className={cn(
                            "absolute bottom-1 size-1.5 rounded-full",
                            selected === cell.date ? "bg-primary-foreground" : "bg-accent",
                          )}
                          aria-hidden="true"
                        />
                      )}
                    </button>
                  </td>
                ) : (
                  <td key={`e${i}-${j}`} />
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function reminderLine(e: EventItem): string {
  const to = `${e.audience.name} (${e.audience.size})`;
  const when = (iso: string) =>
    new Date(iso).toLocaleString("en-GB", {
      weekday: "short",
      day: "numeric",
      month: "short",
      timeZone: "Africa/Nairobi",
    });
  if (e.reminder.status === "sent" && e.reminder.sent_at)
    return `Reminder sent to ${to} · ${when(e.reminder.sent_at)}`;
  return `Reminder scheduled for ${to} · ${e.reminder.scheduled_for ? when(e.reminder.scheduled_for) : ""}`;
}

function EventCard({ e, onEdit }: { e: EventItem; onEdit: () => void }) {
  const { me } = useAuth();
  const canSeeMessages = hasAny(me, ["messages.send"]);
  const qc = useQueryClient();
  const p = eventParts(e.starts_at, e.ends_at);
  const [error, setError] = useState<string | null>(null);
  const remind = useMutation({
    mutationFn: (cancel: boolean) =>
      api<EventItem>(`/api/v1/events/${e.id}/reminder`, {
        method: cancel ? "DELETE" : "POST",
        json: cancel ? undefined : {},
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: dk.allEvents }),
    onError: (err) =>
      setError(err instanceof ApiError ? err.message : "Could not save the reminder."),
  });
  const [openedAt] = useState(() => Date.now());
  const upcoming = new Date(e.starts_at).getTime() > openedAt;
  return (
    <li className="border-border bg-surface flex flex-col gap-3 rounded-2xl border p-4 shadow-sm">
      <div className="flex items-start gap-4">
        <span
          className="bg-primary text-primary-foreground flex size-16 shrink-0 flex-col items-center justify-center rounded-xl leading-none"
          aria-hidden="true"
        >
          <span className="text-accent text-sm font-bold">{p.weekdayShort}</span>
          <span className="text-3xl font-bold">{p.day}</span>
        </span>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <h3 className="text-foreground text-xl font-bold">{e.title}</h3>
          <p className="text-muted-foreground text-base">
            <span className="sr-only">
              {p.weekday} {p.day} {p.month},{" "}
            </span>
            {[p.time, e.venue].filter(Boolean).join(" · ")}
          </p>
          <span className="bg-primary-soft text-primary self-start rounded-lg px-2 py-0.5 text-sm font-bold">
            {e.department_name ?? "Whole church"}
          </span>
          {e.description && <p className="text-foreground text-base">{e.description}</p>}
        </div>
        {e.can_manage && (
          <button
            type="button"
            onClick={onEdit}
            aria-label={`Edit ${e.title}`}
            className="border-border hover:bg-primary-soft flex size-12 shrink-0 items-center justify-center rounded-full border-2"
          >
            <Pencil className="size-5" aria-hidden="true" />
          </button>
        )}
      </div>
      {e.reminder.status !== "none" ? (
        <div
          className={cn(
            "flex flex-wrap items-center justify-between gap-2 rounded-xl px-4 py-3 text-base font-bold",
            e.reminder.status === "sent"
              ? "bg-success-soft text-success"
              : "bg-primary-soft text-primary",
          )}
        >
          <span className="flex items-center gap-2">
            {e.reminder.status === "sent" ? (
              <Check className="size-5" aria-hidden="true" />
            ) : (
              <Bell className="size-5" aria-hidden="true" />
            )}
            {reminderLine(e)}
          </span>
          {e.reminder.status === "scheduled" && e.can_manage && (
            <button
              type="button"
              onClick={() => remind.mutate(true)}
              disabled={remind.isPending}
              className="min-h-12 px-2 underline underline-offset-4"
            >
              Cancel
            </button>
          )}
          {e.reminder.status === "sent" && e.reminder.message_id && canSeeMessages && (
            <Link
              href={`/messages/${e.reminder.message_id}`}
              className="min-h-12 content-center px-2 underline underline-offset-4"
            >
              View delivery
            </Link>
          )}
        </div>
      ) : (
        e.can_manage &&
        upcoming && (
          <Button
            variant="outline"
            size="xl"
            className="h-auto py-3 whitespace-normal"
            onClick={() => remind.mutate(false)}
            disabled={remind.isPending}
          >
            Send reminder to {e.audience.name} ({e.audience.size})
          </Button>
        )
      )}
      <FormError message={error} />
    </li>
  );
}

type FormState = {
  title: string;
  department_id: string;
  date: string;
  time: string;
  end_time: string;
  venue: string;
  description: string;
};

function EventForm({
  list,
  editing,
  onDone,
  defaultDate,
}: {
  list: EventList;
  editing: EventItem | null;
  onDone: () => void;
  defaultDate: string;
}) {
  const qc = useQueryClient();
  const initial = useMemo<FormState>(() => {
    if (!editing) {
      return {
        title: "",
        department_id: list.can_add_church ? "" : (list.departments[0]?.id ?? ""),
        date: defaultDate,
        time: "18:00",
        end_time: "",
        venue: "",
        description: "",
      };
    }
    const start = eventParts(editing.starts_at);
    const hhmm = (iso: string) =>
      new Date(iso).toLocaleTimeString("en-GB", {
        hour: "2-digit",
        minute: "2-digit",
        timeZone: "Africa/Nairobi",
      });
    return {
      title: editing.title,
      department_id: editing.department_id ?? "",
      date: start.date,
      time: hhmm(editing.starts_at),
      end_time: editing.ends_at ? hhmm(editing.ends_at) : "",
      venue: editing.venue ?? "",
      description: editing.description ?? "",
    };
  }, [editing, list, defaultDate]);
  const [form, setForm] = useState<FormState>(initial);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof FormState) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  const done = () => {
    void qc.invalidateQueries({ queryKey: dk.allEvents });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
    onDone();
  };
  const fail = (e: unknown) =>
    setError(e instanceof ApiError ? e.message : "Could not save the event.");
  const save = useMutation({
    mutationFn: () => {
      const body = {
        ...form,
        department_id: form.department_id || null,
        end_time: form.end_time || null,
        venue: form.venue || null,
        description: form.description || null,
      };
      return editing
        ? api(`/api/v1/events/${editing.id}`, { method: "PATCH", json: body })
        : api("/api/v1/events", { method: "POST", json: body });
    },
    onSuccess: done,
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: () => api(`/api/v1/events/${editing?.id}`, { method: "DELETE" }),
    onSuccess: done,
    onError: fail,
  });
  return (
    <SectionCard title={editing ? "Edit event" : "Add event"} id="event-form">
      <form
        className="flex flex-col gap-4"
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
              maxLength={120}
              value={form.title}
              onChange={set("title")}
            />
          )}
        </Field>
        <Field label="For">
          {(p) => (
            <SelectInput {...p} value={form.department_id} onChange={set("department_id")}>
              {list.can_add_church && <option value="">Whole church</option>}
              {list.departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </SelectInput>
          )}
        </Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Field label="Date">
            {(p) => (
              <TextInput {...p} type="date" required value={form.date} onChange={set("date")} />
            )}
          </Field>
          <Field label="Starts">
            {(p) => (
              <TextInput {...p} type="time" required value={form.time} onChange={set("time")} />
            )}
          </Field>
          <Field label="Ends (optional)">
            {(p) => (
              <TextInput {...p} type="time" value={form.end_time} onChange={set("end_time")} />
            )}
          </Field>
        </div>
        <Field label="Venue (optional)">
          {(p) => <TextInput {...p} maxLength={120} value={form.venue} onChange={set("venue")} />}
        </Field>
        <Field label="Description (optional)">
          {(p) => (
            <textarea
              {...p}
              maxLength={2000}
              rows={3}
              value={form.description}
              onChange={set("description")}
              className="border-border bg-surface text-foreground focus-visible:border-primary min-h-24 w-full rounded-xl border-2 px-4 py-3 text-base"
            />
          )}
        </Field>
        <FormError message={error} />
        <div className="flex flex-wrap gap-2">
          <Button type="submit" size="xl" disabled={save.isPending}>
            {editing ? "Save changes" : "Add event"}
          </Button>
          <Button type="button" variant="ghost" size="xl" onClick={onDone}>
            Cancel
          </Button>
          {editing && (
            <Button
              type="button"
              variant="ghost"
              size="xl"
              className="text-error ml-auto"
              disabled={remove.isPending}
              onClick={() => {
                if (window.confirm(`Delete "${editing.title}"?`)) remove.mutate();
              }}
            >
              Delete
            </Button>
          )}
        </div>
      </form>
    </SectionCard>
  );
}

function EventsBody() {
  const [month, setMonth] = useState(() => nairobiToday().slice(0, 7));
  const [selected, setSelected] = useState<string | null>(null);
  const [form, setForm] = useState<{ editing: EventItem | null } | null>(null);
  const q = useEvents(month);
  const today = nairobiToday();
  const items = q.data?.items ?? [];
  const shown = selected
    ? items.filter((e) => eventParts(e.starts_at).date === selected)
    : month === today.slice(0, 7)
      ? items.filter((e) => eventParts(e.starts_at, e.ends_at).date >= today)
      : items;
  const heading = selected
    ? new Date(`${selected}T12:00:00Z`).toLocaleDateString("en-GB", {
        weekday: "long",
        day: "numeric",
        month: "long",
        timeZone: "UTC",
      })
    : month === today.slice(0, 7)
      ? "Upcoming this month"
      : monthName(`${month}-01`, true);

  return (
    <>
      <PageHeader
        title="Events"
        action={
          q.data?.can_add &&
          !form && (
            <Button size="xl" onClick={() => setForm({ editing: null })}>
              <Plus className="size-5" aria-hidden="true" /> Add event
            </Button>
          )
        }
      />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,26rem)_1fr] lg:items-start lg:gap-6">
        <Calendar
          month={month}
          onMonth={(m) => {
            setMonth(m);
            setSelected(null);
          }}
          events={items}
          selected={selected}
          onSelect={setSelected}
        />
        <div className="flex flex-col gap-4">
          {form && q.data && (
            <EventForm
              key={form.editing?.id ?? "new"}
              list={q.data}
              editing={form.editing}
              defaultDate={selected ?? (month === today.slice(0, 7) ? today : `${month}-01`)}
              onDone={() => setForm(null)}
            />
          )}
          <h2 className="text-primary text-2xl font-bold">{heading}</h2>
          {q.error ? (
            <FormError message="The calendar could not be loaded." />
          ) : !q.data ? (
            <SectionCardSkeleton rows={3} />
          ) : shown.length === 0 ? (
            <Notice>
              {selected ? "No events on this day." : "No events on the calendar."}
              {q.data.can_add && " Use “Add event” to put one on."}
            </Notice>
          ) : (
            <ul className="flex flex-col gap-4">
              {shown.map((e) => (
                <EventCard
                  key={e.id}
                  e={e}
                  onEdit={() => {
                    setForm({ editing: e });
                    window.scrollTo({ top: 0, behavior: "smooth" });
                  }}
                />
              ))}
            </ul>
          )}
        </div>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <RequireNav nav="events">
      <EventsBody />
    </RequireNav>
  );
}
