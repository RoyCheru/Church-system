import Link from "next/link";

import type { MemberSummary } from "@/lib/api/types";
import { departmentLine, formatDate } from "@/lib/members";
import { formatPhone } from "@/lib/phone";

import { CategoryBadge, MemberAvatar } from "./member-bits";

/** One row of the members list (v2 mockup). Attendance % arrives in Phase 6. */
export function MemberCard({ member }: { member: MemberSummary }) {
  const contact = [member.phone ? formatPhone(member.phone) : null, member.location]
    .filter(Boolean)
    .join(" · ");
  const line =
    member.status === "visitor" && member.first_visit_date
      ? `First visit ${formatDate(member.first_visit_date, { year: undefined })}`
      : departmentLine(member.departments);
  return (
    <li>
      <Link
        href={`/members/${member.id}`}
        className="border-border bg-surface hover:border-primary/40 focus-visible:border-primary flex items-center gap-4 rounded-2xl border p-4 shadow-sm"
      >
        <MemberAvatar name={member.full_name} category={member.category} status={member.status} />
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-foreground text-lg leading-snug font-bold">{member.full_name}</p>
            <CategoryBadge category={member.category} />
            {member.status === "inactive" && (
              <span className="text-muted-foreground text-sm font-bold">Inactive</span>
            )}
          </div>
          {contact && <p className="text-muted-foreground text-base">{contact}</p>}
          {line && (
            <p
              className={
                member.status === "visitor"
                  ? "text-success text-base font-bold"
                  : "text-primary text-base font-bold"
              }
            >
              {line}
            </p>
          )}
        </div>
      </Link>
    </li>
  );
}
