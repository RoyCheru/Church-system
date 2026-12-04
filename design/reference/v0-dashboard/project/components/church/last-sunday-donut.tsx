'use client'

import { Cell, Pie, PieChart, ResponsiveContainer } from 'recharts'
import { lastSunday } from '@/lib/mock-data'
import { groupColors, LegendSwatch } from './chart-legend'
import { SectionCard } from './section-card'

export function LastSundayDonut({ className }: { className?: string }) {
  return (
    <SectionCard id="last-sunday" title="Who came last Sunday" className={className}>
      <div className="flex flex-col items-center gap-5 sm:flex-row lg:flex-col">
        <div className="relative size-40 shrink-0" aria-hidden="true">
          <ResponsiveContainer width="100%" height="100%">
            <PieChart>
              <Pie
                data={[...lastSunday.groups]}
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
                {lastSunday.groups.map((g) => (
                  <Cell key={g.key} fill={groupColors[g.key]} />
                ))}
              </Pie>
            </PieChart>
          </ResponsiveContainer>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
            <span className="text-3xl font-bold text-primary">{lastSunday.total}</span>
            <span className="text-sm text-muted-foreground">present</span>
          </div>
        </div>
        <p className="sr-only">{lastSunday.total} present last Sunday.</p>
        <ul className="flex w-full flex-col gap-3">
          {lastSunday.groups.map((g) => (
            <li key={g.key} className="flex items-center justify-between gap-3 text-lg">
              <span className="flex items-center gap-2 text-foreground">
                <LegendSwatch group={g.key} />
                {g.label}
              </span>
              <span className="font-bold tabular-nums text-foreground">
                {g.count} <span className="text-muted-foreground">·</span> {g.percent}%
              </span>
            </li>
          ))}
        </ul>
      </div>
    </SectionCard>
  )
}
