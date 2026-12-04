import { Hammer } from "lucide-react";

import { SectionCard } from "./section-card";

export function ComingSoon({ what, phase }: { what: string; phase: number }) {
  return (
    <SectionCard
      title={`Coming soon: ${what}`}
      subtitle={`Built in Phase ${phase} of the roadmap.`}
    >
      <p className="text-muted-foreground flex items-center gap-3 text-base">
        <Hammer className="size-5 shrink-0" aria-hidden="true" />
        You can already see this page because your role includes it.
      </p>
    </SectionCard>
  );
}
