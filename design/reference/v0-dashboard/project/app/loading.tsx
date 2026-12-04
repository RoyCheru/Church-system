import { AppShell } from '@/components/church/app-shell'
import { Bone, HeroSkeleton, SectionCardSkeleton, StatCardSkeleton } from '@/components/church/skeletons'

export default function Loading() {
  return (
    <AppShell>
      <div className="flex flex-col gap-5 lg:gap-6" role="status" aria-label="Loading dashboard">
        <div className="flex flex-col gap-2">
          <Bone className="h-9 w-3/4 max-w-md" />
          <Bone className="h-5 w-1/2 max-w-xs" />
        </div>
        <HeroSkeleton />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-5">
          {Array.from({ length: 4 }).map((_, i) => (
            <StatCardSkeleton key={i} />
          ))}
        </div>
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-6">
          <div className="lg:col-span-2">
            <SectionCardSkeleton chart />
          </div>
          <SectionCardSkeleton chart />
        </div>
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3 lg:gap-6">
          <SectionCardSkeleton />
          <SectionCardSkeleton />
          <SectionCardSkeleton rows={2} />
        </div>
        <span className="sr-only">Loading dashboard…</span>
      </div>
    </AppShell>
  )
}
