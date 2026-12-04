import { Cross } from "lucide-react";

export function Splash({ label = "Loading…" }: { label?: string }) {
  return (
    <main
      id="main"
      className="flex min-h-dvh flex-col items-center justify-center gap-4"
      role="status"
      aria-live="polite"
    >
      <span className="bg-primary text-accent flex size-16 animate-pulse items-center justify-center rounded-full">
        <Cross className="size-7" strokeWidth={2.5} aria-hidden="true" />
      </span>
      <p className="text-muted-foreground text-lg">{label}</p>
    </main>
  );
}
