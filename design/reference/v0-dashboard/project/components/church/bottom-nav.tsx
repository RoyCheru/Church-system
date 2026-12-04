import { cn } from '@/lib/utils'
import { bottomNavItems, type NavItem } from './nav-items'

function BottomNavLink({ item }: { item: NavItem }) {
  const Icon = item.icon
  return (
    <li className="flex-1">
      <a
        href={item.href}
        aria-current={item.active ? 'page' : undefined}
        className={cn(
          'flex min-h-14 flex-col items-center justify-center gap-1 rounded-xl text-sm',
          item.active ? 'font-bold text-primary' : 'text-muted-foreground',
        )}
      >
        <Icon className="size-6" strokeWidth={item.active ? 2.5 : 2} aria-hidden="true" />
        {item.label}
      </a>
    </li>
  )
}

export function BottomNav() {
  const { left, center, right } = bottomNavItems
  const CenterIcon = center.icon
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-40 border-t-2 border-border bg-surface pb-[env(safe-area-inset-bottom)] lg:hidden"
    >
      <ul className="mx-auto flex max-w-md items-end px-2 pt-1 pb-1">
        {left.map((item) => (
          <BottomNavLink key={item.label} item={item} />
        ))}
        <li className="flex-1">
          <a href={center.href} className="flex flex-col items-center gap-1 text-sm font-bold text-primary">
            <span className="-mt-8 flex size-16 items-center justify-center rounded-full border-4 border-surface bg-primary text-accent shadow-lg">
              <CenterIcon className="size-7" strokeWidth={2.5} aria-hidden="true" />
            </span>
            {center.label}
          </a>
        </li>
        {right.map((item) => (
          <BottomNavLink key={item.label} item={item} />
        ))}
      </ul>
    </nav>
  )
}
