/** Shapes returned by GET /api/v1/dashboard, /events and /reports (Phase 6). */

export type Counts = { total: number; man: number; woman: number; child: number };

export type RateData = {
  percent: number | null;
  present: number;
  possible: number;
  sundays: number;
};

export type EventItem = {
  id: string;
  title: string;
  department_id: string | null;
  department_name: string | null;
  starts_at: string;
  ends_at: string | null;
  venue: string | null;
  description: string | null;
  audience: { name: string; size: number };
  reminder: {
    status: "none" | "scheduled" | "sent";
    scheduled_for: string | null;
    sent_at: string | null;
    message_id?: string | null;
  };
  can_manage: boolean;
};

/** An open follow-up on the dashboard (Phase 7). */
export type FollowupItem = {
  followup_id: string;
  kind:
    | "visitor_not_returned"
    | "member_absent_sundays"
    | "dept_meetings_missed"
    | "membership_suggestion";
  member_id: string;
  full_name: string;
  location: string | null;
  department: string | null;
  missed: number | null;
  visits: number | null;
  phone: string | null;
};

export type FollowupsWidget = {
  rule: number;
  count: number;
  by_kind: Partial<Record<FollowupItem["kind"], number>>;
  items: FollowupItem[];
};

export type MonthBar = {
  month: string;
  label: string;
  sundays: number;
  average: number | null;
  man: number | null;
  woman: number | null;
  child: number | null;
};

export type WidgetData = {
  start_gate: { service_times: { weekday: string; time: string; title: string }[] };
  total_members: Counts & { small: boolean };
  last_sunday: {
    date: string | null;
    present: number;
    members_present?: number;
    members?: number;
    small?: boolean;
  };
  attendance_rate: RateData & {
    month: string;
    trend: number | null;
    previous_month: string;
    members: number;
    small: boolean;
  };
  new_visitors: { month: string; count: number; need_followup: number };
  /** R-50 C: links to that service's Absent tab. */
  absent_last_sunday: {
    date: string | null;
    count: number;
    service_id: string | null;
    department_id?: string | null;
  };
  church_benchmark: { month: string; percent: number | null };
  meeting_attendance: {
    percent: number | null;
    present: number;
    marked: number;
    days: number;
    small: boolean;
  };
  monthly_attendance: { months: MonthBar[] };
  last_sunday_breakdown: Counts & { date: string | null; small: boolean };
  needs_followup: FollowupsWidget;
  team_followups: FollowupsWidget;
  joined_recently: {
    days: number;
    count: number;
    items: { member_id: string; full_name: string; joined: string }[];
  };
  my_attendance: { year?: number; percent: number | null; present: number; sundays: number };
  consent_pending: { count: number };
  upcoming_events: { items: EventItem[] };
  finance_month: {
    month: string;
    available: boolean;
    total_cents: number | null;
    change_percent?: number | null;
    previous_month?: string;
    pending_cents?: number;
    by_type?: { type: string; label: string; total_cents: number }[];
  };
};

export type WidgetKey = keyof WidgetData;

export type Widget = {
  [K in WidgetKey]: { key: K; kind: string; data: WidgetData[K] };
}[WidgetKey];

export type Dashboard = {
  scope: "church" | "department";
  viewing: { id: string; name: string } | null;
  switcher: { id: string | null; name: string }[];
  month: string;
  widgets: Widget[];
};

export type EventList = {
  items: EventItem[];
  can_add: boolean;
  can_add_church: boolean;
  departments: { id: string; name: string }[];
};

export type ReportPerson = {
  member_id: string;
  full_name: string;
  category: "man" | "woman" | "child";
  present: number;
  sundays: number;
  meetings_present: number;
  meetings: number;
};

export type MonthlyReport = {
  month: string;
  previous_month: string;
  scope: "church" | "department";
  department: { id: string; name: string } | null;
  kpis: {
    average_attendance: number | null;
    previous_average: number | null;
    change: number | null;
    rate: RateData;
    members: number;
    small: boolean;
    services_counted: number;
    all_closed: boolean;
  };
  sundays: (Counts & { date: string })[];
  visitors: { new: number; need_followup: number; returned: number; became_members: number };
  absence_reasons: { reason: string; label: string; count: number }[];
  meetings: { percent: number | null; present: number; marked: number };
  top_attenders: ReportPerson[];
  frequent_absentees: ReportPerson[];
  services: {
    id: string;
    date: string;
    time: string;
    title: string;
    status: string;
    present: number;
  }[];
  by_department?: {
    department_id: string;
    name: string;
    parent_id: string | null;
    members: number;
    percent: number | null;
    present: number;
    possible: number;
    sundays: number;
    small: boolean;
    below_church: boolean;
  }[];
  by_member?: ReportPerson[];
  can_export: boolean;
};

export type ReportOptions = {
  church: boolean;
  departments: { id: string; name: string }[];
  can_export_church: boolean;
};

export type MemberAttendance = {
  member_id: string;
  year: { year?: number; percent: number | null; present: number; sundays: number };
  last_12: { date: string; state: "present" | "absent" | "before" }[];
  meetings: {
    department_id: string;
    name: string;
    present: number;
    marked: number;
    percent: number | null;
  }[];
  absences: {
    date: string;
    starts_at: string;
    title: string;
    department: string | null;
    reason: string | null;
    reason_label: string | null;
  }[];
  since: string;
  can_export: boolean;
  /** ADR-051: "X of Y Sundays (Z%)" for the chosen period. */
  period: SundaysPeriod;
  trend: ({ month: string; label: string } & SundayCount)[];
};

export type SundayCount = { present: number; sundays: number; percent: number | null };
export type PeriodKind = "month" | "3months" | "year";
export type SundaysPeriod = SundayCount & {
  kind: PeriodKind;
  start: string;
  end: string;
  label: string;
  prev_month?: string;
  next_month?: string | null;
};
