'use client'

import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, XAxis } from 'recharts'
import { monthlyAttendance } from '@/lib/mock-data'
import { ChartLegend, groupColors } from './chart-legend'
import { SectionCard } from './section-card'

const data = monthlyAttendance.map((m) => ({ ...m, total: m.men + m.women + m.children }))

export function AttendanceChart({ className }: { className?: string }) {
  const first = data[0]?.month
  const last = data[data.length - 1]?.month

  return (
    <SectionCard
      id="avg-attendance"
      title="Average Sunday attendance"
      action={<span className="shrink-0 text-base text-muted-foreground">{`${first} – ${last}`}</span>}
      className={className}
    >
      <ChartLegend />
      <figure className="m-0">
        <div className="h-64 w-full" aria-hidden="true">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 28, right: 4, bottom: 0, left: 4 }} barCategoryGap="28%">
              <CartesianGrid vertical={false} stroke="var(--border)" strokeDasharray="0" />
              <XAxis
                dataKey="month"
                tickLine={false}
                axisLine={{ stroke: 'var(--foreground)' }}
                tick={{ fill: 'var(--muted-foreground)', fontSize: 15 }}
                tickMargin={8}
              />
              <Bar dataKey="men" stackId="a" fill={groupColors.men} isAnimationActive={false} />
              <Bar dataKey="women" stackId="a" fill={groupColors.women} isAnimationActive={false} />
              <Bar dataKey="children" stackId="a" fill={groupColors.children} radius={[6, 6, 0, 0]} isAnimationActive={false}>
                <LabelList
                  dataKey="total"
                  position="top"
                  offset={8}
                  style={{ fill: 'var(--foreground)', fontSize: 15, fontWeight: 700 }}
                />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
        <figcaption className="sr-only">
          Average Sunday attendance by month:{' '}
          {data
            .map((d) => `${d.month} ${d.total} total (${d.men} men, ${d.women} women, ${d.children} children)`)
            .join('; ')}
          .
        </figcaption>
      </figure>
    </SectionCard>
  )
}
