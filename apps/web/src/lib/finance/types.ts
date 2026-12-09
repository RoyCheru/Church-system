export type CollectionType =
  "tithe" | "offering" | "thanksgiving" | "building_fund" | "special_seed";
export type Method = "cash" | "mpesa";
export type CollectionStatus = "pending_verification" | "verified" | "rejected";

export type Collection = {
  id: string;
  date: string;
  service_id: string | null;
  service: string | null;
  type: CollectionType;
  type_label: string;
  amount_cents: number;
  method: Method;
  mpesa_ref: string | null;
  named: boolean;
  member_id: string | null;
  member_name: string | null;
  note: string | null;
  status: CollectionStatus;
  counted_by: { id: string; name: string | null };
  verified_by: { id: string; name: string | null };
  verified_at: string | null;
  reject_reason: string | null;
  rejected_by: string | null;
  rejected_at: string | null;
  created_at: string;
  can: { verify: boolean; edit: boolean; reject: boolean };
};

export type CollectionPage = {
  items: Collection[];
  total: number;
  page: number;
  page_size: number;
};

export type TypeTotal = { type: CollectionType; label: string; total_cents: number };

export type FinanceSummary = {
  month: string;
  total_cents: number;
  by_type: TypeTotal[];
  previous_month: string;
  previous_total_cents: number;
  change_percent: number | null;
  pending_cents: number;
  pending_count: number;
  trend: { month: string; total_cents: number }[];
};

export type FinanceOptions = {
  date: string;
  verifiers: { id: string; name: string }[];
  services: { id: string; title: string; time: string }[];
  types: { type: CollectionType; label: string }[];
  me: { id: string; name: string | null };
};

export type Giving = {
  year: number;
  years: number[];
  total_cents: number;
  months: { month: string; total_cents: number }[];
  by_type: TypeTotal[];
  gifts: {
    id: string;
    date: string;
    type: CollectionType;
    type_label: string;
    amount_cents: number;
    method: Method;
  }[];
};

export type FinanceAudit = {
  items: {
    id: string;
    action: string;
    entity: string;
    entity_id: string | null;
    actor: string | null;
    before: Record<string, unknown> | null;
    after: Record<string, unknown> | null;
    at: string;
  }[];
  total: number;
};
