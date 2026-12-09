/** Follow-ups and visitors (Phase 7, PRD 5.12). Shapes mirror the API. */

export type FollowupKind =
  | "visitor_not_returned"
  | "member_absent_sundays"
  | "dept_meetings_missed"
  | "membership_suggestion";

export type LogMethod = "call" | "sms" | "visit" | "whatsapp";
export type LogOutcome = "reached" | "no_answer" | "will_come" | "moved_away" | "other";

export type FollowupLog = {
  id: string;
  method: LogMethod;
  outcome: LogOutcome;
  note: string | null;
  by: string | null;
  at: string;
};

export type Followup = {
  id: string;
  kind: FollowupKind;
  status: "open" | "closed";
  opened_at: string;
  closed_at: string | null;
  closed_reason: "auto_returned" | "logged" | "dismissed" | "confirmed" | null;
  closed_by: string | null;
  detail: {
    missed?: number;
    last_seen?: string | null;
    visits?: number;
    reasons?: (string | null)[];
    dismiss_note?: string;
  };
  department: { id: string; name: string | null } | null;
  member: {
    id: string;
    full_name: string;
    category: "man" | "woman" | "child";
    status: string;
    location: string | null;
    phone: string | null;
    departments: string[];
  };
  last_log: FollowupLog | null;
  logs: FollowupLog[] | null;
  log_count: number;
};

export type FollowupPage = { items: Followup[]; page: number; page_size: number; total: number };

export type FollowupSummary = { open: Record<FollowupKind, number>; total: number };

export type VisitorGroup = "need" | "attending" | "followed";
export type VisitorFilter = VisitorGroup | "all";

export type Visitor = {
  id: string;
  full_name: string;
  category: "man" | "woman" | "child";
  location: string | null;
  phone: string | null;
  first_visit_date: string | null;
  invited_by: string | null;
  visits: number;
  last_seen: string | null;
  missed: number;
  sundays: { date: string; present: boolean }[];
  group: VisitorGroup;
  followup_id: string | null;
  last_log: FollowupLog | null;
  membership_suggestion_id: string | null;
};

export type VisitorList = {
  window: string[];
  counts: Record<VisitorFilter, number>;
  items: Visitor[];
  rule: { visitor_missed_sundays: number };
  alert: { title: string; body: string | null; at: string } | null;
};
