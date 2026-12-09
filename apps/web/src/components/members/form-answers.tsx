"use client";

import Link from "next/link";

import { SectionCard } from "@/components/church/section-card";
import { StatusBadge } from "@/components/church/status-badge";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { REVIEW } from "@/lib/forms/format";
import { useMemberResponses } from "@/lib/forms/queries";
import type { ReviewStatus } from "@/lib/forms/types";
import { when } from "@/lib/messages/format";

/** Forms this person answered (matched by phone), for those who manage forms. */
export function FormAnswers({ memberId }: { memberId: string }) {
  const { me } = useAuth();
  const allowed = hasAny(me, ["forms.manage"]);
  const list = useMemberResponses(memberId, allowed);
  const items = list.data?.items ?? [];
  if (!allowed || items.length === 0) return null;
  return (
    <SectionCard title="Form answers">
      <ul className="divide-border flex flex-col divide-y" aria-label="Form answers">
        {items.map((r) => {
          const badge = REVIEW[r.review_status as ReviewStatus] ?? REVIEW.reviewed;
          return (
            <li key={r.id} className="flex items-center justify-between gap-3 py-3">
              <Link
                href={`/forms?form=${r.form_id}`}
                className="text-primary flex min-h-12 flex-col justify-center text-base font-bold hover:underline"
              >
                {r.form_title}
                <span className="text-muted-foreground font-normal">{when(r.submitted_at)}</span>
              </Link>
              <StatusBadge tone={badge.tone}>{badge.label}</StatusBadge>
            </li>
          );
        })}
      </ul>
    </SectionCard>
  );
}
