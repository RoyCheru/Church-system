"use client";

import { ChevronLeft, ChevronRight, FileSpreadsheet, FileText, Share2 } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { FormError, Notice } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { StatCard, type Stat } from "@/components/church/stat-card";
import { SundayBars } from "@/components/dashboard/charts";
import { Button } from "@/components/ui/button";
import { apiFile, ApiError, saveFile, shareFile } from "@/lib/api/client";
import { changeText, dayMonth, monthName, percent, plural } from "@/lib/dashboard/format";
import { reportQuery, useMonthlyReport, useReportOptions } from "@/lib/dashboard/queries";
import type { MonthlyReport, ReportPerson } from "@/lib/dashboard/types";
import { nairobiToday, shiftMonth } from "@/lib/events/calendar";
import { cn } from "@/lib/utils";

function kpis(r: MonthlyReport): Stat[] {
  const k = r.kpis;
  const rate = k.rate;
  return [
    {
      id: "avg",
      label: "Average attendance",
      value: k.average_attendance === null ? "–" : String(k.average_attendance),
      detail: changeText(k.change, r.previous_month),
      tone:
        k.change !== null && k.change > 0
          ? "success"
          : k.change !== null && k.change < 0
            ? "warning"
            : "default",
      trend: k.change ? (k.change > 0 ? "up" : "down") : undefined,
    },
    {
      id: "rate",
      label: "Attendance rate",
      value: percent(rate.percent),
      detail:
        k.small && rate.possible
          ? `${rate.present} of ${rate.possible} member-Sundays`
          : `of ${plural(k.members, "member")}`,
      tone: "default",
    },
    {
      id: "visitors",
      label: "New visitors",
      value: String(r.visitors.new),
      detail: `${r.visitors.need_followup} need follow-up`,
      tone: r.visitors.need_followup > 0 ? "warning" : "default",
    },
    {
      id: "services",
      label: "Services counted",
      value: String(k.services_counted),
      detail:
        k.services_counted === 0
          ? "none yet"
          : k.all_closed
            ? "all registers closed"
            : "some registers open",
      tone: "default",
    },
  ];
}

