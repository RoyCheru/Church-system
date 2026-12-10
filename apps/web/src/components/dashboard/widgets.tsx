"use client";

import { ClipboardCheck, HeartHandshake, Lock, Phone, WifiOff } from "lucide-react";
import Link from "next/link";

import { InitialsAvatar, ListRow } from "@/components/church/list-row";
import { SectionCard } from "@/components/church/section-card";
import { StatCard, type Stat } from "@/components/church/stat-card";
import { StatusBadge } from "@/components/church/status-badge";
import { ChartLegend, MonthlyChart, SundayDonut } from "@/components/dashboard/charts";
import {
  dayMonth,
  eventParts,
  initials,
  monthName,
  percent,
  plural,
  share,
  trendText,
} from "@/lib/dashboard/format";
import { cn } from "@/lib/utils";
import type {
  EventItem,
  FollowupItem,
  FollowupsWidget,
  Widget,
  WidgetData,
} from "@/lib/dashboard/types";
import { changeVs, kes } from "@/lib/finance/format";

type W<K extends keyof WidgetData> = WidgetData[K];

/** The order and grouping of the server's widgets on screen (ADR-042). */
const STAT_KEYS = [
  "total_members",
  "last_sunday",
  "attendance_rate",
  "new_visitors",
  "absent_last_sunday",
  "church_benchmark",
  "meeting_attendance",
  "my_attendance",
  "consent_pending",
] as const;

function stat(w: Widget, scope: "church" | "department"): Stat | null {
  switch (w.key) {
    case "total_members": {
      const d = w.data;
      return {
        id: w.key,
        label: scope === "church" ? "Total members" : "Team members",
        value: String(d.total),
        detail: `${d.man} men · ${d.woman} women · ${d.child} children`,
        tone: "default",
      };
    }
    case "last_sunday": {
      const d = w.data;
      if (!d.date) {
        return {
          id: w.key,
          label: "Last Sunday",
          value: "–",
          detail: "No Sundays yet",
          tone: "default",
        };
      }
      const team =
        scope === "department" && d.members !== undefined
          ? ` · ${share(d.members_present ?? 0, d.members, true)} members`
          : "";
      return {
        id: w.key,
        label: "Last Sunday",
        value: String(d.present),
        detail: `present on ${dayMonth(d.date)}${team}`,
        tone: "default",
      };
    }
    case "attendance_rate": {
      const d = w.data;
      const counts = d.small && d.possible ? ` · ${d.present} of ${d.possible}` : "";
      return {
        id: w.key,
        label: "Attendance rate",
        value: percent(d.percent),
        detail: `${trendText(d.trend, d.previous_month)}${counts}`,
        tone:
          d.trend !== null && d.trend > 0
            ? "success"
            : d.trend !== null && d.trend < 0
              ? "warning"
              : "default",
        trend: d.trend === null || d.trend === 0 ? undefined : d.trend > 0 ? "up" : "down",
      };
    }
    case "new_visitors": {
      const d = w.data;
      return {
        id: w.key,
        label: "New visitors",
        value: String(d.count),
        detail: `in ${monthName(d.month)} · ${d.need_followup} need follow-up`,
        tone: d.need_followup > 0 ? "warning" : "default",
        href: d.need_followup > 0 ? "/visitors?filter=need" : "/visitors",
      };
    }
    case "absent_last_sunday": {
      const d = w.data;
      if (!d.date || !d.service_id) {
        return {
          id: w.key,
          label: "Absent last Sunday",
          value: "–",
          detail: "No Sundays yet",
          tone: "default",
        };
      }
      const qs = new URLSearchParams({
        date: d.date,
        service: d.service_id,
        tab: "absent",
        ...(d.department_id ? { department: d.department_id } : {}),
      });
      return {
        id: w.key,
        label: "Absent last Sunday",
        value: String(d.count),
        detail: `on ${dayMonth(d.date)} · see who and why`,
        tone: d.count > 0 ? "warning" : "default",
        href: `/attendance?${qs.toString()}`,
      };
    }
    case "church_benchmark":
      return {
        id: w.key,
        label: "Church average",
        value: percent(w.data.percent),
        detail: `whole church, ${monthName(w.data.month)}`,
        tone: "default",
      };
    case "meeting_attendance": {
      const d = w.data;
      return {
        id: w.key,
        label: "Meeting attendance",
        value: d.marked ? share(d.present, d.marked, d.small) : "–",
        detail: d.marked
          ? `last ${d.days} days · ${plural(d.marked, "mark")}`
          : "No registers in 30 days",
        tone: "default",
      };
    }
    case "my_attendance": {
      const d = w.data;
      return {
        id: w.key,
        label: "My attendance",
        value: percent(d.percent),
        detail: `${d.present} of ${plural(d.sundays, "Sunday")} this year`,
        tone: "default",
      };
    }
    case "consent_pending":
      return {
        id: w.key,
        label: "Consent pending",
        value: String(w.data.count),
        detail: "people to ask about their data",
        tone: w.data.count > 0 ? "warning" : "default",
      };
    default:
      return null;
  }
}

