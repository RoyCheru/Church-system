import { ArrowRight, TrendingDown, TrendingUp } from 'lucide-react'
import type { Stat } from '@/lib/mock-data'
import { cn } from '@/lib/utils'

export function StatCard({ stat }: { stat: Stat }) {
  const TrendIcon = stat.trend === 'down' ? TrendingDown : TrendingUp

  return (
    <article className="flex flex-col gap-1 rounded-2xl border border-border bg-surface p-4 shadow-sm">
      <h3 className="text-base text-muted-foreground">{stat.label}</h3>
      <p className="text-4xl font-bold tracking-tight text-primary">{stat.value}</p>
      {stat.href ? (
        <a
          href={stat.href}
          className={cn(
            'inline-flex min-h-12 items-center gap-1 text-base font-bold underline-offset-4 hover:underline',
            stat.tone === 'warning' ? 'text-warning' : 'text-primary',
          )}
        >
          {stat.detail}
          <ArrowRight className="size-4" aria-hidden="true" />
        </a>
      ) : (
        <p
          className={cn(
            'flex items-center gap-1 text-sm leading-snug',
            stat.tone === 'success' ? 'font-bold text-success' : 'text-muted-foreground',
          )}
        >
          {stat.trend && (
            <>
              <TrendIcon className="size-4 shrink-0" aria-hidden="true" />
              <span className="sr-only">{stat.trend === 'up' ? 'Up' : 'Down'}</span>
            </>
          )}
          {stat.detail}
        </p>
      )}
    </article>
  )
}
