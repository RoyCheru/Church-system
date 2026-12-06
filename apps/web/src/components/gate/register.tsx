"use client";

import { Plus, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Field, FormError, Notice, TextInput } from "@/components/church/form";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import { gateDb, getMeta, setMeta, type GatePerson } from "@/lib/gate/db";
import { useGateSync, useLive } from "@/lib/gate/hooks";
import { addVisitor, checkIn, undoCheckIn, type NewVisitor } from "@/lib/gate/outbox";
import {
  cachedToday,
  fetchToday,
  syncOutbox,
  type GateService,
  type TodayView,
} from "@/lib/gate/remote";
import { RESULT_LIMIT, countCheckins, isPhoneQuery, searchPeople } from "@/lib/gate/search";
import { cn } from "@/lib/utils";

import { GateHeader, SyncBadge } from "./gate-header";
import { PersonRow } from "./person-row";
import { SummaryCard, type ServiceSummary } from "./summary";
import { VisitorForm } from "./visitor-form";

function dayLabel(date: string): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" }).format(
    new Date(`${date}T12:00:00`),
  );
}

function StartService({ onStarted }: { onStarted: (s: GateService) => void }) {
  const [title, setTitle] = useState("Sunday Service");
  const [time, setTime] = useState(() =>
    new Intl.DateTimeFormat("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "Africa/Nairobi",
    }).format(new Date()),
  );
  const [error, setError] = useState<string | null>(null);
  return (
    <section className="bg-surface border-border flex flex-col gap-4 rounded-2xl border p-5">
      <h2 className="text-xl font-bold">No service today yet</h2>
      <p className="text-muted-foreground text-base">
        Start one to open the register. Sunday services appear on their own.
      </p>
      <Field label="Service name">
        {(p) => <TextInput {...p} value={title} onChange={(e) => setTitle(e.target.value)} />}
      </Field>
      <Field label="Start time">
        {(p) => (
          <TextInput {...p} type="time" value={time} onChange={(e) => setTime(e.target.value)} />
        )}
      </Field>
      <FormError message={error} />
      <Button
        size="xl"
        onClick={() => {
          setError(null);
          api<GateService>("/api/v1/services", {
            method: "POST",
            json: { title, start_time: time },
          })
            .then(onStarted)
            .catch((e: unknown) =>
              setError(e instanceof ApiError ? e.message : "Could not start the service."),
            );
        }}
      >
        Start service
      </Button>
    </section>
  );
}

type Tab = "waiting" | "in";

