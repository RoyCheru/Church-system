export type ApiErrorBody = {
  error: { code: string; message: string; details: Record<string, unknown> };
};

export type ScopeValue = "church" | string[];

export type UserRoleAssignment = {
  id: string;
  role_id: string;
  name: string;
  system_key: string | null;
  scope: "church" | "departments";
  departments: { id: string; name: string }[];
  derived: boolean;
};

export type User = {
  id: string;
  display_name: string;
  email: string | null;
  phone: string | null;
  member_id: string | null;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at: string | null;
  roles: UserRoleAssignment[];
};

export type Me = {
  user: User;
  permissions: Record<string, ScopeValue>;
  home: string;
};

export type Role = {
  id: string;
  name: string;
  description: string | null;
  is_system: boolean;
  system_key: string | null;
  permissions: string[];
  user_count: number;
};

export type PermissionDef = {
  key: string;
  group: string;
  description: string;
  is_sensitive: boolean;
};

export type ServiceTime = { weekday: string; time: string; title: string };

export type ChurchSettings = {
  name: string;
  branch: string | null;
  location: string | null;
  logo_url: string | null;
  timezone: string;
  sms_sender_id: string | null;
  sms_rate_cents: number;
  service_times: ServiceTime[];
  rules: Record<string, number>;
  auto_messages: Record<string, boolean>;
};

export type Page<T> = { items: T[]; page: number; page_size: number; total: number };

// --- Phase 2: members, households, departments ---------------------------------------------

export type Category = "man" | "woman" | "child";
export type MemberStatus = "visitor" | "member" | "inactive";

export type MemberDepartment = {
  id: string;
  name: string;
  parent_name: string | null;
  role_in_department: string | null;
  joined_at: string | null;
  leader_kind: "leader" | "assistant" | null;
  /** False when the person only leads the department (no membership row). */
  is_member: boolean;
};

export type MemberSummary = {
  id: string;
  full_name: string;
  category: Category;
  gender: "male" | "female";
  age_group: "adult" | "child";
  status: MemberStatus;
  location: string | null;
  phone: string | null;
  phone_hidden: boolean;
  first_visit_date: string | null;
  departments: MemberDepartment[];
  role_in_department?: string | null;
};

export type MemberRef = { id: string; full_name: string; category: Category };

export type MemberDetail = MemberSummary & {
  birth_year: number | null;
  date_of_birth: string | null;
  became_member_at: string | null;
  membership_approved_by: string | null;
  created_at: string;
  source: string;
  sms_opt_out: boolean;
  consent: {
    status: "pending" | "given" | "withdrawn";
    given_at: string | null;
    method: "form" | "verbal" | "paper" | "app" | null;
    recorded_by: string | null;
  };
  guardian: MemberRef | null;
  invited_by: MemberRef | null;
  children: MemberRef[];
  invited: (MemberRef & { status: MemberStatus })[];
  household: {
    id: string;
    name: string;
    relation: Relation | null;
    members: (MemberRef & { relation: Relation })[];
  } | null;
  has_login: boolean;
  login_active: boolean;
  deletion_request: {
    id: string;
    status: string;
    reason: string | null;
    requested_by: string | null;
    created_at: string;
  } | null;
  can: {
    edit: boolean;
    confirm_membership: boolean;
    view_notes: boolean;
    edit_notes: boolean;
    export: boolean;
    request_deletion: boolean;
    approve_deletion: boolean;
    manage_household: boolean;
    view_giving: boolean;
  };
};

export type MemberCounts = {
  people: number;
  men: number;
  women: number;
  children: number;
  visitors: number;
  inactive: number;
};

export type MemberList = Page<MemberSummary> & {
  counts: MemberCounts;
  can_add: boolean;
  can_search_phone: boolean;
};

export type Relation = "parent" | "child" | "spouse" | "other";

export type Household = {
  id: string;
  name: string;
  members: (MemberRef & { relation: Relation })[];
};

export type PastoralNote = {
  id: string;
  body: string;
  author: string;
  created_at: string;
  updated_at: string;
  can_edit: boolean;
};

export type DeletionRequest = {
  id: string;
  member: { id: string; full_name: string | null };
  reason: string | null;
  status: "pending" | "rejected" | "completed";
  requested_by: string | null;
  decided_by: string | null;
  decided_at: string | null;
  decision_note: string | null;
  created_at: string;
};

export type DepartmentLeader = {
  id: string;
  member_id: string;
  full_name: string;
  kind: "leader" | "assistant";
  has_login: boolean;
};

export type DepartmentNode = {
  id: string;
  name: string;
  description: string | null;
  parent_id: string | null;
  member_count: number;
  direct_member_count: number;
  leaders: DepartmentLeader[];
  can_manage: boolean;
  sub_teams: DepartmentNode[];
};

export type DepartmentTree = {
  items: DepartmentNode[];
  counts: { departments: number; sub_teams: number };
  can_create: boolean;
};

export type DepartmentDetail = DepartmentNode & {
  parent: { id: string; name: string } | null;
  members: MemberSummary[];
  can_create_sub_team: boolean;
};

export type BishopHandover = {
  id: string;
  status: "pending" | "confirmed" | "completed" | "rejected" | "cancelled";
  from: { user_id: string; name: string };
  to: { user_id: string; name: string };
  note: string | null;
  decided_by: { user_id: string; name: string } | null;
  decided_at: string | null;
  previous_role: { id: string; name: string } | null;
  completed_at: string | null;
  created_at: string;
};

export type HandoverState = {
  current: BishopHandover | null;
  items: BishopHandover[];
  placement_roles: { id: string; name: string }[];
};