function Bars({
  rows,
}: {
  rows: { key: string; name: string; value: number | null; label: string; low: boolean }[];
}) {
  return (
    <ul className="flex flex-col gap-4">
      {rows.map((r) => (
        <li key={r.key} className="flex flex-col gap-1.5">
          <div className="flex items-baseline justify-between gap-3 text-lg">
            <span className="text-foreground">{r.name}</span>
            <span
              className={cn("font-bold tabular-nums", r.low ? "text-warning" : "text-foreground")}
            >
              {r.label}
              {r.low && <span className="sr-only"> (below the church average)</span>}
            </span>
          </div>
          <div className="bg-muted h-3 w-full overflow-hidden rounded-full" aria-hidden="true">
            <span
              className={cn("block h-full rounded-full", r.low ? "bg-warning" : "bg-primary")}
              style={{ width: `${r.value ?? 0}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

function People({ title, rows, empty }: { title: string; rows: ReportPerson[]; empty: string }) {
  return (
    <SectionCard title={title}>
      {rows.length === 0 ? (
        <p className="text-muted-foreground text-base">{empty}</p>
      ) : (
        <ol className="flex flex-col">
          {rows.map((p) => (
            <li
              key={p.member_id}
              className="border-border flex items-center justify-between gap-3 border-t py-3 text-lg first:border-t-0"
            >
              <span className="text-foreground">{p.full_name}</span>
              <span className="text-muted-foreground tabular-nums">
                {p.present} of {plural(p.sundays, "Sunday")}
              </span>
            </li>
          ))}
        </ol>
      )}
    </SectionCard>
  );
}

function Exports({ r, month, dept }: { r: MonthlyReport; month: string; dept: string | null }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ tone: "error" | "ok"; text: string } | null>(null);
  if (!r.can_export) return null;
  const path = (ext: string) => `/api/v1/reports/monthly.${ext}?${reportQuery(month, dept)}`;
  const run = async (kind: "pdf" | "xlsx" | "share") => {
    setBusy(kind);
    setMessage(null);
    try {
      const ext = kind === "xlsx" ? "xlsx" : "pdf";
      const file = await apiFile(path(ext), `attendance-${month}.${ext}`);
      if (kind === "share") {
        const how = await shareFile(file, `Attendance report · ${monthName(`${month}-01`, true)}`);
        if (how === "saved")
          setMessage({
            tone: "ok",
            text: "This browser can't share files, so the PDF was downloaded.",
          });
      } else {
        saveFile(file);
      }
    } catch (e) {
      setMessage({
        tone: "error",
        text: e instanceof ApiError ? e.message : "The file could not be made.",
      });
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-3 gap-2">
        <Button size="xl" onClick={() => run("pdf")} disabled={busy !== null}>
          <FileText className="size-5" aria-hidden="true" />
          PDF
        </Button>
        <Button size="xl" variant="outline" onClick={() => run("xlsx")} disabled={busy !== null}>
          <FileSpreadsheet className="size-5" aria-hidden="true" />
          Excel
        </Button>
        <Button size="xl" variant="outline" onClick={() => run("share")} disabled={busy !== null}>
          <Share2 className="size-5" aria-hidden="true" />
          Share
        </Button>
      </div>
      {busy && (
        <p role="status" className="text-muted-foreground text-base">
          Making the file…
        </p>
      )}
      {message?.tone === "error" && <FormError message={message.text} />}
      {message?.tone === "ok" && <Notice>{message.text}</Notice>}
    </div>
  );
}

function Report({ r, month, dept }: { r: MonthlyReport; month: string; dept: string | null }) {
  const churchRate = r.kpis.rate.percent;
  return (
    <div className="flex flex-col gap-5 lg:gap-6">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-5">
        {kpis(r).map((s) => (
          <StatCard key={s.id} stat={s} />
        ))}
      </div>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:gap-6">
        <SectionCard
          title="Attendance each Sunday"
          subtitle={
            r.kpis.previous_average !== null
              ? `Dashed line = ${monthName(r.previous_month)} average (${r.kpis.previous_average})`
              : undefined
          }
        >
          {r.sundays.length === 0 ? (
            <p className="text-muted-foreground text-base">No Sundays counted this month.</p>
          ) : (
            <SundayBars sundays={r.sundays} previousAverage={r.kpis.previous_average} />
          )}
        </SectionCard>
        {r.by_department ? (
          <SectionCard
            title="Attendance rate by department"
            subtitle={
              churchRate !== null ? `Orange = below the church's ${churchRate}%` : undefined
            }
          >
            <Bars
              rows={r.by_department
                .filter((d) => d.members > 0)
                .map((d) => ({
                  key: d.department_id,
                  name: d.name,
                  value: d.percent,
                  label:
                    d.small && d.possible ? `${d.present} of ${d.possible}` : percent(d.percent),
                  low: d.below_church,
                }))}
            />
          </SectionCard>
        ) : (
          <SectionCard
            title="Attendance by member"
            subtitle="Sundays this month · department meetings"
          >
            <ul className="flex flex-col">
              {(r.by_member ?? []).map((p) => (
                <li
                  key={p.member_id}
                  className="border-border flex items-center justify-between gap-3 border-t py-3 text-lg first:border-t-0"
                >
                  <span className="text-foreground">{p.full_name}</span>
                  <span className="text-muted-foreground text-right text-base tabular-nums">
                    {p.present} of {p.sundays} Sundays
                    {p.meetings > 0 && ` · ${p.meetings_present} of ${p.meetings} meetings`}
                  </span>
                </li>
              ))}
            </ul>
          </SectionCard>
        )}
      </div>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-6">
        <SectionCard title="Absence reasons" subtitle="From department registers">
          {r.absence_reasons.length === 0 ? (
            <p className="text-muted-foreground text-base">No absences recorded in registers.</p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {r.absence_reasons.map((a) => (
                <li
                  key={a.reason}
                  className={cn(
                    "rounded-xl px-4 py-2 text-lg font-bold",
                    a.reason === "no_reason"
                      ? "bg-error-soft text-error"
                      : "bg-primary-soft text-primary",
                  )}
                >
                  {a.label} · {a.count}
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
        <SectionCard title="Visitors" subtitle="By first visit this month">
          <dl className="grid grid-cols-2 gap-3 text-lg">
            {[
              ["New", r.visitors.new],
              ["Need follow-up", r.visitors.need_followup],
              ["Came back", r.visitors.returned],
              ["Became members", r.visitors.became_members],
            ].map(([label, value]) => (
              <div key={label} className="flex flex-col">
                <dt className="text-muted-foreground text-base">{label}</dt>
                <dd className="text-primary text-2xl font-bold">{value}</dd>
              </div>
            ))}
          </dl>
        </SectionCard>
        <SectionCard title="Services" subtitle="Each service counted separately">
          {r.services.length === 0 ? (
            <p className="text-muted-foreground text-base">No services this month.</p>
          ) : (
            <ul className="flex flex-col">
              {r.services.map((s) => (
                <li
                  key={s.id}
                  className="border-border flex items-center justify-between gap-3 border-t py-2 text-base first:border-t-0"
                >
                  <span className="text-foreground">
                    {dayMonth(s.date)} · {s.time} · {s.title}
                  </span>
                  <span className="text-foreground font-bold tabular-nums">{s.present}</span>
                </li>
              ))}
            </ul>
          )}
        </SectionCard>
      </div>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:gap-6">
        <People title="Top attenders" rows={r.top_attenders} empty="Nobody counted yet." />
        <People
          title="Frequent absentees"
          rows={r.frequent_absentees}
          empty="Nobody missed half the Sundays."
        />
      </div>
      <Exports r={r} month={month} dept={dept} />
    </div>
  );
}

function ReportsBody() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const options = useReportOptions();
  const thisMonth = nairobiToday().slice(0, 7);
  const month = /^\d{4}-\d{2}$/.test(params.get("month") ?? "") ? params.get("month")! : thisMonth;
  const deptParam = params.get("department");
  const dept =
    deptParam ??
    (options.data && !options.data.church ? (options.data.departments[0]?.id ?? null) : null);
  const ready = options.data !== undefined && (options.data.church || dept !== null);
  const report = useMonthlyReport(month, dept, ready);

  const go = (next: { month?: string; department?: string | null }) => {
    const q = new URLSearchParams();
    const m = next.month ?? month;
    const d = next.department === undefined ? dept : next.department;
    if (m !== thisMonth) q.set("month", m);
    if (d) q.set("department", d);
    const s = q.toString();
    router.replace(s ? `${pathname}?${s}` : pathname);
  };

  const tabs = [
    ...(options.data?.church ? [{ id: null as string | null, name: "Whole church" }] : []),
    ...(options.data?.departments ?? []),
  ];
  const scopeName = dept
    ? (tabs.find((t) => t.id === dept)?.name ?? report.data?.department?.name ?? "")
    : "Whole church";

  return (
    <>
      <PageHeader title="Reports" />
      <div className="flex flex-col gap-5 lg:gap-6">
        {tabs.length > 1 && (
          <div
            role="tablist"
            aria-label="Report for"
            className="bg-muted flex gap-1 overflow-x-auto rounded-2xl p-1"
          >
            {tabs.map((t) => (
              <button
                key={t.id ?? "church"}
                type="button"
                role="tab"
                aria-selected={t.id === dept}
                onClick={() => go({ department: t.id })}
                className={cn(
                  "min-h-12 shrink-0 grow rounded-xl px-4 text-lg font-bold whitespace-nowrap",
                  t.id === dept ? "bg-surface text-primary shadow-sm" : "text-primary/80",
                )}
              >
                {t.name}
              </button>
            ))}
          </div>
        )}
        <div className="border-border bg-surface flex items-center justify-between gap-2 rounded-2xl border-2 p-2">
          <button
            type="button"
            aria-label="Previous month"
            onClick={() => go({ month: shiftMonth(month, -1) })}
            className="hover:bg-primary-soft flex size-12 items-center justify-center rounded-xl"
          >
            <ChevronLeft className="size-6" aria-hidden="true" />
          </button>
          <h2 className="text-primary text-center text-xl font-bold" aria-live="polite">
            {scopeName} · {monthName(`${month}-01`, true)}
          </h2>
          <button
            type="button"
            aria-label="Next month"
            disabled={month >= thisMonth}
            onClick={() => go({ month: shiftMonth(month, 1) })}
            className="hover:bg-primary-soft flex size-12 items-center justify-center rounded-xl disabled:opacity-30"
          >
            <ChevronRight className="size-6" aria-hidden="true" />
          </button>
        </div>
        {options.data && !options.data.church && options.data.departments.length === 0 ? (
          <Notice>You don&apos;t lead a department yet, so there is no report to show.</Notice>
        ) : report.error ? (
          <FormError
            message={
              report.error instanceof ApiError
                ? report.error.message
                : "The report could not be loaded."
            }
          />
        ) : report.data ? (
          <div
            className={report.isPlaceholderData ? "opacity-60" : undefined}
            aria-busy={report.isFetching}
          >
            <Report r={report.data} month={month} dept={dept} />
          </div>
        ) : (
          <SectionCardSkeleton rows={5} />
        )}
      </div>
    </>
  );
}

export default function Page() {
  return (
    <RequireNav nav="reports">
      <Suspense fallback={<SectionCardSkeleton rows={5} />}>
        <ReportsBody />
      </Suspense>
    </RequireNav>
  );
}
