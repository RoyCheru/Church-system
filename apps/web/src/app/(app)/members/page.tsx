"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="members">
      <PageHeader title="Members" />
      <ComingSoon what="Members" phase={2} />
    </RequireNav>
  );
}
