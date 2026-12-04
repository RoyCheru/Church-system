import { AppShell } from '@/components/church/app-shell'
import { AttendanceChart } from '@/components/church/attendance-chart'
import { CheckInHero } from '@/components/church/check-in-hero'
import { CollectionsCard } from '@/components/church/collections-card'
import { EventsCard } from '@/components/church/events-card'
import { FollowUpCard } from '@/components/church/follow-up-card'
import { LastSundayDonut } from '@/components/church/last-sunday-donut'
import { StatCard } from '@/components/church/stat-card'
import { currentUser, followUp, nextService, stats } from '@/lib/mock-data'

export default function DashboardPage() {
  return (
    <AppShell>
      <div className="flex flex-col gap-5 lg:gap-6">
        <div className="flex flex-col gap-1">
          <h1 className="font-serif text-3xl font-bold leading-tight text-foreground text-balance lg:text-4xl">
            Good morning, {currentUser.title} {currentUser.name}
          </h1>
          <p className="text-lg text-muted-foreground">Next service · {nextService}</p>
        </div>

        <CheckInHero />

        <section aria-label="Key figures" className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-5">
          {stats.map((s) => (
            <StatCard key={s.id} stat={s} />
          ))}
        </section>

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-6">
          <AttendanceChart className="lg:col-span-2" />
          <LastSundayDonut />
        </div>

        <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-3 lg:gap-6">
          <FollowUpCard members={followUp.members} total={followUp.total} />
          <EventsCard />
          {currentUser.role === 'bishop' && <CollectionsCard />}
        </div>
      </div>
    </AppShell>
  )
}
