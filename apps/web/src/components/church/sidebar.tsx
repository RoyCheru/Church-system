"use client";

import { Lock } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/lib/auth/auth-provider";
import { isActive, visibleNav } from "@/lib/nav";
import { cn } from "@/lib/utils";

import { Brand } from "./brand";

export function Sidebar() {
  const pathname = usePathname();
  const { me } = useAuth();
  const items = visibleNav(me);
  return (
    <aside className="border-border bg-surface sticky top-0 hidden h-dvh w-64 shrink-0 flex-col gap-6 overflow-y-auto border-r-2 px-4 py-5 lg:flex">
      <div className="px-2">
        <Brand href={me?.home ?? "/"} />
      </div>
      <nav aria-label="Main">
        <ul className="flex flex-col gap-1">
          {items.map((item) => {
            const Icon = item.icon;
            const active = isActive(pathname, item.href);
            return (
              <li key={item.key}>
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex min-h-12 items-center gap-3 rounded-xl px-3 text-base",
                    active
                      ? "bg-primary text-primary-foreground font-bold"
                      : "text-foreground hover:bg-primary-soft",
                  )}
                >
                  <Icon className="size-5 shrink-0" aria-hidden="true" />
                  <span className="flex-1">{item.label}</span>
                  {item.restricted && <Lock className="size-4 shrink-0" aria-label="Restricted" />}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </aside>
  );
}
