"use client";

import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { Restricted } from "@/components/church/restricted";
import { MemberForm, emptyValues } from "@/components/members/member-form";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";

export default function NewMemberPage() {
  const { me } = useAuth();
  if (!hasAny(me, ["members.edit"])) return <Restricted homeHref={me?.home ?? "/"} />;
  return (
    <RequireNav nav="members">
      <PageHeader title="Add member" backHref="/members" />
      <MemberForm mode="create" initial={emptyValues(hasAny(me, ["members.approve_membership"]))} />
    </RequireNav>
  );
}
