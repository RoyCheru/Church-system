"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { SectionCard } from "@/components/church/section-card";
import { HeroSkeleton, SectionCardSkeleton } from "@/components/church/skeletons";
import { MemberFollowups } from "@/components/followups/member-followups";
import { AttendanceTab } from "@/components/members/attendance-tab";
import { FamilyCard } from "@/components/members/family-card";
import { FormAnswers } from "@/components/members/form-answers";
import { GivingTab } from "@/components/members/giving-tab";
import { CategoryBadge } from "@/components/members/member-bits";
import { PastoralNotes } from "@/components/members/pastoral-notes";
import { PrivacyCard } from "@/components/members/privacy-card";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api/client";
import type { MemberDetail } from "@/lib/api/types";
import {
  STATUS_LABEL,
  ageLine,
  contactLinks,
  departmentPath,
  formatDate,
  monthYear,
} from "@/lib/members";
import { plural } from "@/lib/dashboard/format";
import { visitorBadge } from "@/lib/followups/format";
import { formatPhone } from "@/lib/phone";
import { qk, useMember } from "@/lib/queries";
import { initials } from "@/lib/text";
import { cn } from "@/lib/utils";

type Tab = "details" | "attendance" | "giving";

function sinceLine(m: MemberDetail): string {
  if (m.status === "visitor")
    return m.first_visit_date ? `First visit ${formatDate(m.first_visit_date)}` : "Visitor";
  if (m.became_member_at) return `Member since ${monthYear(m.became_member_at)}`;
  return `On the list since ${monthYear(m.created_at)}`;
}

function Hero({ m }: { m: MemberDetail }) {
  const links = contactLinks(m.phone);
  return (
    <section className="bg-primary text-primary-foreground -mx-4 -mt-5 flex flex-col gap-5 rounded-b-3xl px-5 pt-5 pb-6 lg:mx-0 lg:mt-0 lg:rounded-3xl">
      <div className="flex items-center justify-between">
        <Link
          href="/members"
          aria-label="Back to members"
          className="bg-primary-foreground/10 hover:bg-primary-foreground/20 flex size-12 items-center justify-center rounded-full"
        >
          <ChevronLeft className="size-6" aria-hidden="true" />
        </Link>
        {m.can.edit && (
          <Link
            href={`/members/${m.id}/edit`}
            className="border-primary-foreground/40 hover:bg-primary-foreground/10 flex min-h-12 items-center rounded-xl border-2 px-5 text-base font-bold"
          >
            Edit
          </Link>
        )}
      </div>
      <div className="flex items-center gap-4">
        <span className="bg-accent text-primary flex size-20 shrink-0 items-center justify-center rounded-full font-serif text-3xl font-bold">
          {initials(m.full_name)}
        </span>
        <div className="flex min-w-0 flex-col gap-2">
          <h1 className="font-serif text-3xl leading-tight font-bold">{m.full_name}</h1>
          <div className="flex flex-wrap gap-2">
            <CategoryBadge category={m.category} />
            <span
              className={cn(
                "inline-flex items-center rounded-full border px-2.5 py-0.5 text-sm font-bold",
                m.status === "member"
                  ? "bg-success-soft text-success border-success/40"
                  : m.status === "visitor"
                    ? "bg-primary-soft text-primary border-primary/30"
                    : "bg-muted text-muted-foreground border-border",
              )}
            >
              {m.status === "visitor" ? visitorBadge(m.visits) : STATUS_LABEL[m.status]}
            </span>
          </div>
          <p className="text-on-primary-muted text-base">{sinceLine(m)}</p>
        </div>
      </div>
      {links && (
        <div className="grid grid-cols-3 gap-2">
          <a
            href={links.call}
            className="bg-surface text-primary flex min-h-14 items-center justify-center rounded-xl text-lg font-bold"
          >
            Call
          </a>
          <a
            href={links.sms}
            className="bg-primary-foreground/15 flex min-h-14 items-center justify-center rounded-xl text-lg font-bold"
          >
            SMS
          </a>
          <a
            href={links.whatsapp}
            target="_blank"
            rel="noreferrer"
            className="bg-primary-foreground/15 flex min-h-14 items-center justify-center rounded-xl text-lg font-bold"
          >
            WhatsApp
          </a>
        </div>
      )}
    </section>
  );
}

function DetailRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="border-border flex items-start justify-between gap-4 border-t py-3 first:border-t-0">
      <dt className="text-muted-foreground text-base">{label}</dt>
      <dd className="text-right text-lg font-bold">{value}</dd>
    </div>
  );
}

