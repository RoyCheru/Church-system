"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Camera, Check, Search } from "lucide-react";
import { useMemo, useRef, useState } from "react";

import { FormError, Notice, TextInput } from "@/components/church/form";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { MemberAvatar } from "@/components/members/member-bits";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import type { MemberStatus } from "@/lib/api/types";
import {
  ak,
  readRegisterPhoto,
  saveServiceBackfill,
  useServiceBackfill,
  type BackfillPerson,
  type PhotoLine,
} from "@/lib/attendance/queries";
import { nameKey } from "@/lib/gate/db";
import { cn } from "@/lib/utils";

function Row({
  person,
  ticked,
  locked,
  onToggle,
}: {
  person: BackfillPerson;
  ticked: boolean;
  locked: boolean;
  onToggle: () => void;
}) {
  return (
    <li
      aria-label={person.full_name}
      className={cn(
        "bg-surface flex min-h-20 items-center gap-3 rounded-2xl border px-3 py-2",
        ticked ? "border-success/40" : "border-border",
      )}
    >
      <MemberAvatar
        name={person.full_name}
        category={person.category}
        status={person.status === "inactive" ? undefined : (person.status as MemberStatus)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-lg font-bold">{person.full_name}</span>
        <span className="text-muted-foreground truncate text-base">
          {[person.status === "visitor" ? "Visitor" : null, person.location]
            .filter(Boolean)
            .join(" · ") || " "}
        </span>
      </div>
      {locked ? (
        <span className="text-success flex min-h-12 items-center gap-1 px-2 text-base font-bold">
          <Check className="size-5" aria-hidden="true" /> At the gate
        </span>
      ) : (
        <label className="flex min-h-12 shrink-0 cursor-pointer items-center gap-2 rounded-xl px-2 text-base font-bold">
          <input
            type="checkbox"
            className="accent-primary size-7"
            checked={ticked}
            onChange={onToggle}
            aria-label={`Present: ${person.full_name}`}
          />
          Present
        </label>
      )}
    </li>
  );
}

function PhotoReview({
  lines,
  onApply,
  onClose,
}: {
  lines: PhotoLine[];
  onApply: (ids: string[]) => void;
  onClose: () => void;
}) {
  const matched = lines.filter((l) => l.match);
  const [chosen, setChosen] = useState<Set<string>>(new Set(matched.map((l) => l.match!.id)));
  const missing = lines.filter((l) => !l.match && l.written);
  return (
    <section
      aria-label="From the photo"
      className="border-border bg-muted/40 flex flex-col gap-3 rounded-2xl border-2 p-4"
    >
      <h3 className="text-lg font-bold">From the photo: check before ticking</h3>
      {matched.length === 0 && <p className="text-base">Nobody on the page was found.</p>}
      <ul className="flex flex-col gap-1">
        {matched.map((l, i) => {
          const id = l.match!.id;
          return (
            <li key={`${id}-${i}`}>
              <label className="flex min-h-12 items-center gap-3 text-base">
                <input
                  type="checkbox"
                  className="accent-primary size-6"
                  checked={chosen.has(id)}
                  onChange={() =>
                    setChosen((s) => {
                      const n = new Set(s);
                      if (n.has(id)) n.delete(id);
                      else n.add(id);
                      return n;
                    })
                  }
                />
                <span>
                  <span className="font-bold">{l.match!.full_name}</span>
                  {l.written && l.written !== l.match!.full_name && (
                    <span className="text-muted-foreground"> · written “{l.written}”</span>
                  )}
                </span>
              </label>
            </li>
          );
        })}
      </ul>
      {missing.length > 0 && (
        <p className="text-muted-foreground text-base">
          Not found in the records: {missing.map((l) => l.written).join(", ")}. Add them as visitors
          first if they were there.
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button size="touch" onClick={() => onApply([...chosen])} disabled={chosen.size === 0}>
          Tick {chosen.size} {chosen.size === 1 ? "person" : "people"}
        </Button>
        <Button variant="ghost" size="touch" onClick={onClose}>
          Close
        </Button>
      </div>
    </section>
  );
}

/** Record who was at a past Sunday service (R-50 B, ADR-052). Online only. */
export function RecordAttendance({ serviceId }: { serviceId: string }) {
  const qc = useQueryClient();
  const q = useServiceBackfill(serviceId, true);
  const [changes, setChanges] = useState<Record<string, boolean>>({});
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [reading, setReading] = useState(false);
  const [lines, setLines] = useState<PhotoLine[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);

  const people = useMemo(() => q.data?.people ?? [], [q.data]);
  const shown = useMemo(() => {
    const key = nameKey(search);
    if (key.length < 2) return people;
    return people.filter((p) => nameKey(p.full_name).includes(key));
  }, [people, search]);

  if (q.error) {
    return <FormError message={q.error instanceof ApiError ? q.error.message : "Not loaded."} />;
  }
  if (!q.data) return <SectionCardSkeleton rows={6} />;
  if (!q.data.editable) {
    return (
      <Notice tone="warning">
        This Sunday is outside the window for recording past attendance.
      </Notice>
    );
  }
  const ticked = (p: BackfillPerson) => changes[p.id] ?? p.present;
  const present = people.filter(ticked);
  const dirty = Object.entries(changes).some(
    ([id, v]) => people.find((p) => p.id === id)?.present !== v,
  );

  const save = () => {
    setBusy(true);
    setError(null);
    saveServiceBackfill(
      serviceId,
      present.map((p) => p.id),
    )
      .then((res) => {
        setChanges({});
        qc.setQueryData(ak.backfill(serviceId), res);
        void qc.invalidateQueries({ queryKey: ak.all });
        void qc.invalidateQueries({ queryKey: ["dashboard"] });
        const s = res.saved ?? { added: 0, removed: 0 };
        setNotice(`Saved: ${s.added} added, ${s.removed} removed.`);
      })
      .catch((e) => setError(e instanceof ApiError ? e.message : "Could not save."))
      .finally(() => setBusy(false));
  };

  const readPhoto = (f: File) => {
    setReading(true);
    setError(null);
    readRegisterPhoto(serviceId, f)
      .then((res) => setLines(res.lines))
      .catch((e) => setError(e instanceof ApiError ? e.message : "The photo could not be read."))
      .finally(() => setReading(false));
  };

  return (
    <div className="flex flex-col gap-4 pb-28 lg:pb-4">
      <p className="text-muted-foreground text-base">
        Tick who was there. People checked in at the gate are already ticked.
      </p>
      {notice && <Notice tone="success">{notice}</Notice>}
      <div className="flex flex-wrap gap-2">
        <input
          ref={file}
          type="file"
          accept="image/*"
          className="sr-only"
          aria-label="Photo of the paper register"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) readPhoto(f);
            e.target.value = "";
          }}
        />
        <Button
          variant="outline"
          size="touch"
          disabled={reading}
          onClick={() => file.current?.click()}
        >
          <Camera className="size-5" aria-hidden="true" />
          {reading ? "Reading the photo…" : "Pre-fill from a photo"}
        </Button>
      </div>
      {lines && (
        <PhotoReview
          lines={lines}
          onClose={() => setLines(null)}
          onApply={(ids) => {
            setChanges((c) => ({ ...c, ...Object.fromEntries(ids.map((id) => [id, true])) }));
            setLines(null);
          }}
        />
      )}
      <div className="flex items-center gap-2">
        <Search className="text-muted-foreground size-5" aria-hidden="true" />
        <TextInput
          aria-label="Find a person"
          placeholder="Type a name"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      </div>
      <ul aria-label="People" className="flex flex-col gap-2">
        {shown.slice(0, 200).map((p) => (
          <Row
            key={p.id}
            person={p}
            ticked={ticked(p)}
            locked={p.present && p.method !== "backfill"}
            onToggle={() => setChanges((c) => ({ ...c, [p.id]: !ticked(p) }))}
          />
        ))}
      </ul>
      {shown.length > 200 && (
        <p className="text-muted-foreground text-base">Type a name to find more people.</p>
      )}
      <FormError message={error} />
      <div className="bg-background/95 fixed inset-x-0 bottom-[5.5rem] z-20 px-4 py-2 lg:static lg:bg-transparent lg:p-0">
        <Button size="xl" className="w-full" disabled={busy || !dirty} onClick={save}>
          Save · {present.length} present
        </Button>
      </div>
    </div>
  );
}
