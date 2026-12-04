import { cn } from "@/lib/utils";

type Tone = "neutral" | "success" | "warning" | "error";

const toneClasses: Record<Tone, string> = {
  neutral: "bg-primary-soft text-primary border-primary/30",
  success: "bg-success-soft text-success border-success/40",
  warning: "bg-warning-soft text-warning border-warning/40",
  error: "bg-error-soft text-error border-error/40",
};

export function StatusBadge({
  tone = "neutral",
  className,
  children,
}: {
  tone?: Tone;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded-full border px-3 py-1 text-sm font-bold",
        toneClasses[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}
