"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="reports">
      <PageHeader title="Reports" />
      <ComingSoon what="Reports" phase={6} />
    </RequireNav>
  );
}
