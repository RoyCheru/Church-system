"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="departments">
      <PageHeader title="Departments" />
      <ComingSoon what="Departments" phase={2} />
    </RequireNav>
  );
}
