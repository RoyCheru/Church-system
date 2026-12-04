import { cn } from "@/lib/utils";

export function Bone({ className }: { className?: string }) {
  return <div className={cn("bg-muted animate-pulse rounded-lg", className)} />;
}

export function StatCardSkeleton() {
  return (
    <div
      className="border-border bg-surface flex flex-col gap-3 rounded-2xl border p-4"
      aria-hidden="true"
    >
      <Bone className="h-4 w-24" />
      <Bone className="h-9 w-16" />
      <Bone className="h-4 w-full" />
    </div>
  );
}

export function SectionCardSkeleton({
  rows = 3,
  chart = false,
}: {
  rows?: number;
  chart?: boolean;
}) {
  return (
    <div
      className="border-border bg-surface flex flex-col gap-4 rounded-2xl border p-5"
      aria-hidden="true"
    >
      <Bone className="h-6 w-48" />
      {chart ? (
        <Bone className="h-56 w-full" />
      ) : (
        Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="flex items-center gap-4">
            <Bone className="size-12 shrink-0 rounded-full" />
            <div className="flex flex-1 flex-col gap-2">
              <Bone className="h-4 w-2/3" />
              <Bone className="h-4 w-1/2" />
            </div>
          </div>
        ))
      )}
    </div>
  );
}

export function HeroSkeleton() {
  return (
    <div className="bg-primary/80 flex flex-col gap-4 rounded-2xl p-5" aria-hidden="true">
      <Bone className="bg-primary-soft/40 h-4 w-32" />
      <Bone className="bg-primary-soft/40 h-7 w-3/4" />
      <Bone className="bg-primary-soft/40 h-14 w-full" />
    </div>
  );
}
