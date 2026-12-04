import { cn } from "@/lib/utils";

type SectionCardProps = {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
  id?: string;
};

export function SectionCard({
  title,
  subtitle,
  action,
  className,
  children,
  id,
}: SectionCardProps) {
  const headingId = id ? `${id}-heading` : undefined;
  return (
    <section
      aria-labelledby={headingId}
      className={cn(
        "border-border bg-surface flex flex-col gap-4 rounded-2xl border p-5 shadow-sm",
        className,
      )}
    >
      <header className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 id={headingId} className="text-foreground text-xl font-bold text-balance">
            {title}
          </h2>
          {subtitle && <p className="text-muted-foreground text-base">{subtitle}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}
