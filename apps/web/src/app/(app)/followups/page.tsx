"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="followups">
      <PageHeader title="Follow-up" />
      <ComingSoon what="Follow-up" phase={7} />
    </RequireNav>
  );
}
