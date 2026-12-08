import { ArrowRight, TrendingDown, TrendingUp } from "lucide-react";
import { cn } from "@/lib/utils";

export type StatTone = "default" | "success" | "warning";

export type Stat = {
  id: string;
  label: string;
  value: string;
  detail: string;
  tone: StatTone;
  href?: string;
  trend?: "up" | "down";
};

export function StatCard({ stat }: { stat: Stat }) {
  const TrendIcon = stat.trend === "down" ? TrendingDown : TrendingUp;

  return (
    <article className="border-border bg-surface flex flex-col gap-1 rounded-2xl border p-4 shadow-sm">
      <h3 className="text-muted-foreground text-base">{stat.label}</h3>
      <p className="text-primary text-4xl font-bold tracking-tight">{stat.value}</p>
      {stat.href ? (
        <a
          href={stat.href}
          className={cn(
            "inline-flex min-h-12 items-center gap-1 text-base font-bold underline-offset-4 hover:underline",
            stat.tone === "warning" ? "text-warning" : "text-primary",
          )}
        >
          {stat.detail}
          <ArrowRight className="size-4" aria-hidden="true" />
        </a>
      ) : (
        <p
          className={cn(
            "flex items-center gap-1 text-sm leading-snug",
            stat.tone === "success"
              ? "text-success font-bold"
              : stat.tone === "warning"
                ? "text-warning font-bold"
                : "text-muted-foreground",
          )}
        >
          {stat.trend && (
            <>
              <TrendIcon className="size-4 shrink-0" aria-hidden="true" />
              <span className="sr-only">{stat.trend === "up" ? "Up" : "Down"}</span>
            </>
          )}
          {stat.detail}
        </p>
      )}
    </article>
  );
}
