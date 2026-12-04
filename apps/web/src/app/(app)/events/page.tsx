"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="events">
      <PageHeader title="Events" />
      <ComingSoon what="Events" phase={6} />
    </RequireNav>
  );
}
