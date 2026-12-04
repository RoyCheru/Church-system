import { Lock } from "lucide-react";
import Link from "next/link";

export function Restricted({ homeHref = "/" }: { homeHref?: string }) {
  return (
    <section
      aria-labelledby="restricted-heading"
      className="border-border bg-surface mx-auto flex max-w-md flex-col items-center gap-4 rounded-2xl border p-8 text-center shadow-sm"
    >
      <span className="bg-warning-soft text-warning flex size-16 items-center justify-center rounded-full">
        <Lock className="size-8" aria-hidden="true" />
      </span>
      <h1 id="restricted-heading" className="font-serif text-2xl font-bold">
        Restricted
      </h1>
      <p className="text-muted-foreground text-lg">
        Your role does not include this page. If you need it, ask the church administrator.
      </p>
      <Link
        href={homeHref}
        className="bg-primary text-primary-foreground flex min-h-12 items-center justify-center rounded-xl px-6 text-base font-bold"
      >
        Go to my home screen
      </Link>
    </section>
  );
}