/** "09:00" → "9:00 am". */
function clock(hhmm: string): string {
  const [h = "0", m = "00"] = hhmm.split(":");
  const hour = Number(h);
  return `${hour % 12 || 12}:${m} ${hour < 12 ? "am" : "pm"}`;
}

function StartGate({ data }: { data: W<"start_gate"> }) {
  const first = data.service_times[0];
  const next = first
    ? `${first.title} · ${first.weekday.charAt(0).toUpperCase()}${first.weekday.slice(1)}s ${clock(first.time)}`
    : null;
  return (
    <section
      aria-labelledby="check-in-heading"
      className="bg-primary text-primary-foreground flex flex-col gap-5 rounded-2xl p-5 shadow-md lg:flex-row lg:items-center lg:justify-between lg:p-7"
    >
      <div className="flex flex-col gap-2">
        <p className="text-accent text-sm font-bold tracking-[0.16em] uppercase">Sunday check-in</p>
        <h2 id="check-in-heading" className="text-2xl leading-tight font-bold lg:text-3xl">
          Gate register
        </h2>
        {next && <p className="text-on-primary-muted text-base">{next}</p>}
        <p className="text-on-primary-muted flex items-center gap-1 text-base">
          <WifiOff className="size-4" aria-hidden="true" />
          works offline
        </p>
      </div>
      <Link
        href="/gate"
        className="bg-accent text-accent-foreground flex min-h-14 w-full items-center justify-center gap-3 rounded-xl px-6 text-lg font-bold shadow-sm hover:brightness-95 lg:w-auto lg:min-w-72"
      >
        <ClipboardCheck className="size-6" strokeWidth={2.5} aria-hidden="true" />
        Start Gate Register
      </Link>
    </section>
  );
}

function followupSummary(byKind: FollowupsWidget["by_kind"]): string {
  const parts = [
    byKind.member_absent_sundays &&
      plural(byKind.member_absent_sundays, "member absent", "members absent"),
    byKind.visitor_not_returned &&
      plural(byKind.visitor_not_returned, "visitor not back", "visitors not back"),
    byKind.dept_meetings_missed &&
      plural(byKind.dept_meetings_missed, "team absence", "team absences"),
    byKind.membership_suggestion &&
      plural(byKind.membership_suggestion, "ready to join", "ready to join"),
  ].filter(Boolean);
  return parts.join(" · ");
}

function FollowUpCard({ data, team }: { data: FollowupsWidget; team: boolean }) {
  const more = data.count - data.items.length;
  return (
    <SectionCard
      id={team ? "team-follow-up" : "follow-up"}
      title={team ? "Team follow-up" : "Needs follow-up"}
      subtitle={data.count > 0 ? followupSummary(data.by_kind) : undefined}
      action={
        data.count > 0 && (
          <StatusBadge tone="warning">{plural(data.count, "person", "people")}</StatusBadge>
        )
      }
    >
      {data.count === 0 ? (
        <div className="bg-success-soft flex flex-col items-center gap-3 rounded-xl px-4 py-8 text-center">
          <HeartHandshake className="text-success size-8" aria-hidden="true" />
          <p className="text-foreground text-lg font-bold">Everyone is accounted for</p>
          <p className="text-muted-foreground text-base text-pretty">
            No one has missed {data.rule} Sundays in a row.
          </p>
        </div>
      ) : (
        <>
          <ul>
            {data.items.map((m) => (
              <FollowupRow key={m.followup_id} m={m} />
            ))}
          </ul>
          <Link
            href="/followups"
            className="text-primary min-h-12 content-center text-base font-bold underline-offset-4 hover:underline"
          >
            {more > 0 ? `See all ${data.count} →` : "Open follow-up →"}
          </Link>
        </>
      )}
    </SectionCard>
  );
}

