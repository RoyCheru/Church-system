import { Lock } from 'lucide-react'
import { collections } from '@/lib/mock-data'
import { SectionCard } from './section-card'
import { StatusBadge } from './status-badge'

const segmentColors: Record<string, string> = {
  tithes: 'var(--chart-men)',
  offerings: 'var(--chart-women)',
  building: 'var(--chart-children)',
}

const fmt = new Intl.NumberFormat('en-KE')

export function CollectionsCard({ className }: { className?: string }) {
  return (
    <SectionCard
      id="collections"
      title={`${collections.month} collections`}
      action={
        <StatusBadge tone="neutral">
          <Lock className="size-3.5" aria-hidden="true" />
          Bishop only
        </StatusBadge>
      }
      className={className}
    >
      <p className="text-4xl font-bold tracking-tight text-primary">
        {collections.currency} {fmt.format(collections.total)}
      </p>
      <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted" aria-hidden="true">
        {collections.breakdown.map((b) => (
          <span
            key={b.key}
            className="h-full border-r-2 border-surface last:border-r-0"
            style={{ width: `${(b.amount / collections.total) * 100}%`, backgroundColor: segmentColors[b.key] }}
          />
        ))}
      </div>
      <dl className="flex flex-col gap-2">
        {collections.breakdown.map((b) => (
          <div key={b.key} className="flex items-center justify-between gap-3 text-base">
            <dt className="flex items-center gap-2 text-foreground">
              <span className="size-3.5 rounded-sm" style={{ backgroundColor: segmentColors[b.key] }} aria-hidden="true" />
              {b.label}
            </dt>
            <dd className="font-bold tabular-nums text-foreground">{fmt.format(b.amount)}</dd>
          </div>
        ))}
      </dl>
    </SectionCard>
  )
}
