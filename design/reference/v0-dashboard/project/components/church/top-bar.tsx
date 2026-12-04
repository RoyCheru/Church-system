import { Bell } from 'lucide-react'
import { currentUser } from '@/lib/mock-data'
import { Brand } from './brand'

export function TopBar() {
  return (
    <header className="sticky top-0 z-30 border-b border-border bg-surface">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-2 lg:px-8">
        <div className="lg:hidden">
          <Brand />
        </div>
        <p className="hidden font-bold text-muted-foreground lg:block">Dashboard</p>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="relative flex size-12 items-center justify-center rounded-full border-2 border-border bg-surface text-foreground hover:bg-primary-soft"
            aria-label="Notifications, 1 unread"
          >
            <Bell className="size-5" aria-hidden="true" />
            <span className="absolute right-2.5 top-2.5 size-3 rounded-full border-2 border-surface bg-error" aria-hidden="true" />
          </button>
          <button
            type="button"
            className="flex size-12 items-center justify-center rounded-full bg-primary font-bold text-primary-foreground"
            aria-label={`Account menu for ${currentUser.title} ${currentUser.name}`}
          >
            {currentUser.initials}
          </button>
        </div>
      </div>
    </header>
  )
}
