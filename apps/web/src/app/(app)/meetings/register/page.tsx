"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";

import { Notice } from "@/components/church/form";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { MeetingsGuard } from "@/components/meetings/guard";
import { MeetingRegister } from "@/components/meetings/register";

/**
 * One register: /meetings/register?id=… A single static page (not /meetings/[id]) so the
 * service worker's one cached copy opens any register offline (ADR-040).
 */
function RegisterFromQuery() {
  const id = useSearchParams().get("id");
  if (!id) return <Notice tone="warning">No meeting chosen.</Notice>;
  return <MeetingRegister key={id} meetingId={id} />;
}

export default function MeetingRegisterPage() {
  return (
    <MeetingsGuard>
      <Suspense fallback={<SectionCardSkeleton rows={6} />}>
        <RegisterFromQuery />
      </Suspense>
    </MeetingsGuard>
  );
}
