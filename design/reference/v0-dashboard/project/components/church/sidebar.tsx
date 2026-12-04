import { cn } from '@/lib/utils'
import { Brand } from './brand'
import { Lock, sidebarItems } from './nav-items'

export function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col gap-6 overflow-y-auto border-r-2 border-border bg-surface px-4 py-5 lg:flex">
      <div className="px-2">
        <Brand />
      </div>
      <nav aria-label="Main">
        <ul className="flex flex-col gap-1">
          {sidebarItems.map((item) => {
            const Icon = item.icon
            return (
              <li key={item.label}>
                <a
                  href={item.href}
                  aria-current={item.active ? 'page' : undefined}
                  className={cn(
                    'flex min-h-12 items-center gap-3 rounded-xl px-3 text-base',
                    item.active
                      ? 'bg-primary font-bold text-primary-foreground'
                      : 'text-foreground hover:bg-primary-soft',
                  )}
                >
                  <Icon className="size-5 shrink-0" aria-hidden="true" />
                  <span className="flex-1">{item.label}</span>
                  {item.locked && (
                    <Lock className="size-4 shrink-0" aria-label="Restricted" />
                  )}
                </a>
              </li>
            )
          })}
        </ul>
      </nav>
    </aside>
  )
}