function followupReason(m: FollowupItem): string {
  const missed = m.missed ?? 0;
  switch (m.kind) {
    case "member_absent_sundays":
      return `Absent ${plural(missed, "Sunday")}`;
    case "visitor_not_returned":
      return `Visitor · not back for ${plural(missed, "Sunday")}`;
    case "dept_meetings_missed":
      return `Missed ${plural(missed, "meeting")}`;
    case "membership_suggestion":
      return `Visitor · ${plural(m.visits ?? 0, "visit")} · ready to join`;
  }
}

function FollowupRow({ m }: { m: FollowupItem }) {
  const detail = [followupReason(m), m.location, m.department].filter(Boolean).join(" · ");
  return (
    <ListRow
      leading={<InitialsAvatar initials={initials(m.full_name)} />}
      title={m.full_name}
      detail={detail}
      trailing={
        m.phone ? (
          <a
            href={`tel:${m.phone}`}
            aria-label={`Call ${m.full_name}`}
            className="border-primary text-primary hover:bg-primary hover:text-primary-foreground flex size-12 shrink-0 items-center justify-center rounded-full border-2"
          >
            <Phone className="size-5" aria-hidden="true" />
          </a>
        ) : (
          <Link
            href={`/members/${m.member_id}`}
            className="text-primary min-h-12 shrink-0 content-center px-2 text-base font-bold underline-offset-4 hover:underline"
          >
            Open
          </Link>
        )
      }
    />
  );
}

export function DateTile({ startsAt }: { startsAt: string }) {
  const p = eventParts(startsAt);
  return (
    <span
      className="border-primary bg-surface flex size-14 shrink-0 flex-col items-center justify-center rounded-xl border-2 leading-none"
      aria-hidden="true"
    >
      <span className="text-primary text-xs font-bold tracking-wider uppercase">{p.month}</span>
      <span className="text-foreground text-2xl font-bold">{p.day}</span>
    </span>
  );
}

function EventsCard({ items }: { items: EventItem[] }) {
  return (
    <SectionCard
      id="events"
      title="Upcoming events"
      action={
        <Link
          href="/events"
          className="text-primary min-h-12 content-center text-base font-bold underline-offset-4 hover:underline"
        >
          Calendar
        </Link>
      }
    >
      {items.length === 0 ? (
        <p className="text-muted-foreground text-base">Nothing on the calendar yet.</p>
      ) : (
        <ul>
          {items.map((e) => {
            const p = eventParts(e.starts_at, e.ends_at);
            return (
              <ListRow
                key={e.id}
                leading={<DateTile startsAt={e.starts_at} />}
                title={e.title}
                detail={[p.weekday, p.time, e.venue].filter(Boolean).join(" · ")}
              />
            );
          })}
        </ul>
      )}
    </SectionCard>
  );
}

function FinanceCard({ data }: { data: W<"finance_month"> }) {
  return (
    <SectionCard
      id="collections"
      title={`${monthName(data.month)} collections`}
      action={
        <StatusBadge tone="neutral">
          <Lock className="size-3.5" aria-hidden="true" />
          Bishop only
        </StatusBadge>
      }
    >
      {!data.available || !data.total_cents ? (
        <p className="text-muted-foreground text-base">No verified collections this month yet.</p>
      ) : (
        <div className="flex flex-col gap-2">
          <p className="text-foreground text-3xl font-bold">{kes(data.total_cents)}</p>
          {data.previous_month && changeVs(data.change_percent ?? null, data.previous_month) && (
            <p className="text-muted-foreground text-base">
              {changeVs(data.change_percent ?? null, data.previous_month)}
            </p>
          )}
          <ul className="flex flex-col gap-1 text-base">
            {(data.by_type ?? [])
              .filter((t) => t.total_cents > 0)
              .map((t) => (
                <li key={t.type} className="flex justify-between">
                  <span>{t.label}</span>
                  <strong>{kes(t.total_cents)}</strong>
                </li>
              ))}
          </ul>
        </div>
      )}
      {!!data.pending_cents && (
        <p className="text-warning text-base font-bold">
          {kes(data.pending_cents)} awaiting verification
        </p>
      )}
      <Link
        href="/finance"
        className="text-primary flex min-h-12 items-center text-base font-bold hover:underline"
      >
        Open finance →
      </Link>
    </SectionCard>
  );
}

