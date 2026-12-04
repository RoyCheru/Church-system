import { ClipboardCheck, WifiOff } from 'lucide-react'
import { checkIn } from '@/lib/mock-data'

export function CheckInHero() {
  return (
    <section
      aria-labelledby="check-in-heading"
      className="flex flex-col gap-5 rounded-2xl bg-primary p-5 text-primary-foreground shadow-md lg:flex-row lg:items-center lg:justify-between lg:p-7"
    >
      <div className="flex flex-col gap-2">
        <p className="text-sm font-bold uppercase tracking-[0.16em] text-accent">{checkIn.label}</p>
        <h2 id="check-in-heading" className="text-2xl font-bold leading-tight text-balance lg:text-3xl">
          Register opens at {checkIn.opensAt}
        </h2>
        <p className="flex flex-wrap items-center gap-x-2 text-base text-on-primary-muted">
          <span>{checkIn.ushersAssigned} ushers assigned</span>
          <span aria-hidden="true">·</span>
          <span className="inline-flex items-center gap-1">
            <WifiOff className="size-4" aria-hidden="true" />
            works offline
          </span>
        </p>
      </div>
      <a
        href="#"
        className="flex min-h-14 w-full items-center justify-center gap-3 rounded-xl bg-accent px-6 text-lg font-bold text-accent-foreground shadow-sm hover:brightness-95 focus-visible:outline-accent lg:w-auto lg:min-w-72"
      >
        <ClipboardCheck className="size-6" strokeWidth={2.5} aria-hidden="true" />
        Start Gate Register
      </a>
    </section>
  )
}
