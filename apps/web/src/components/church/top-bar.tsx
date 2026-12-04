"use client";

import { Bell } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/lib/auth/auth-provider";
import { NAV_ITEMS, isActive } from "@/lib/nav";
import { useNotifications } from "@/lib/queries";
import { initials } from "@/lib/text";

import { Brand } from "./brand";

export function TopBar() {
  const { me } = useAuth();
  const pathname = usePathname();
  const { data } = useNotifications();
  const unread = data?.unread_count ?? 0;
  const title = NAV_ITEMS.find((i) => isActive(pathname, i.href))?.label ?? "";
  const name = me?.user.display_name ?? "";
  return (
    <header className="border-border bg-surface sticky top-0 z-30 border-b">
      <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-4 py-2 lg:px-8">
        <div className="lg:hidden">
          <Brand href={me?.home ?? "/"} />
        </div>
        <p className="text-muted-foreground hidden font-bold lg:block">{title}</p>
        <div className="flex items-center gap-2">
          <Link
            href="/notifications"
            className="border-border bg-surface text-foreground hover:bg-primary-soft relative flex size-12 items-center justify-center rounded-full border-2"
            aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
          >
            <Bell className="size-5" aria-hidden="true" />
            {unread > 0 && (
              <span
                className="border-surface bg-error absolute top-2.5 right-2.5 size-3 rounded-full border-2"
                aria-hidden="true"
              />
            )}
          </Link>
          <Link
            href="/more"
            className="bg-primary text-primary-foreground flex size-12 items-center justify-center rounded-full font-bold"
            aria-label={`Account menu for ${name}`}
          >
            {initials(name)}
          </Link>
        </div>
      </div>
    </header>
  );
}
