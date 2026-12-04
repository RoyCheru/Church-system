"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Bell } from "lucide-react";

import { PageHeader } from "@/components/church/page-header";
import { SectionCard } from "@/components/church/section-card";
import { SectionCardSkeleton } from "@/components/church/skeletons";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import { qk, useNotifications } from "@/lib/queries";
import { cn } from "@/lib/utils";

const when = new Intl.DateTimeFormat("en-KE", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Africa/Nairobi",
});

export default function NotificationsPage() {
  const { data, isLoading } = useNotifications();
  const qc = useQueryClient();
  const readAll = useMutation({
    mutationFn: () => api("/api/v1/notifications/read-all", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.notifications }),
  });
  const items = data?.items ?? [];
  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="Notifications"
        action={
          (data?.unread_count ?? 0) > 0 ? (
            <Button variant="secondary" size="touch" onClick={() => readAll.mutate()}>
              Mark all read
            </Button>
          ) : undefined
        }
      />
      {isLoading ? (
        <SectionCardSkeleton />
      ) : items.length === 0 ? (
        <SectionCard title="All caught up">
          <p className="text-muted-foreground flex items-center gap-3 text-base">
            <Bell className="size-5" aria-hidden="true" />
            No notifications yet.
          </p>
        </SectionCard>
      ) : (
        <SectionCard title={`${data?.unread_count ?? 0} unread`}>
          <ul>
            {items.map((n) => (
              <li
                key={n.id}
                className="border-border flex flex-col gap-1 border-t py-3 first:border-t-0"
              >
                <p
                  className={cn(
                    "text-lg",
                    n.read_at ? "text-foreground" : "text-primary font-bold",
                  )}
                >
                  {n.title}
                </p>
                {n.body && <p className="text-muted-foreground text-base">{n.body}</p>}
                <p className="text-muted-foreground text-sm">
                  {when.format(new Date(n.created_at))}
                </p>
              </li>
            ))}
          </ul>
        </SectionCard>
      )}
    </div>
  );
}
