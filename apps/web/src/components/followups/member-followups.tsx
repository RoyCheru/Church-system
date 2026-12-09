"use client";

import { SectionCard } from "@/components/church/section-card";
import { FollowupCard } from "@/components/followups/followup-card";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { dayMonth } from "@/lib/dashboard/format";
import { KIND_LABEL, closedLine, nairobiDate } from "@/lib/followups/format";
import { useMemberFollowups } from "@/lib/followups/queries";

/** Member profile: their open follow-ups and the history (Phase 7). */
export function MemberFollowups({ memberId }: { memberId: string }) {
  const { me } = useAuth();
  const canView = hasAny(me, ["followups.view"]);
  const q = useMemberFollowups(memberId, canView);
  const items = q.data?.items ?? [];
  if (!canView || items.length === 0) return null;
  const open = items.filter((f) => f.status === "open");
  const closed = items.filter((f) => f.status === "closed");
  return (
    <SectionCard title="Follow-up" id="member-follow-up">
      {open.length > 0 && (
        <ul className="flex flex-col gap-3" aria-label="Open follow-ups">
          {open.map((f) => (
            <FollowupCard
              key={f.id}
              f={f}
              canLog={hasAny(me, ["followups.manage"])}
              canConfirm={hasAny(me, ["members.approve_membership"])}
            />
          ))}
        </ul>
      )}
      {closed.length > 0 && (
        <>
          <h3 className="text-foreground text-lg font-bold">Earlier</h3>
          <ul className="flex flex-col">
            {closed.map((f) => (
              <li key={f.id} className="border-border border-t py-3 first:border-t-0">
                <p className="text-foreground text-base font-bold">
                  {KIND_LABEL[f.kind]} · opened {dayMonth(nairobiDate(f.opened_at))}
                </p>
                <p className="text-muted-foreground text-base">{closedLine(f)}</p>
                {(f.logs ?? []).map((lg) =>
                  lg.note ? (
                    <p key={lg.id} className="text-muted-foreground text-base">
                      “{lg.note}”{lg.by ? ` · ${lg.by}` : ""}
                    </p>
                  ) : null,
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </SectionCard>
  );
}
