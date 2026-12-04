import {
  BarChart3,
  Building2,
  CalendarDays,
  ClipboardCheck,
  ClipboardList,
  Home,
  LayoutDashboard,
  Lock,
  Menu,
  MessageSquare,
  Settings,
  UserPlus,
  Users,
  Wallet,
  type LucideIcon,
} from 'lucide-react'

export type NavItem = {
  label: string
  href: string
  icon: LucideIcon
  active?: boolean
  locked?: boolean
}

export const sidebarItems: NavItem[] = [
  { label: 'Dashboard', href: '#', icon: LayoutDashboard, active: true },
  { label: 'Members', href: '#', icon: Users },
  { label: 'Gate Register', href: '#', icon: ClipboardCheck },
  { label: 'Departments', href: '#', icon: Building2 },
  { label: 'Visitors', href: '#', icon: UserPlus },
  { label: 'Reports', href: '#', icon: BarChart3 },
  { label: 'Finance', href: '#', icon: Wallet, locked: true },
  { label: 'Messages', href: '#', icon: MessageSquare },
  { label: 'Forms', href: '#', icon: ClipboardList },
  { label: 'Events', href: '#', icon: CalendarDays },
  { label: 'Settings', href: '#', icon: Settings },
]

export const bottomNavItems: { left: NavItem[]; center: NavItem; right: NavItem[] } = {
  left: [
    { label: 'Home', href: '#', icon: Home, active: true },
    { label: 'Members', href: '#', icon: Users },
  ],
  center: { label: 'Register', href: '#', icon: ClipboardCheck },
  right: [
    { label: 'Messages', href: '#', icon: MessageSquare },
    { label: 'More', href: '#', icon: Menu },
  ],
}

export { Lock }
