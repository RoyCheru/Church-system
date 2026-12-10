import {
  BarChart3,
  Building2,
  CalendarDays,
  ClipboardCheck,
  ClipboardList,
  HeartHandshake,
  LayoutDashboard,
  MessageSquare,
  Settings,
  UserCheck,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import type { Me } from "@/lib/api/types";
import { canViewRoleAdmin, hasAny } from "@/lib/auth/permissions";

export type NavKey =
  | "dashboard"
  | "members"
  | "gate"
  | "attendance"
  | "departments"
  | "followups"
  | "reports"
  | "finance"
  | "messages"
  | "forms"
  | "events"
  | "settings";

export type NavItem = {
  key: NavKey;
  label: string;
  href: string;
  icon: LucideIcon;
  /** Any of these permissions grants access (UI hint; the API enforces). */
  anyOf: readonly string[];
  /** Phase in which the screen is built (for "coming soon" pages). */
  phase: number;
  /** Shown with a lock icon: a restricted area even for those who can open it. */
  restricted?: boolean;
  custom?: (me: Me) => boolean;
};

/** Order follows the v2 desktop sidebar mockup. */
export const NAV_ITEMS: readonly NavItem[] = [
  {
    key: "dashboard",
    label: "Dashboard",
    href: "/dashboard",
    icon: LayoutDashboard,
    anyOf: ["dashboard.church", "dashboard.department"],
    phase: 6,
  },
  {
    key: "members",
    label: "Members",
    href: "/members",
    icon: Users,
    anyOf: ["members.view"],
    phase: 2,
  },
  {
    key: "gate",
    label: "Gate Register",
    href: "/gate",
    icon: ClipboardCheck,
    anyOf: ["attendance.gate", "attendance.view_live"],
    phase: 4,
  },
  {
    key: "attendance",
    label: "Attendance",
    href: "/attendance",
    icon: UserCheck,
    anyOf: ["followups.view", "attendance.backfill"],
    phase: 10,
  },
  {
    key: "departments",
    label: "Departments",
    href: "/departments",
    icon: Building2,
    anyOf: ["departments.manage", "dashboard.department", "meetings.manage"],
    phase: 2,
  },
  {
    key: "followups",
    label: "Follow-up",
    href: "/followups",
    icon: HeartHandshake,
    anyOf: ["followups.view", "visitors.manage"],
    phase: 7,
  },
  {
    key: "reports",
    label: "Reports",
    href: "/reports",
    icon: BarChart3,
    anyOf: ["reports.church", "reports.department"],
    phase: 6,
  },
  {
    key: "finance",
    label: "Finance",
    href: "/finance",
    icon: Wallet,
    anyOf: ["finance.view_totals", "finance.record", "finance.verify"],
    phase: 9,
    restricted: true,
  },
  {
    key: "messages",
    label: "Messages",
    href: "/messages",
    icon: MessageSquare,
    anyOf: ["messages.send"],
    phase: 8,
  },
  {
    key: "forms",
    label: "Forms",
    href: "/forms",
    icon: ClipboardList,
    anyOf: ["forms.manage"],
    phase: 10,
  },
  {
    key: "events",
    label: "Events",
    href: "/events",
    icon: CalendarDays,
    anyOf: ["events.manage", "dashboard.church", "dashboard.department"],
    phase: 6,
  },
  {
    key: "settings",
    label: "Settings",
    href: "/settings",
    icon: Settings,
    anyOf: ["settings.manage", "settings.rules", "roles.manage"],
    phase: 1,
    custom: canViewRoleAdmin,
  },
];

export function canSee(me: Me | null | undefined, item: NavItem): boolean {
  if (!me) return false;
  return hasAny(me, item.anyOf) || (item.custom?.(me) ?? false);
}

export function visibleNav(me: Me | null | undefined): NavItem[] {
  return NAV_ITEMS.filter((item) => canSee(me, item));
}

export function navItem(key: NavKey): NavItem {
  const item = NAV_ITEMS.find((i) => i.key === key);
  if (!item) throw new Error(`Unknown nav key ${key}`);
  return item;
}

/** Mobile bottom nav: Home, Members, Register (raised centre), Messages, More. */
export function bottomNav(me: Me | null | undefined): {
  left: NavItem[];
  center: NavItem | null;
  right: NavItem[];
} {
  const visible = new Set(visibleNav(me).map((i) => i.key));
  const pick = (k: NavKey) => (visible.has(k) ? [navItem(k)] : []);
  return {
    left: [...pick("dashboard"), ...pick("members")],
    center: visible.has("gate") ? navItem("gate") : null,
    right: pick("messages"),
  };
}

export function isActive(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}
