export const church = {
  name: 'Banana Hills',
  branch: 'Main Altar',
}

export const currentUser = {
  title: 'Bishop',
  name: 'Kariuki',
  initials: 'SK',
  role: 'bishop' as const,
}

export const nextService = 'Sunday 6 Dec, 9:00 am'

export const checkIn = {
  label: 'Sunday check-in',
  opensAt: '8:00 am',
  ushersAssigned: 2,
  worksOffline: true,
}

export type StatTone = 'default' | 'success' | 'warning'

export type Stat = {
  id: string
  label: string
  value: string
  detail: string
  tone: StatTone
  href?: string
  trend?: 'up' | 'down'
}

export const stats: Stat[] = [
  { id: 'members', label: 'Total members', value: '412', detail: '138 men · 176 women · 98 children', tone: 'default' },
  { id: 'last-sunday', label: 'Last Sunday', value: '286', detail: 'present on 29 Nov', tone: 'default' },
  { id: 'rate', label: 'Attendance rate', value: '68%', detail: '3% vs October', tone: 'success', trend: 'up' },
  { id: 'visitors', label: 'New visitors', value: '14', detail: '5 need follow-up', tone: 'warning', href: '#' },
]

export type MonthlyAttendance = {
  month: string
  men: number
  women: number
  children: number
}

export const monthlyAttendance: MonthlyAttendance[] = [
  { month: 'Jun', men: 78, women: 108, children: 55 },
  { month: 'Jul', men: 82, women: 112, children: 58 },
  { month: 'Aug', men: 70, women: 98, children: 51 },
  { month: 'Sep', men: 85, women: 116, children: 62 },
  { month: 'Oct', men: 88, women: 121, children: 65 },
  { month: 'Nov', men: 90, women: 124, children: 67 },
]

export const lastSunday = {
  total: 286,
  groups: [
    { key: 'men', label: 'Men', count: 92, percent: 32 },
    { key: 'women', label: 'Women', count: 126, percent: 44 },
    { key: 'children', label: 'Children', count: 68, percent: 24 },
  ] as const,
}

export type FollowUpMember = {
  id: string
  name: string
  initials: string
  absentSundays: number
  area: string
  phone: string
}

export const followUp = {
  total: 9,
  members: [
    { id: 'pk', name: 'Peter Kamau', initials: 'PK', absentSundays: 4, area: 'Ruaka', phone: '+254700000001' },
    { id: 'ew', name: 'Esther Wambui', initials: 'EW', absentSundays: 3, area: 'Karuri', phone: '+254700000002' },
    { id: 'bo', name: 'Brian Otieno', initials: 'BO', absentSundays: 3, area: 'Gachie', phone: '+254700000003' },
  ] as FollowUpMember[],
}

export type ChurchEvent = {
  id: string
  weekday: string
  day: string
  month: string
  title: string
  time: string
  venue: string
}

export const upcomingEvents: ChurchEvent[] = [
  { id: 'youth', weekday: 'Fri', day: '4', month: 'Dec', title: 'Youth Fellowship', time: '5:00 pm', venue: 'Church hall' },
  { id: 'carols', weekday: 'Sun', day: '20', month: 'Dec', title: 'Christmas Carol Service', time: '4:00 pm', venue: 'Main sanctuary' },
  { id: 'crossover', weekday: 'Thu', day: '31', month: 'Dec', title: 'Crossover Night', time: '9:00 pm', venue: 'Main sanctuary' },
]

export const collections = {
  month: 'November',
  currency: 'KES',
  total: 412350,
  breakdown: [
    { key: 'tithes', label: 'Tithes', amount: 268400 },
    { key: 'offerings', label: 'Offerings', amount: 118950 },
    { key: 'building', label: 'Building fund', amount: 25000 },
  ],
}
