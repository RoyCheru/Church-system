"use client";

import Link from "next/link";

import { FormError } from "@/components/church/form";
import { RequireNav } from "@/components/church/guard";
import { PageHeader } from "@/components/church/page-header";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { ComposeCard } from "@/components/messages/compose";
import { MessageCard } from "@/components/messages/message-card";
import { PhoneStatusBadge, PhoneWarning } from "@/components/messages/phone-status";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasAny } from "@/lib/auth/permissions";
import { useMessages } from "@/lib/messages/queries";

function Recent() {
  const list = useMessages();
  return (
    <section aria-labelledby="recent-heading" className="flex flex-col gap-4">
      <h2 id="recent-heading" className="text-foreground text-2xl font-bold">
        Recent messages
      </h2>
      {list.error && (
        <FormError
          message={list.error instanceof ApiError ? list.error.message : "Could not load messages."}
        />
      )}
      {!list.data && !list.error && <SectionCardSkeleton rows={3} />}
      {list.data &&
        (list.data.items.length === 0 ? (
          <p className="border-border bg-surface text-muted-foreground rounded-2xl border p-6 text-center text-lg">
            No messages yet.
          </p>
        ) : (
          <ul className="flex flex-col gap-4" aria-label="Recent messages">
            {list.data.items.map((m) => (
              <MessageCard key={m.id} m={m} />
            ))}
          </ul>
        ))}
    </section>
  );
}

export default function MessagesPage() {
  const { me } = useAuth();
  return (
    <RequireNav nav="messages">
      <PageHeader
        title="Messages"
        subtitle="SMS to members"
        action={
          <div className="hidden sm:block">
            <PhoneStatusBadge />
          </div>
        }
      />
      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:items-start">
        <div className="flex flex-col gap-4">
          <div className="sm:hidden">
            <PhoneStatusBadge />
          </div>
          <PhoneWarning />
          <ComposeCard />
          {hasAny(me, ["messages.templates.manage"]) && (
            <Link
              href="/messages/templates"
              className="text-primary flex min-h-12 items-center text-base font-bold hover:underline"
            >
              Manage templates →
            </Link>
          )}
        </div>
        <Recent />
      </div>
    </RequireNav>
  );
}
