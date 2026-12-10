export type AudienceKind =
  "everyone" | "men" | "women" | "department" | "absentees" | "visitors" | "custom";

export type Audience = {
  kind: AudienceKind;
  department_id?: string | null;
  member_ids?: string[];
  /** People unticked on review: left out of this message only (ADR-054). */
  excluded_ids?: string[];
};

/** One person in an audience, for the review list (R-51). */
export type AudiencePerson = {
  id: string;
  full_name: string;
  phone: string | null;
  skip_reason: Exclude<SkipReason, "left_out"> | null;
};

export type AudienceChip = {
  kind: AudienceKind;
  label: string;
  count: number;
  department_id?: string;
  parent_id?: string | null;
};

export type Audiences = { fixed: AudienceChip[]; departments: AudienceChip[] };

export type Template = {
  id: string;
  name: string;
  body: string;
  kind: "custom" | "welcome" | "birthday" | "child_birthday" | "event_reminder" | "we_missed_you";
};

export type SkipReason = "opted_out" | "consent_withdrawn" | "no_phone" | "left_out";

export type Preview = {
  people: number;
  recipients: number;
  skipped: Partial<Record<SkipReason, number>>;
  chars: number;
  units: number;
  unicode: boolean;
  sample: string;
  rate_cents: number;
  cost_cents: number;
};

export type MessageCounts = {
  total: number;
  queued: number;
  submitted: number;
  sent: number;
  delivered: number;
  failed: number;
  skipped: number;
  cancelled: number;
};

export type Message = {
  id: string;
  title: string;
  body: string;
  audience: Record<string, unknown>;
  status: "scheduled" | "sending" | "done" | "cancelled";
  source: string;
  scheduled_for: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  created_by: string | null;
  event_id: string | null;
  resend_of: string | null;
  counts: MessageCounts;
  units: number;
  cost_cents: number;
};

export type MessagePage = { items: Message[]; total: number; page: number; page_size: number };

export type RecipientStatus =
  "queued" | "submitted" | "sent" | "delivered" | "failed" | "skipped" | "cancelled";

export type Recipient = {
  id: string;
  member_id: string;
  name: string | null;
  phone: string | null;
  status: RecipientStatus;
  skip_reason: SkipReason | null;
  failure_reason: string | null;
  units: number;
  updated_at: string;
};

export type RecipientPage = {
  items: Recipient[];
  total: number;
  page: number;
  page_size: number;
};

export type GatewayStatus = {
  provider: "mock" | "android" | "africastalking";
  phone_number: string | null;
  device_name: string | null;
  last_seen_at: string | null;
  checked_at: string | null;
  healthy: boolean;
  message: string | null;
  last_error: string | null;
  rate_cents: number;
};
