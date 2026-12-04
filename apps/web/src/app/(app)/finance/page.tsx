"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="finance">
      <PageHeader title="Finance" />
      <ComingSoon what="Finance" phase={9} />
    </RequireNav>
  );
}
