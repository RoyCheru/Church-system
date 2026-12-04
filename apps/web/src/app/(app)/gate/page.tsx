"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="gate">
      <PageHeader title="Gate register" />
      <ComingSoon what="Gate register" phase={4} />
    </RequireNav>
  );
}
