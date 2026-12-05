"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";

import { SectionCard } from "@/components/church/section-card";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { formatDate } from "@/lib/members";
import { useDeletionRequests } from "@/lib/queries";

/** Pending delete-on-request items (ADR-014). Decisions are made on the member's profile. */
export function DeletionRequestsCard() {
  const { me } = useAuth();
  const allowed = hasAny(me, ["members.approve_deletion", "members.edit"]);
  const requests = useDeletionRequests(allowed);
  const items = requests.data?.items ?? [];
  if (!allowed || items.length === 0) return null;
  return (
    <SectionCard
      id="deletion-requests"
      title="Deletion requests"
      subtitle={requests.data?.can_approve ? "Waiting for your decision" : "Waiting for the Bishop"}
    >
      <ul>
        {items.map((r) => (
          <li key={r.id} className="border-border border-t first:border-t-0">
            <Link
              href={`/members/${r.member.id}#privacy`}
              className="hover:bg-primary-soft/50 flex items-center gap-3 py-3"
            >
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="text-lg font-bold">{r.member.full_name}</span>
                <span className="text-muted-foreground text-base">
                  Asked by {r.requested_by ?? "someone"} · {formatDate(r.created_at)}
                </span>
              </span>
              <ChevronRight className="text-muted-foreground size-5" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}
