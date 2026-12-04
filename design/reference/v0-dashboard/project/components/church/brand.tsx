import { Cross } from 'lucide-react'
import { church } from '@/lib/mock-data'

export function Brand() {
  return (
    <a href="#" className="flex min-h-12 items-center gap-3 rounded-xl" aria-label={`${church.name} ${church.branch} home`}>
      <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-primary text-accent">
        <Cross className="size-5" strokeWidth={2.5} aria-hidden="true" />
      </span>
      <span className="flex flex-col leading-tight">
        <span className="font-serif text-xl font-bold text-foreground">{church.name}</span>
        <span className="text-xs font-bold uppercase tracking-[0.18em] text-primary">{church.branch}</span>
      </span>
    </a>
  )
}
