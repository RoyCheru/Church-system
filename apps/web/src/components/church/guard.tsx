"use client";

import { useAuth } from "@/lib/auth/auth-provider";
import { canSee, navItem, type NavKey } from "@/lib/nav";

import { Restricted } from "./restricted";

/** Renders children only if the nav item is visible to this user (UI hint; API enforces). */
export function RequireNav({ nav, children }: { nav: NavKey; children: React.ReactNode }) {
  const { me } = useAuth();
  if (!canSee(me, navItem(nav))) return <Restricted homeHref={me?.home ?? "/"} />;
  return <>{children}</>;
}
