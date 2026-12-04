"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="forms">
      <PageHeader title="Forms" />
      <ComingSoon what="Forms" phase={10} />
    </RequireNav>
  );
}
