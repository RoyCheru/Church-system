"use client";

import { ChevronLeft, Lock, Search, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Field, FormError, Notice, TextInput } from "@/components/church/form";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { SyncBadge } from "@/components/gate/gate-header";
import { MemberAvatar } from "@/components/members/member-bits";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import {
  gateDb,
  type AbsenceReason,
  type LocalMark,
  type MarkStatus,
  type OutsideGuest,
  type RosterPerson,
} from "@/lib/gate/db";
import { useLive, useMeetingsSync } from "@/lib/gate/hooks";
import {
  addGuestToRoster,
  addLockedOutsideGuest,
  convertOutsideGuest,
  loadRegister,
  removeLockedOutsideGuest,
  saveLockedEdits,
  searchGuests,
  type GuestHit,
  type LockedChange,
} from "@/lib/gate/meetings";
import {
  addOutsideGuest,
  markAllPresent,
  markIsComplete,
  removeOutsideGuest,
  setMark,
} from "@/lib/gate/outbox";
import { meetingWhen, outsideText, REASONS, registerCounts, STATUSES } from "@/lib/meetings/format";
import { cn } from "@/lib/utils";

type Draft = Pick<LocalMark, "status" | "absence_reason" | "note">;

function Tile({ n, label, tone }: { n: number; label: string; tone: "ok" | "warn" | "bad" }) {
  const tones = {
    ok: "bg-success-soft text-success",
    warn: "bg-warning-soft text-warning",
    bad: "bg-error-soft text-error",
  };
  return (
    <div className={cn("flex flex-1 flex-col items-center rounded-2xl px-2 py-3", tones[tone])}>
      <span className="text-3xl font-bold tabular-nums">{n}</span>
      <span className="text-center text-sm font-bold">{label}</span>
    </div>
  );
}

function StatusToggle({
  name,
  value,
  disabled,
  onChange,
}: {
  name: string;
  value: MarkStatus | undefined;
  disabled: boolean;
  onChange: (s: MarkStatus) => void;
}) {
  return (
    <div
      role="radiogroup"
      aria-label={`Attendance for ${name}`}
      className="bg-muted grid w-full shrink-0 grid-cols-3 rounded-xl p-1 sm:w-auto"
    >
      {STATUSES.map((s) => {
        const on = value === s.value;
        return (
          <button
            key={s.value}
            type="button"
            role="radio"
            aria-checked={on}
            disabled={disabled}
            onClick={() => onChange(s.value)}
            className={cn(
              "min-h-12 rounded-lg px-2.5 text-base font-bold sm:px-4",
              on && s.value === "present" && "bg-success text-white",
              on && s.value === "late" && "bg-warning text-white",
              on && s.value === "absent" && "bg-error text-white",
              !on && "text-primary",
              disabled && !on && "opacity-60",
            )}
          >
            {s.label}
          </button>
        );
      })}
    </div>
  );
}

function ReasonPicker({
  name,
  draft,
  disabled,
  onChange,
}: {
  name: string;
  draft: Draft;
  disabled: boolean;
  onChange: (reason: AbsenceReason, note: string | null) => void;
}) {
  const [note, setNote] = useState(draft.note ?? "");
  return (
    <div className="flex flex-col gap-2 pt-2">
      <span className="text-muted-foreground text-sm font-bold">Reason</span>
      <div
        role="radiogroup"
        aria-label={`Reason ${name} is absent`}
        className="flex flex-wrap gap-2"
      >
        {REASONS.map((r) => {
          const on = draft.absence_reason === r.value;
          return (
            <button
              key={r.value}
              type="button"
              role="radio"
              aria-checked={on}
              disabled={disabled}
              onClick={() => onChange(r.value, r.value === "other" ? note : null)}
              className={cn(
                "min-h-12 rounded-full border-2 px-4 text-base font-bold",
                on
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-surface",
              )}
            >
              {r.label}
            </button>
          );
        })}
      </div>
      {draft.absence_reason === "other" && (
        <Field label="Note (required for Other)">
          {(p) => (
            <TextInput
              {...p}
              value={note}
              maxLength={300}
              disabled={disabled}
              onChange={(e) => setNote(e.target.value)}
              onBlur={() => onChange("other", note)}
            />
          )}
        </Field>
      )}
    </div>
  );
}

