export const groupColors = {
  men: 'var(--chart-men)',
  women: 'var(--chart-women)',
  children: 'var(--chart-children)',
} as const

export type GroupKey = keyof typeof groupColors

export const groupLabels: Record<GroupKey, string> = {
  men: 'Men',
  women: 'Women',
  children: 'Children',
}

export function LegendSwatch({ group }: { group: GroupKey }) {
  return (
    <span
      className="size-3.5 shrink-0 rounded-sm"
      style={{ backgroundColor: groupColors[group] }}
      aria-hidden="true"
    />
  )
}

export function ChartLegend() {
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-2" aria-label="Chart legend">
      {(Object.keys(groupColors) as GroupKey[]).map((key) => (
        <li key={key} className="flex items-center gap-2 text-base text-foreground">
          <LegendSwatch group={key} />
          {groupLabels[key]}
        </li>
      ))}
    </ul>
  )
}
