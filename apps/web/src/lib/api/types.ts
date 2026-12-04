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