function Details({ m }: { m: MemberDetail }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const confirm = useMutation({
    mutationFn: () =>
      api<MemberDetail>(`/api/v1/members/${m.id}/confirm-membership`, { method: "POST" }),
    onSuccess: (data) => {
      qc.setQueryData(qk.member(m.id), data);
      void qc.invalidateQueries({ queryKey: qk.members });
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "Could not confirm."),
  });
  const consentText =
    m.consent.status === "given"
      ? `Given${m.consent.given_at ? ` · ${formatDate(m.consent.given_at)}` : ""}`
      : m.consent.status === "pending"
        ? "Pending"
        : "Withdrawn";

  return (
    <div className="flex flex-col gap-5">
      {m.can.confirm_membership &&
        (m.membership_suggested ? (
          <div className="border-success/40 bg-success-soft flex flex-col gap-3 rounded-2xl border-2 p-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-success text-lg font-bold">Ready to become a member</p>
              <p className="text-foreground text-base">Came {plural(m.visits, "Sunday")}</p>
            </div>
            <Button size="touch" disabled={confirm.isPending} onClick={() => confirm.mutate()}>
              Confirm as member
            </Button>
          </div>
        ) : (
          <div className="border-border bg-surface flex flex-col gap-3 rounded-2xl border p-4 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-muted-foreground text-base">
              Visitor · {plural(m.visits, "visit")} so far
            </p>
            <Button
              size="touch"
              variant="outline"
              disabled={confirm.isPending}
              onClick={() => confirm.mutate()}
            >
              Confirm as member
            </Button>
          </div>
        ))}
      <FormError message={error} />

      <SectionCard title="Contact & personal">
        <dl>
          <DetailRow
            label="Phone"
            value={m.phone ? formatPhone(m.phone) : m.phone_hidden ? "Hidden" : "—"}
          />
          <DetailRow label="Location" value={m.location ?? "—"} />
          <DetailRow label="Gender" value={m.gender === "male" ? "Male" : "Female"} />
          <DetailRow label="Age group" value={ageLine(m)} />
          {(m.first_visit_date || m.invited_by) && (
            <DetailRow
              label="First visit"
              value={[
                m.first_visit_date ? formatDate(m.first_visit_date) : null,
                m.invited_by ? `invited by ${m.invited_by.full_name}` : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            />
          )}
          <DetailRow label="Data consent" value={consentText} />
        </dl>
      </SectionCard>

      <SectionCard title="Departments">
        {m.departments.length === 0 ? (
          <p className="text-muted-foreground text-base">Not in a department yet.</p>
        ) : (
          <ul>
            {m.departments.map((d) => (
              <li key={d.id} className="border-border border-t first:border-t-0">
                <Link
                  href={`/departments/${d.id}`}
                  className="hover:bg-primary-soft/50 flex items-center gap-4 py-3"
                >
                  <span
                    aria-hidden="true"
                    className="bg-primary-soft text-primary flex size-12 shrink-0 items-center justify-center rounded-xl text-lg font-bold"
                  >
                    {(d.parent_name ?? d.name).slice(0, 1)}
                  </span>
                  <span className="flex min-w-0 flex-col">
                    <span className="text-lg font-bold">{departmentPath(d)}</span>
                    <span className="text-muted-foreground text-base">
                      {[
                        d.leader_kind === "leader"
                          ? "Department leader"
                          : d.leader_kind === "assistant"
                            ? "Assistant leader"
                            : null,
                        d.role_in_department,
                        d.joined_at ? `since ${new Date(d.joined_at).getFullYear()}` : null,
                      ]
                        .filter(Boolean)
                        .join(" · ") || "Member"}
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      <FamilyCard member={m} />
      {m.can.view_notes && <PastoralNotes memberId={m.id} canEdit={m.can.edit_notes} />}
      <FormAnswers memberId={m.id} />
      <PrivacyCard member={m} />
    </div>
  );
}

export default function MemberProfilePage() {
  const { id } = useParams<{ id: string }>();
  const member = useMember(id);
  const [tab, setTab] = useState<Tab>("details");

  return (
    <RequireNav nav="members">
      {member.isLoading ? (
        <div className="flex flex-col gap-5">
          <HeroSkeleton />
          <SectionCardSkeleton rows={4} />
        </div>
      ) : member.error ? (
        <div className="flex flex-col gap-4">
          <p role="alert" className="text-lg font-bold">
            {member.error instanceof ApiError && member.error.status === 404
              ? "This member was not found, or is outside your departments."
              : "Could not load this member."}
          </p>
          <Link href="/members" className="text-primary text-lg font-bold underline">
            Back to members
          </Link>
        </div>
      ) : member.data ? (
        <div className="flex flex-col gap-5">
          <Hero m={member.data} />
          <div role="tablist" aria-label="Profile sections" className="grid grid-cols-3 gap-2">
            {(
              [
                ["details", "Details"],
                ["attendance", "Attendance"],
                ...(member.data.can.view_giving ? [["giving", "Giving"]] : []),
              ] as [Tab, string][]
            ).map(([key, label]) => (
              <button
                key={key}
                role="tab"
                type="button"
                aria-selected={tab === key}
                onClick={() => setTab(key)}
                className={cn(
                  "min-h-14 rounded-xl text-lg font-bold",
                  tab === key
                    ? "bg-primary text-primary-foreground"
                    : "bg-primary-soft text-primary",
                )}
              >
                {label}
              </button>
            ))}
          </div>
          <div role="tabpanel" aria-label={tab}>
            {tab === "details" && <Details m={member.data} />}
            {tab === "attendance" && (
              <div className="flex flex-col gap-4">
                <MemberFollowups memberId={member.data.id} />
                <AttendanceTab memberId={member.data.id} name={member.data.full_name} />
              </div>
            )}
            {tab === "giving" && (
              <GivingTab memberId={member.data.id} name={member.data.full_name} />
            )}
          </div>
        </div>
      ) : null}
    </RequireNav>
  );
}
