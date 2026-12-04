import { cn } from "@/lib/utils";

type ListRowProps = {
  leading: React.ReactNode;
  title: string;
  detail: string;
  trailing?: React.ReactNode;
  className?: string;
};

export function ListRow({ leading, title, detail, trailing, className }: ListRowProps) {
  return (
    <li
      className={cn(
        "border-border flex items-center gap-4 border-t py-3 first:border-t-0",
        className,
      )}
    >
      {leading}
      <div className="flex min-w-0 flex-1 flex-col">
        <p className="text-foreground truncate text-lg font-bold">{title}</p>
        <p className="text-muted-foreground text-base">{detail}</p>
      </div>
      {trailing}
    </li>
  );
}

export function InitialsAvatar({ initials }: { initials: string }) {
  return (
    <span
      className="bg-primary-soft text-primary flex size-12 shrink-0 items-center justify-center rounded-full text-base font-bold"
      aria-hidden="true"
    >
      {initials}
    </span>
  );
}