export function GateRegister() {
  const [today, setToday] = useState<TodayView | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [serviceId, setServiceId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [tab, setTab] = useState<Tab>("waiting");
  const [showAll, setShowAll] = useState(false);
  const [visitorOpen, setVisitorOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [closing, setClosing] = useState<"idle" | "confirm" | "busy">("idle");
  const [summary, setSummary] = useState<ServiceSummary | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [remoteHits, setRemoteHits] = useState<{ q: string; items: GatePerson[] } | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const loadToday = useCallback(async () => {
    try {
      setToday(await fetchToday());
      setLoadError(null);
    } catch (e) {
      const cached = await cachedToday();
      if (cached) setToday(cached);
      else
        setLoadError(
          e instanceof ApiError && e.status === 0
            ? "No connection, and today's service isn't on this phone yet. Connect once to download it."
            : e instanceof Error
              ? e.message
              : "Could not load today's service.",
        );
    }
  }, []);

  useEffect(() => {
    // Fetching today's services from the server (or this phone's copy) on open.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadToday();
  }, [loadToday]);

  // Pick a service: the one used last on this phone today, else the first open one.
  useEffect(() => {
    if (!today || serviceId) return;
    void getMeta<string>("service_id").then((saved) => {
      const ids = today.services.map((s) => s.id);
      const open = today.services.find((s) => s.status === "open");
      setServiceId(
        saved && ids.includes(saved) ? saved : ((open ?? today.services[0])?.id ?? null),
      );
    });
  }, [today, serviceId]);

  const service = today?.services.find((s) => s.id === serviceId) ?? null;
  const sync = useGateSync(serviceId, Boolean(service));

  const people = useLive(() => gateDb().people.toArray(), [], [] as GatePerson[]);
  const checkins = useLive(
    () =>
      gateDb()
        .checkins.where("service_id")
        .equals(serviceId ?? "")
        .toArray(),
    [serviceId],
    [],
  );
  const pending = useLive(() => gateDb().outbox.count(), [], 0);

  const byId = useMemo(() => new Map(people.map((p) => [p.id, p])), [people]);
  const checkinOf = useMemo(() => new Map(checkins.map((c) => [c.member_id, c])), [checkins]);
  const counts = useMemo(() => countCheckins(checkins, byId), [checkins, byId]);
  const waiting = useMemo(
    () => people.reduce((n, p) => n + (checkinOf.has(p.id) ? 0 : 1), 0),
    [people, checkinOf],
  );

  // Long phone numbers: ask the server too (the phone only knows the last 3 digits).
  const wantsRemote = isPhoneQuery(query) && query.replace(/\D/g, "").length >= 4 && sync.reachable;
  useEffect(() => {
    if (!wantsRemote) return;
    const q = query;
    const timer = window.setTimeout(() => {
      api<{ items: GatePerson[] }>(`/api/v1/gate/search?q=${encodeURIComponent(q)}`)
        .then((r) => setRemoteHits({ q, items: r.items }))
        .catch(() => undefined);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [query, wantsRemote]);
  const remote = wantsRemote && remoteHits?.q === query ? remoteHits.items : null;

  const list = useMemo(() => {
    if (query.trim()) {
      if (remote) return remote.map((r) => byId.get(r.id) ?? r);
      return searchPeople(people, query);
    }
    if (tab === "in") {
      return checkins
        .slice()
        .sort((a, b) => b.at.localeCompare(a.at))
        .map((c) => byId.get(c.member_id))
        .filter((p): p is GatePerson => Boolean(p));
    }
    return people
      .filter((p) => !checkinOf.has(p.id))
      .sort((a, b) => a.full_name.localeCompare(b.full_name));
  }, [query, remote, people, tab, checkins, byId, checkinOf]);

  const shown = showAll || query.trim() ? list : list.slice(0, RESULT_LIMIT);
  const closed = service?.status === "closed";

  const afterTap = () => {
    setActionError(null);
    // Send soon, so the other ushers see it; the phone is already up to date.
    window.setTimeout(() => void sync.syncNow(), 300);
  };

  const present = async (p: GatePerson) => {
    if (!service) return;
    await checkIn(service.id, p.id);
    setNotice(`${p.full_name} checked in.`);
    if (query) {
      setQuery("");
      searchRef.current?.focus();
    }
    afterTap();
  };

  const undo = async (p: GatePerson) => {
    if (!service) return;
    await undoCheckIn(service.id, p.id);
    setNotice(`${p.full_name}'s check-in removed.`);
    afterTap();
  };

  const saveVisitor = async (v: NewVisitor) => {
    if (!service) return;
    const person = await addVisitor(service.id, v);
    setVisitorOpen(false);
    setNotice(`${person.full_name} added as a visitor and checked in.`);
    afterTap();
  };

  const closeRegister = async () => {
    if (!service) return;
    setClosing("busy");
    setActionError(null);
    try {
      await syncOutbox(); // everything recorded here goes in before the close
      const s = await api<ServiceSummary>(`/api/v1/services/${service.id}/close`, {
        method: "POST",
      });
      setSummary(s);
      await loadToday();
    } catch (e) {
      setActionError(
        e instanceof ApiError && e.status === 0
          ? "Closing needs a connection. Check-ins are safe on this phone; close when you're back online."
          : e instanceof Error
            ? e.message
            : "Could not close the register.",
      );
    } finally {
      setClosing("idle");
    }
  };

  const viewSummary = async () => {
    if (!service) return;
    try {
      setSummary(await api<ServiceSummary>(`/api/v1/services/${service.id}/summary`));
    } catch (e) {
      setActionError(e instanceof Error ? e.message : "Could not load the summary.");
    }
  };

  if (loadError) {
    return (
      <div className="flex flex-col gap-4">
        <Notice tone="warning">{loadError}</Notice>
        <Button size="xl" onClick={() => void loadToday()}>
          Try again
        </Button>
      </div>
    );
  }
  if (!today) {
    return <p className="text-muted-foreground text-lg">Opening the register…</p>;
  }
  if (today.services.length === 0) {
    return (
      <StartService
        onStarted={(s) => {
          setServiceId(s.id);
          void setMeta("service_id", s.id);
          void loadToday();
        }}
      />
    );
  }
  if (!service) return null;

  const badge = (
    <SyncBadge
      reachable={sync.reachable}
      pending={pending}
      syncing={sync.syncing}
      onSync={() => void sync.syncNow()}
    />
  );

  return (
    <div className="flex flex-col gap-4 pb-32 lg:pb-8">
      <GateHeader
        title={`${service.title} · ${dayLabel(service.date)}`}
        counts={counts}
        badge={badge}
        extra={
          today.services.length > 1 && (
            <div role="group" aria-label="Service" className="flex flex-wrap gap-2">
              {today.services.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  aria-pressed={s.id === service.id}
                  onClick={() => {
                    setServiceId(s.id);
                    void setMeta("service_id", s.id);
                  }}
                  className={cn(
                    "min-h-12 rounded-full px-4 text-base font-bold",
                    s.id === service.id
                      ? "bg-accent text-accent-foreground"
                      : "bg-white/15 text-white",
                  )}
                >
                  {s.start_time} {s.title}
                </button>
              ))}
            </div>
          )
        }
      />

      {sync.problems.length > 0 && (
        <div
          role="alert"
          className="border-warning/40 bg-warning-soft text-warning flex flex-col gap-2 rounded-xl border-2 p-4"
        >
          <p className="text-base font-bold">Not saved by the server:</p>
          <ul className="text-base">
            {sync.problems.map((p, i) => (
              <li key={i}>
                {p.name}: {p.reason}
              </li>
            ))}
          </ul>
          <Button
            variant="outline"
            size="touch"
            className="self-start"
            onClick={sync.dismissProblems}
          >
            OK
          </Button>
        </div>
      )}
      {closed && (
        <Notice>
          This register is closed. Corrections are made by the Secretary.{" "}
          <button
            type="button"
            className="min-h-12 font-bold underline"
            onClick={() => void viewSummary()}
          >
            View summary
          </button>
        </Notice>
      )}
      {summary && <SummaryCard summary={summary} />}

      {!closed && (
        <>
          <label className="border-primary bg-surface focus-within:ring-primary/30 flex min-h-16 items-center gap-3 rounded-2xl border-2 px-4 focus-within:ring-4">
            <Search className="text-muted-foreground size-6 shrink-0" aria-hidden="true" />
            <span className="sr-only">Search by name or phone</span>
            <input
              ref={searchRef}
              type="search"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setShowAll(false);
              }}
              placeholder="Type a name or phone number"
              autoComplete="off"
              className="min-w-0 flex-1 bg-transparent text-lg outline-none"
            />
          </label>
          {visitorOpen ? (
            <VisitorForm
              people={people}
              onSave={saveVisitor}
              onClose={() => setVisitorOpen(false)}
            />
          ) : (
            <button
              type="button"
              onClick={() => setVisitorOpen(true)}
              className="border-accent bg-accent/10 text-primary flex min-h-14 items-center justify-center gap-2 rounded-2xl border-2 border-dashed text-lg font-bold"
            >
              <Plus className="size-6" aria-hidden="true" /> New visitor
            </button>
          )}
        </>
      )}

      <p role="status" aria-live="polite" className="sr-only">
        {notice}
      </p>
      <FormError message={actionError} />

      {!query.trim() && (
        <div role="tablist" aria-label="Who" className="grid grid-cols-2 gap-2">
          {(
            [
              ["waiting", `Not yet arrived (${waiting})`],
              ["in", `Checked in (${checkins.length})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => {
                setTab(key);
                setShowAll(false);
              }}
              className={cn(
                "min-h-14 rounded-xl px-3 text-base font-bold sm:text-lg",
                tab === key ? "bg-primary text-primary-foreground" : "bg-primary-soft text-primary",
              )}
            >
              {label}
            </button>
          ))}
        </div>
      )}

      {people.length === 0 ? (
        <p className="text-muted-foreground text-lg">
          {sync.reachable
            ? "Downloading the list…"
            : "The list isn't on this phone yet. Connect once to download it."}
        </p>
      ) : shown.length === 0 ? (
        <p className="text-muted-foreground text-lg">
          {query.trim()
            ? "No one found. Check the spelling, or add them as a new visitor."
            : tab === "in"
              ? "No one checked in yet."
              : "Everyone is checked in."}
        </p>
      ) : (
        <ul
          aria-label={
            query.trim() ? "Search results" : tab === "in" ? "Checked in" : "Not yet arrived"
          }
          className="flex flex-col gap-2"
        >
          {shown.map((p) => (
            <PersonRow
              key={p.id}
              person={p}
              checkin={checkinOf.get(p.id)}
              disabled={closed}
              onPresent={() => void present(p)}
              onUndo={() => void undo(p)}
            />
          ))}
        </ul>
      )}
      {shown.length < list.length && (
        <Button variant="outline" size="xl" onClick={() => setShowAll(true)}>
          Show all {list.length}
        </Button>
      )}

      {!closed && (
        <div className="bg-background/95 fixed inset-x-0 bottom-[5.5rem] z-20 px-4 py-2 lg:static lg:p-0">
          {closing === "confirm" ? (
            <div className="flex flex-col gap-2 sm:flex-row">
              <Button
                variant="accent"
                size="xl"
                className="flex-1"
                onClick={() => void closeRegister()}
              >
                Yes, close the register
              </Button>
              <Button variant="outline" size="xl" onClick={() => setClosing("idle")}>
                Not yet
              </Button>
            </div>
          ) : (
            <Button
              variant="accent"
              size="xl"
              className="w-full"
              disabled={closing === "busy"}
              onClick={() => setClosing("confirm")}
            >
              {closing === "busy" ? "Closing…" : "Close register & view summary"}
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