function PersonCard({
  person,
  draft,
  disabled,
  onChange,
}: {
  person: RosterPerson;
  draft: Draft | undefined;
  disabled: boolean;
  onChange: (d: Draft) => void;
}) {
  const absent = draft?.status === "absent";
  const complete = draft ? markIsComplete(draft) : true;
  return (
    <li
      aria-label={person.full_name}
      className={cn(
        "bg-surface flex flex-col rounded-2xl border-2 px-3 py-3",
        absent && complete && "border-warning/60",
        absent && !complete && "border-error/60",
        !absent && "border-border",
      )}
    >
      <div className="flex flex-wrap items-center gap-3">
        <MemberAvatar name={person.full_name} category={person.category} />
        <div className="flex min-w-0 flex-1 basis-40 flex-col">
          <span className="text-lg font-bold">{person.full_name}</span>
          <span className="text-muted-foreground truncate text-base">
            {person.is_guest ? "Guest" : (person.role ?? " ")}
          </span>
        </div>
        <StatusToggle
          name={person.full_name}
          value={draft?.status}
          disabled={disabled}
          onChange={(status) =>
            onChange({
              status,
              absence_reason: status === "absent" ? (draft?.absence_reason ?? null) : null,
              note: status === "absent" ? (draft?.note ?? null) : null,
            })
          }
        />
      </div>
      {absent && draft && (
        <ReasonPicker
          name={person.full_name}
          draft={draft}
          disabled={disabled}
          onChange={(absence_reason, note) => onChange({ status: "absent", absence_reason, note })}
        />
      )}
    </li>
  );
}

function OutsideGuestForm({
  initialName,
  onAdd,
  onBack,
}: {
  initialName: string;
  onAdd: (name: string, note: string | null) => Promise<void>;
  onBack?: () => void;
}) {
  const [name, setName] = useState(initialName);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const clean = name.replace(/\s+/g, " ").trim();
  return (
    <form
      aria-label="Outside guest"
      className="flex flex-col gap-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (clean.length < 2) {
          setError("Write the guest's name.");
          return;
        }
        setBusy(true);
        setError(null);
        onAdd(clean, note.trim() || null)
          .catch((err) =>
            setError(err instanceof ApiError ? err.message : "Could not add the guest."),
          )
          .finally(() => setBusy(false));
      }}
    >
      <p className="text-muted-foreground text-base">
        Someone who is not in the church records. They are kept with this meeting only and are not
        counted in the register.
      </p>
      <Field label="Name">
        {(p) => (
          <TextInput
            {...p}
            autoFocus
            maxLength={120}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        )}
      </Field>
      <Field label="Note (optional)" hint="For example: guest speaker from Nakuru">
        {(p) => (
          <TextInput
            {...p}
            maxLength={200}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        )}
      </Field>
      <FormError message={error} />
      <Button type="submit" size="touch" disabled={busy || clean.length < 2}>
        Add outside guest
      </Button>
      {onBack && (
        <Button type="button" variant="ghost" size="touch" onClick={onBack}>
          Back to search
        </Button>
      )}
    </form>
  );
}

