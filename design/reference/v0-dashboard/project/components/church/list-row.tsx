import { cn } from '@/lib/utils'

type ListRowProps = {
  leading: React.ReactNode
  title: string
  detail: string
  trailing?: React.ReactNode
  className?: string
}

export function ListRow({ leading, title, detail, trailing, className }: ListRowProps) {
  return (
    <li className={cn('flex items-center gap-4 border-t border-border py-3 first:border-t-0', className)}>
      {leading}
      <div className="flex min-w-0 flex-1 flex-col">
        <p className="truncate text-lg font-bold text-foreground">{title}</p>
        <p className="text-base text-muted-foreground">{detail}</p>
      </div>
      {trailing}
    </li>
  )
}

export function InitialsAvatar({ initials }: { initials: string }) {
  return (
    <span
      className="flex size-12 shrink-0 items-center justify-center rounded-full bg-primary-soft text-base font-bold text-primary"
      aria-hidden="true"
    >
      {initials}
    </span>
  )
}
