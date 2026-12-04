import { ChevronLeft } from "lucide-react";
import Link from "next/link";

export function PageHeader({
  title,
  subtitle,
  backHref,
  action,
}: {
  title: string;
  subtitle?: React.ReactNode;
  backHref?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex items-start justify-between gap-3 lg:mb-6">
      <div className="flex items-center gap-3">
        {backHref && (
          <Link
            href={backHref}
            aria-label="Back"
            className="border-border bg-surface hover:bg-primary-soft flex size-12 shrink-0 items-center justify-center rounded-full border-2"
          >
            <ChevronLeft className="size-6" aria-hidden="true" />
          </Link>
        )}
        <div className="flex flex-col gap-1">
          <h1 className="text-foreground font-serif text-3xl leading-tight font-bold text-balance lg:text-4xl">
            {title}
          </h1>
          {subtitle && <p className="text-muted-foreground text-lg">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  );
}