function AddGuest({
  meetingId,
  known,
  online,
  outsideOnly,
  onAdd,
  onAddOutside,
}: {
  meetingId: string;
  known: Set<string>;
  online: boolean;
  /** Offline, or a locked register being corrected: no search, outside guests only. */
  outsideOnly: boolean;
  onAdd: (g: GuestHit) => void;
  onAddOutside: (name: string, note: string | null) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [outside, setOutside] = useState(false);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<GuestHit[]>([]);
  const [searched, setSearched] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const searching = open && !outside && !outsideOnly && online;
  useEffect(() => {
    if (!searching || q.trim().length < 2) return;
    const t = window.setTimeout(() => {
      searchGuests(meetingId, q)
        .then((items) => {
          setHits(items);
          setSearched(q);
          setError(null);
        })
        .catch(() => setError("Could not search. Check your connection."));
    }, 300);
    return () => window.clearTimeout(t);
  }, [searching, q, meetingId]);
  const close = () => {
    setOpen(false);
    setOutside(false);
    setQ("");
    setHits([]);
    setSearched(null);
  };
  if (!open) {
    return (
      <Button variant="outline" size="touch" onClick={() => setOpen(true)}>
        <UserPlus className="size-5" aria-hidden="true" />
        {outsideOnly || !online ? "Add outside guest" : "Add guest"}
      </Button>
    );
  }
  const frame = (children: React.ReactNode) => (
    <section
      aria-label="Add guest"
      className="bg-surface border-border flex flex-col gap-3 rounded-2xl border-2 p-4"
    >
      {children}
      <Button variant="ghost" size="touch" onClick={close}>
        Done
      </Button>
    </section>
  );
  if (outside || outsideOnly || !online) {
    return frame(
      <>
        {!online && !outsideOnly && (
          <Notice tone="neutral">
            Offline: searching the church records needs a connection. You can still add an outside
            guest.
          </Notice>
        )}
        <OutsideGuestForm
          initialName={q.trim()}
          onAdd={async (name, note) => {
            await onAddOutside(name, note);
            close();
          }}
          onBack={outside && online && !outsideOnly ? () => setOutside(false) : undefined}
        />
      </>,
    );
  }
  const typed = q.trim().length >= 2;
  const shown = typed ? hits.filter((h) => !known.has(h.id)) : [];
  const nobody = typed && searched === q && shown.length === 0 && !error;
  return frame(
    <>
      <div className="flex items-center gap-2">
        <Search className="text-muted-foreground size-5" aria-hidden="true" />
        <TextInput
          autoFocus
          aria-label="Find a member or visitor"
          placeholder="Type a name"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      <FormError message={error} />
      {nobody && (
        <p role="status" className="text-base font-bold">
          Nobody by that name in the church records.
        </p>
      )}
      <ul className="flex flex-col gap-1">
        {shown.map((h) => (
          <li key={h.id} className="flex min-h-12 items-center justify-between gap-3">
            <span className="text-lg">
              {h.full_name}
              {h.location && (
                <span className="text-muted-foreground text-base"> · {h.location}</span>
              )}
            </span>
            <Button
              variant="outline"
              size="touch"
              aria-label={`Add ${h.full_name}`}
              onClick={() => {
                onAdd(h);
                close();
              }}
            >
              Add
            </Button>
          </li>
        ))}
      </ul>
      <Button
        variant={nobody ? "default" : "outline"}
        size="touch"
        className="h-auto py-2 whitespace-normal"
        onClick={() => setOutside(true)}
      >
        {typed
          ? `Add "${q.trim()}" as an outside guest`
          : "Not in the records? Add an outside guest"}
      </Button>
    </>,
  );
}

function OutsideGuestCard({
  guest,
  canRemove,
  canConvert,
  onRemove,
  onConvert,
}: {
  guest: OutsideGuest;
  canRemove: boolean;
  canConvert: boolean;
  onRemove: () => Promise<void>;
  onConvert: (d: { gender: "male" | "female"; age_group: "adult" | "child" }) => Promise<void>;
}) {
  const [converting, setConverting] = useState(false);
  const [gender, setGender] = useState<"male" | "female" | null>(null);
  const [age, setAge] = useState<"adult" | "child">("adult");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    fn()
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not save. Try again."))
      .finally(() => setBusy(false));
  };
  return (
    <li
      aria-label={guest.full_name}
      className="bg-surface border-border flex flex-col gap-3 rounded-2xl border-2 border-dashed px-3 py-3"
    >
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex min-w-0 flex-1 basis-40 flex-col">
          <span className="text-lg font-bold">{guest.full_name}</span>
          <span className="text-muted-foreground text-base">
            Outside guest{guest.note ? ` · ${guest.note}` : ""}
            {guest.pending ? " · not sent yet" : ""}
          </span>
        </div>
        {canConvert && !converting && !guest.pending && (
          <Button
            variant="outline"
            size="touch"
            disabled={busy}
            onClick={() => setConverting(true)}
          >
            Make visitor
          </Button>
        )}
        {canRemove && (
          <Button
            variant="ghost"
            size="touch"
            disabled={busy}
            aria-label={`Remove ${guest.full_name}`}
            onClick={() => run(onRemove)}
          >
            Remove
          </Button>
        )}
      </div>
      {converting && (
        <div className="flex flex-col gap-2">
          <p className="text-base">
            Add {guest.full_name} to the church records as a visitor, marked present at this
            meeting.
          </p>
          <div className="flex flex-wrap gap-2" role="group" aria-label="Gender">
            {(["male", "female"] as const).map((g) => (
              <Button
                key={g}
                variant={gender === g ? "default" : "outline"}
                size="touch"
                aria-pressed={gender === g}
                onClick={() => setGender(g)}
              >
                {g === "male" ? "Male" : "Female"}
              </Button>
            ))}
            {(["adult", "child"] as const).map((a) => (
              <Button
                key={a}
                variant={age === a ? "default" : "outline"}
                size="touch"
                aria-pressed={age === a}
                onClick={() => setAge(a)}
              >
                {a === "adult" ? "Adult" : "Child"}
              </Button>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              size="touch"
              disabled={busy || !gender}
              onClick={() => gender && run(() => onConvert({ gender, age_group: age }))}
            >
              Add as visitor
            </Button>
            <Button variant="ghost" size="touch" onClick={() => setConverting(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      <FormError message={error} />
    </li>
  );
}

export function MeetingRegister({ meetingId }: { meetingId: string }) {
  const router = useRouter();
  const sync = useMeetingsSync(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [changes, setChanges] = useState<Record<string, Draft>>({});
  const [editNote, setEditNote] = useState("");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const meeting = useLive(() => gateDb().meetings.get(meetingId), [meetingId], undefined);
  const marks = useLive(
    () => gateDb().marks.where("meeting_id").equals(meetingId).toArray(),
    [meetingId],
    [] as LocalMark[],
  );
  const queued = useLive(
    () =>
      gateDb()
        .outbox.filter(
          (e) =>
            (e.item.kind === "meeting_mark" ||
              e.item.kind === "meeting_guest" ||
              e.item.kind === "meeting_guest_remove") &&
            e.item.meeting_id === meetingId,
        )
        .count(),
    [meetingId],
    0,
  );

  useEffect(() => {
    let alive = true;
    loadRegister(meetingId)
      .catch((e) => {
        if (!alive) return;
        if (e instanceof ApiError && e.status === 404) setLoadError("not_found");
        else if (!(e instanceof ApiError && e.status === 0)) setLoadError("failed");
      })
      .finally(() => alive && setLoaded(true));
    return () => {
      alive = false;
    };
  }, [meetingId]);

  const byMember = useMemo(() => new Map(marks.map((m) => [m.member_id, m])), [marks]);
  const people = useMemo(() => meeting?.people ?? [], [meeting]);
  const outsiders = useMemo(() => meeting?.outside_guests ?? [], [meeting]);
  const counts = useMemo(
    () =>
      registerCounts(
        people.flatMap((p) => {
          const change = changes[p.id];
          const m = byMember.get(p.id);
          return change ? [{ ...(m as LocalMark), ...change }] : m ? [m] : [];
        }),
        people.length,
      ),
    [people, byMember, changes],
  );

  if (!meeting) {
    if (!loaded) return <SectionCardSkeleton rows={6} />;
    return (
      <Notice tone="warning">
        {loadError === "not_found"
          ? "This meeting was not found, or is outside your departments."
          : "This register isn't on this phone yet. Open it once while online."}
      </Notice>
    );
  }

  const locked = meeting.locked || new Date(meeting.locks_at) <= new Date();
  const readOnly = locked && !editing;
  const draftOf = (id: string): Draft | undefined => changes[id] ?? byMember.get(id);
  const unmarked = people.filter((p) => !byMember.has(p.id)).map((p) => p.id);
  const lockedNote = (): string => {
    const note = editNote.trim();
    if (!note) throw new ApiError(400, "note_required", "Write why you are changing it first.");
    return note;
  };
  const addOutside = async (name: string, note: string | null) => {
    if (editing) {
      await addLockedOutsideGuest(meeting.id, { full_name: name, note }, lockedNote());
      return;
    }
    await addOutsideGuest(meeting.id, name, note);
  };
  const removeOutside = async (g: OutsideGuest) => {
    if (editing) {
      await removeLockedOutsideGuest(g.id, lockedNote());
      return;
    }
    await removeOutsideGuest(meeting.id, g.id);
  };

  const change = (person: RosterPerson, d: Draft) => {
    if (editing) {
      setChanges((c) => ({ ...c, [person.id]: d }));
      return;
    }
    void setMark(meeting.id, person.id, { ...d, is_guest: person.is_guest });
  };

  const save = async () => {
    setSaveError(null);
    if (editing) {
      const list: LockedChange[] = Object.entries(changes).map(([member_id, d]) => ({
        member_id,
        status: d.status,
        absence_reason: d.status === "absent" ? d.absence_reason : null,
        note: d.note,
      }));
      if (list.some((c) => !markIsComplete(c))) {
        setSaveError("Choose a reason for every absence.");
        return;
      }
      setSaving(true);
      try {
        await saveLockedEdits(meeting.id, list, editNote.trim());
        setChanges({});
        setEditNote("");
        setEditing(false);
      } catch (e) {
        setSaveError(e instanceof ApiError ? e.message : "Could not save the changes.");
      } finally {
        setSaving(false);
      }
      return;
    }
    await sync.syncNow();
    router.push("/meetings");
  };

  const leaders = meeting.department.leaders;
  const path = meeting.department.path;
  return (
    <div className="flex flex-col gap-4 pb-32 lg:pb-8">
      <section
        aria-label="Department register"
        className="bg-primary text-primary-foreground flex flex-col gap-4 rounded-3xl px-5 pt-5 pb-6"
      >
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <Link
              href="/meetings"
              aria-label="Back to meetings"
              className="flex size-12 items-center justify-center rounded-full bg-white/10"
            >
              <ChevronLeft className="size-6" aria-hidden="true" />
            </Link>
            <span className="text-accent text-sm font-bold tracking-widest uppercase">
              Department register
            </span>
          </div>
          <SyncBadge
            reachable={sync.reachable}
            pending={queued}
            syncing={sync.syncing}
            onSync={() => void sync.syncNow()}
          />
        </div>
        <div className="flex flex-col gap-1 rounded-2xl border border-white/20 bg-white/5 px-4 py-3">
          {path.length > 1 && (
            <span className="text-base text-white/80">{path.slice(0, -1).join(" › ")} ›</span>
          )}
          <h1 className="font-serif text-2xl leading-tight font-bold sm:text-3xl">
            {meeting.department.name}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span className="rounded-xl bg-white/10 px-3 py-2 text-base font-bold">
            {meeting.title} · {meetingWhen(meeting.starts_at)}
          </span>
          {leaders.length > 0 && (
            <span className="text-base text-white/85">Leader: {leaders.join(", ")}</span>
          )}
        </div>
      </section>

      {sync.problems.length > 0 && (
        <div role="alert" className="border-error/40 bg-error-soft rounded-xl border-2 p-4">
          <ul className="text-error text-base font-bold">
            {sync.problems.map((p, i) => (
              <li key={i}>
                {p.name}: {p.reason}
              </li>
            ))}
          </ul>
          <Button variant="outline" size="touch" onClick={sync.dismissProblems}>
            OK
          </Button>
        </div>
      )}

      {locked && (
        <Notice tone="warning">
          <span className="flex items-center gap-2 font-bold">
            <Lock className="size-5" aria-hidden="true" />
            Locked since {meetingWhen(meeting.locks_at)}.
          </span>
          {meeting.can_manage
            ? editing
              ? " Changes need a note and are recorded."
              : " You can still correct it with a note."
            : " Ask someone who manages meetings to correct it."}
        </Notice>
      )}

      <div className="flex gap-2" aria-label="Register counts">
        <Tile n={counts.came} label="Present" tone="ok" />
        <Tile n={counts.absentWithReason} label="Absent · reason" tone="warn" />
        <Tile n={counts.needsReason} label="No reason" tone="bad" />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold">
          {people.length} {people.length === 1 ? "person" : "people"}
          {counts.late > 0 && (
            <span className="text-muted-foreground font-normal"> · {counts.late} late</span>
          )}
          {outsiders.length > 0 && (
            <span className="text-muted-foreground font-normal">
              {outsideText(outsiders.length)}
            </span>
          )}
        </h2>
        {!locked && (
          <Button
            variant="outline"
            size="touch"
            disabled={unmarked.length === 0}
            onClick={() => void markAllPresent(meeting.id, unmarked)}
          >
            Mark all present
          </Button>
        )}
        {locked && meeting.can_manage && !editing && (
          <Button variant="outline" size="touch" onClick={() => setEditing(true)}>
            Edit with a note
          </Button>
        )}
      </div>

      <ul aria-label="Register" className="flex flex-col gap-3">
        {people.map((p) => (
          <PersonCard
            key={p.id}
            person={p}
            draft={draftOf(p.id)}
            disabled={readOnly}
            onChange={(d) => change(p, d)}
          />
        ))}
      </ul>

      {outsiders.length > 0 && (
        <section aria-label="Outside guests" className="flex flex-col gap-3">
          <h2 className="text-lg font-bold">
            Outside guests · {outsiders.length}
            <span className="text-muted-foreground block text-base font-normal">
              Not in the church records. Not counted in the register.
            </span>
          </h2>
          <ul className="flex flex-col gap-3">
            {outsiders.map((g) => (
              <OutsideGuestCard
                key={g.id}
                guest={g}
                canRemove={!locked || editing}
                canConvert={Boolean(meeting.can_convert_guests) && sync.reachable}
                onRemove={() => removeOutside(g)}
                onConvert={async (d) => {
                  await sync.syncNow();
                  await convertOutsideGuest(g.id, d);
                }}
              />
            ))}
          </ul>
        </section>
      )}

      {(!locked || editing) && (
        <AddGuest
          meetingId={meeting.id}
          known={new Set(people.map((p) => p.id))}
          online={sync.reachable}
          outsideOnly={editing}
          onAdd={(g) =>
            void addGuestToRoster(meeting.id, g).then(() =>
              setMark(meeting.id, g.id, { status: "present", is_guest: true }),
            )
          }
          onAddOutside={addOutside}
        />
      )}

      {editing && (
        <section
          aria-label="Correction note"
          className="bg-surface border-border flex flex-col gap-3 rounded-2xl border-2 p-4"
        >
          <Field label="Why are you changing a locked register?">
            {(p) => (
              <TextInput
                {...p}
                value={editNote}
                maxLength={500}
                onChange={(e) => setEditNote(e.target.value)}
              />
            )}
          </Field>
          <Button
            variant="ghost"
            size="touch"
            onClick={() => {
              setEditing(false);
              setChanges({});
              setSaveError(null);
            }}
          >
            Cancel changes
          </Button>
        </section>
      )}
      <FormError message={saveError} />

      {(!locked || editing) && (
        <div className="bg-background/95 fixed inset-x-0 bottom-[5.5rem] z-20 px-4 py-2 lg:static lg:bg-transparent lg:p-0">
          <Button
            size="xl"
            className="w-full"
            disabled={
              saving ||
              (!editing && counts.needsReason > 0) ||
              (editing && (Object.keys(changes).length === 0 || !editNote.trim()))
            }
            onClick={() => void save()}
          >
            {editing
              ? "Save changes"
              : counts.needsReason > 0
                ? `Pick a reason for ${counts.needsReason} absent`
                : `Save register · ${counts.came} of ${counts.total} present${outsideText(outsiders.length)}`}
          </Button>
          {!editing && !sync.reachable && (
            <p className="text-muted-foreground mt-1 text-center text-sm">
              Saved on this phone. It syncs when you&apos;re back online.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