function JoinedCard({ data }: { data: W<"joined_recently"> }) {
  return (
    <SectionCard
      id="joined"
      title="Joined the team"
      subtitle={`In the last ${data.days} days`}
      action={data.count > 0 && <StatusBadge>{data.count}</StatusBadge>}
    >
      {data.count === 0 ? (
        <p className="text-muted-foreground text-base">Nobody new in the last {data.days} days.</p>
      ) : (
        <ul>
          {data.items.map((m) => (
            <ListRow
              key={m.member_id}
              leading={<InitialsAvatar initials={initials(m.full_name)} />}
              title={m.full_name}
              detail={`Joined ${dayMonth(m.joined)}`}
            />
          ))}
        </ul>
      )}
    </SectionCard>
  );
}

export function DashboardWidgets({
  widgets,
  scope,
}: {
  widgets: Widget[];
  scope: "church" | "department";
}) {
  const byKey = new Map(widgets.map((w) => [w.key, w]));
  const stats = STAT_KEYS.flatMap((k) => {
    const w = byKey.get(k);
    const s = w ? stat(w, scope) : null;
    return s ? [s] : [];
  });
  const gate = byKey.get("start_gate");
  const monthly = byKey.get("monthly_attendance");
  const donut = byKey.get("last_sunday_breakdown");
  const followup = byKey.get("needs_followup") ?? byKey.get("team_followups");
  const joined = byKey.get("joined_recently");
  const events = byKey.get("upcoming_events");
  const finance = byKey.get("finance_month");

  return (
    <div className="flex flex-col gap-5 lg:gap-6">
      {gate?.key === "start_gate" && <StartGate data={gate.data} />}
      {stats.length > 0 && (
        <div
          className={cn(
            "grid grid-cols-2 gap-3 lg:gap-5",
            stats.length === 5 ? "lg:grid-cols-5" : "lg:grid-cols-4",
          )}
        >
          {stats.map((s) => (
            <StatCard key={s.id} stat={s} />
          ))}
        </div>
      )}
      {(monthly || donut) && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-6">
          {monthly?.key === "monthly_attendance" && (
            <SectionCard
              id="avg-attendance"
              title="Average Sunday attendance"
              action={
                <span className="text-muted-foreground shrink-0 text-base">
                  {monthly.data.months[0]?.label} – {monthly.data.months.at(-1)?.label}
                </span>
              }
              className="lg:col-span-2"
            >
              <ChartLegend />
              <MonthlyChart months={monthly.data.months} />
            </SectionCard>
          )}
          {donut?.key === "last_sunday_breakdown" && (
            <SectionCard
              id="last-sunday"
              title="Who came last Sunday"
              subtitle={donut.data.date ? dayMonth(donut.data.date) : undefined}
            >
              {donut.data.date ? (
                <SundayDonut counts={donut.data} caption="present" />
              ) : (
                <p className="text-muted-foreground text-base">No Sundays counted yet.</p>
              )}
            </SectionCard>
          )}
        </div>
      )}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-6">
        {followup && (followup.key === "needs_followup" || followup.key === "team_followups") && (
          <FollowUpCard data={followup.data} team={followup.key === "team_followups"} />
        )}
        {joined?.key === "joined_recently" && <JoinedCard data={joined.data} />}
        {events?.key === "upcoming_events" && <EventsCard items={events.data.items} />}
        {finance?.key === "finance_month" && <FinanceCard data={finance.data} />}
      </div>
    </div>
  );
}
