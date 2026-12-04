import { upcomingEvents } from '@/lib/mock-data'
import { ListRow } from './list-row'
import { SectionCard } from './section-card'

export function EventsCard({ className }: { className?: string }) {
  return (
    <SectionCard id="events" title="Upcoming events" className={className}>
      <ul>
        {upcomingEvents.map((e) => (
          <ListRow
            key={e.id}
            leading={
              <span
                className="flex size-14 shrink-0 flex-col items-center justify-center rounded-xl border-2 border-primary bg-surface leading-none"
                aria-hidden="true"
              >
                <span className="text-xs font-bold uppercase tracking-wider text-primary">{e.month}</span>
                <span className="text-2xl font-bold text-foreground">{e.day}</span>
              </span>
            }
            title={e.title}
            detail={`${e.weekday} ${e.day} ${e.month} · ${e.time} · ${e.venue}`}
          />
        ))}
      </ul>
    </SectionCard>
  )
}
