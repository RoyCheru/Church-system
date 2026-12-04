"use client";

import { Menu } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useAuth } from "@/lib/auth/auth-provider";
import { bottomNav, isActive, type NavItem } from "@/lib/nav";
import { cn } from "@/lib/utils";

const HOME_LABEL: Record<string, string> = { dashboard: "Home" };

function BottomNavLink({
  href,
  label,
  icon: Icon,
  active,
}: {
  href: string;
  label: string;
  icon: NavItem["icon"];
  active: boolean;
}) {
  return (
    <li className="flex-1">
      <Link
        href={href}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex min-h-14 flex-col items-center justify-center gap-1 rounded-xl text-sm",
          active ? "text-primary font-bold" : "text-muted-foreground",
        )}
      >
        <Icon className="size-6" strokeWidth={active ? 2.5 : 2} aria-hidden="true" />
        {label}
      </Link>
    </li>
  );
}

export function BottomNav() {
  const pathname = usePathname();
  const { me } = useAuth();
  const { left, center, right } = bottomNav(me);
  const link = (item: NavItem) => (
    <BottomNavLink
      key={item.key}
      href={item.href}
      label={HOME_LABEL[item.key] ?? item.label}
      icon={item.icon}
      active={isActive(pathname, item.href)}
    />
  );
  return (
    <nav
      aria-label="Main"
      className="border-border bg-surface fixed inset-x-0 bottom-0 z-40 border-t-2 pb-[env(safe-area-inset-bottom)] lg:hidden"
    >
      <ul className="mx-auto flex max-w-md items-end px-2 pt-1 pb-1">
        {left.map(link)}
        {center && (
          <li className="flex-1">
            <Link
              href={center.href}
              aria-current={isActive(pathname, center.href) ? "page" : undefined}
              className="text-primary flex flex-col items-center gap-1 text-sm font-bold"
            >
              <span className="border-surface bg-primary text-accent -mt-8 flex size-16 items-center justify-center rounded-full border-4 shadow-lg">
                <center.icon className="size-7" strokeWidth={2.5} aria-hidden="true" />
              </span>
              Register
            </Link>
          </li>
        )}
        {right.map(link)}
        <BottomNavLink href="/more" label="More" icon={Menu} active={isActive(pathname, "/more")} />
      </ul>
    </nav>
  );
}
