"use client";

import { ComingSoon } from "@/components/church/coming-soon";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";

export default function Page() {
  return (
    <RequireNav nav="messages">
      <PageHeader title="Messages" />
      <ComingSoon what="Messages" phase={8} />
    </RequireNav>
  );
}
