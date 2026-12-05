"use client";

import { useParams } from "next/navigation";

import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { Restricted } from "@/components/church/restricted";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { MemberForm, valuesFrom } from "@/components/members/member-form";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { useMember } from "@/lib/queries";

export default function EditMemberPage() {
  const { id } = useParams<{ id: string }>();
  const { me } = useAuth();
  const member = useMember(id);
  if (member.isLoading) return <SectionCardSkeleton rows={6} />;
  if (member.error instanceof ApiError && member.error.status === 404)
    return <p className="text-lg font-bold">Member not found.</p>;
  if (!member.data) return null;
  if (!member.data.can.edit) return <Restricted homeHref={me?.home ?? "/"} />;
  return (
    <RequireNav nav="members">
      <PageHeader title={`Edit ${member.data.full_name}`} backHref={`/members/${id}`} />
      <MemberForm mode="edit" initial={valuesFrom(member.data)} memberId={id} />
    </RequireNav>
  );
}
