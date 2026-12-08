"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  XAxis,
} from "recharts";

import { CATEGORY_LABEL, dayMonth } from "@/lib/dashboard/format";
import type { Counts, MonthBar } from "@/lib/dashboard/types";

export const groupColors = {
  man: "var(--chart-men)",
  woman: "var(--chart-women)",
  child: "var(--chart-children)",
} as const;

type Group = keyof typeof groupColors;
const GROUPS: Group[] = ["man", "woman", "child"];

export function LegendSwatch({ group }: { group: Group }) {
  return (
    <span
      className="size-3.5 shrink-0 rounded-sm"
      style={{ backgroundColor: groupColors[group] }}
      aria-hidden="true"
    />
  );
}

export function ChartLegend() {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-2" aria-label="Chart legend">
      {GROUPS.map((g) => (
        <li key={g} className="text-foreground flex items-center gap-2 text-base">
          <LegendSwatch group={g} />
          {CATEGORY_LABEL[g]}
        </li>
      ))}
    </ul>
  );
}

/** Average Sunday attendance per month, stacked Men / Women / Children (v0 attendance-chart). */
export function MonthlyChart({ months }: { months: MonthBar[] }) {
  const data = months.map((m) => {
    const row = { label: m.label, man: m.man ?? 0, woman: m.woman ?? 0, child: m.child ?? 0 };
    // The total sits on the highest segment that has a height (a 0 segment draws no label).
    const top = [...GROUPS].reverse().find((g) => row[g] > 0);
    return { ...row, total: m.average ?? undefined, top };
  });
  const totalLabel = (group: Group) =>
    function TotalLabel(props: { x?: unknown; y?: unknown; width?: unknown; index?: number }) {
      const row = props.index === undefined ? undefined : data[props.index];
      if (!row || row.top !== group || row.total === undefined) return null;
      const x = Number(props.x) + Number(props.width) / 2;
      return (
        <text
          x={x}
          y={Number(props.y) - 8}
          textAnchor="middle"
          fill="var(--foreground)"
          fontSize={15}
          fontWeight={700}
        >
          {row.total}
        </text>
      );
    };
  return (
    <figure className="m-0">
      <div className="h-64 w-full" aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            margin={{ top: 28, right: 4, bottom: 0, left: 4 }}
            barCategoryGap="28%"
          >
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis
              dataKey="label"
              tickLine={false}
              axisLine={{ stroke: "var(--foreground)" }}
              tick={{ fill: "var(--muted-foreground)", fontSize: 15 }}
              tickMargin={8}
            />
            {GROUPS.map((g) => (
              <Bar
                key={g}
                dataKey={g}
                stackId="a"
                fill={groupColors[g]}
                radius={g === "child" ? [6, 6, 0, 0] : undefined}
                isAnimationActive={false}
              >
                <LabelList dataKey="total" content={totalLabel(g)} />
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="sr-only">
        Average Sunday attendance by month:{" "}
        {months
          .map((m) =>
            m.average === null
              ? `${m.label}: no Sundays counted`
              : `${m.label} ${m.average} (${m.man} men, ${m.woman} women, ${m.child} children)`,
          )
          .join("; ")}
        .
      </figcaption>
    </figure>
  );
}

/** Who came last Sunday (v0 last-sunday-donut). */
export function SundayDonut({ counts, caption }: { counts: Counts; caption: string }) {
  const parts = GROUPS.map((g) => ({
    key: g,
    label: CATEGORY_LABEL[g],
    count: counts[g],
    percent: counts.total ? Math.floor((100 * counts[g]) / counts.total + 0.5) : 0,
  }));
  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row lg:flex-col">
      <div className="relative size-40 shrink-0" aria-hidden="true">
        {counts.total > 0 && (
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={parts}
                dataKey="count"
                nameKey="label"
                innerRadius="64%"
                outerRadius="100%"
                startAngle={90}
                endAngle={-270}
                stroke="var(--surface)"
                strokeWidth={3}
                isAnimationActive={false}
              >
                {parts.map((p) => (
                  <Cell key={p.key} fill={groupColors[p.key]} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
        )}
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center rounded-full">
          <span className="text-primary text-3xl font-bold">{counts.total}</span>
          <span className="text-muted-foreground text-sm">{caption}</span>
        </div>
      </div>
      <p className="sr-only">
        {counts.total} {caption}.
      </p>
      <ul className="flex w-full flex-col gap-3">
        {parts.map((p) => (
          <li key={p.key} className="flex items-center justify-between gap-3 text-lg">
            <span className="text-foreground flex items-center gap-2">
              <LegendSwatch group={p.key} />
              {p.label}
            </span>
            <span className="text-foreground font-bold tabular-nums">
              {p.count} <span className="text-muted-foreground">·</span> {p.percent}%
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Report: headcount each Sunday with the previous month's average as a dashed line. */
export function SundayBars({
  sundays,
  previousAverage,
}: {
  sundays: (Counts & { date: string })[];
  previousAverage: number | null;
}) {
  const data = sundays.map((s) => ({ label: dayMonth(s.date), total: s.total }));
  return (
    <figure className="m-0">
      <div className="h-60 w-full" aria-hidden="true">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={data}
            margin={{ top: 28, right: 4, bottom: 0, left: 4 }}
            barCategoryGap="22%"
          >
            <XAxis
              dataKey="label"
              tickLine={false}
              axisLine={{ stroke: "var(--border)" }}
              tick={{ fill: "var(--muted-foreground)", fontSize: 15 }}
              tickMargin={8}
            />
            <Bar
              dataKey="total"
              fill="var(--primary)"
              radius={[6, 6, 0, 0]}
              isAnimationActive={false}
            >
              <LabelList
                dataKey="total"
                position="top"
                offset={8}
                style={{ fill: "var(--foreground)", fontSize: 15, fontWeight: 700 }}
              />
            </Bar>
            {previousAverage !== null && (
              <ReferenceLine
                y={previousAverage}
                stroke="var(--accent)"
                strokeWidth={3}
                strokeDasharray="8 6"
                ifOverflow="extendDomain"
              />
            )}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="sr-only">
        Attendance each Sunday: {data.map((d) => `${d.label} ${d.total}`).join("; ")}.
        {previousAverage !== null && ` Previous month average ${previousAverage}.`}
      </figcaption>
    </figure>
  );
}
