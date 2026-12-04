import { HeartHandshake, Phone } from 'lucide-react'
import type { FollowUpMember } from '@/lib/mock-data'
import { InitialsAvatar, ListRow } from './list-row'
import { SectionCard } from './section-card'
import { StatusBadge } from './status-badge'

type FollowUpCardProps = {
  members: FollowUpMember[]
  total: number
  className?: string
}

export function FollowUpCard({ members, total, className }: FollowUpCardProps) {
  const isEmpty = members.length === 0

  return (
    <SectionCard
      id="follow-up"
      title="Needs follow-up"
      subtitle="Absent 3 or more Sundays in a row"
      action={!isEmpty && <StatusBadge tone="warning">{total} members</StatusBadge>}
      className={className}
    >
      {isEmpty ? (
        <div className="flex flex-col items-center gap-3 rounded-xl bg-success-soft px-4 py-8 text-center">
          <HeartHandshake className="size-8 text-success" aria-hidden="true" />
          <p className="text-lg font-bold text-foreground">Everyone is accounted for</p>
          <p className="text-base text-muted-foreground text-pretty">
            No member has missed 3 Sundays in a row. Thank you, shepherds.
          </p>
        </div>
      ) : (
        <>
          <ul>
            {members.map((m) => (
              <ListRow
                key={m.id}
                leading={<InitialsAvatar initials={m.initials} />}
                title={m.name}
                detail={`Absent ${m.absentSundays} Sundays · ${m.area}`}
                trailing={
                  <a
                    href={`tel:${m.phone}`}
                    aria-label={`Call ${m.name}`}
                    className="flex size-12 shrink-0 items-center justify-center rounded-full border-2 border-primary text-primary hover:bg-primary hover:text-primary-foreground"
                  >
                    <Phone className="size-5" aria-hidden="true" />
                  </a>
                }
              />
            ))}
          </ul>
          <a
            href="#"
            className="flex min-h-12 items-center justify-center rounded-xl border-2 border-primary text-base font-bold text-primary hover:bg-primary-soft"
          >
            View all {total}
          </a>
        </>
      )}
    </SectionCard>
  )
}
