export type FieldType = "short_text" | "phone" | "choice" | "date" | "number" | "rating";
export type MapsTo =
  | "full_name"
  | "phone"
  | "location"
  | "gender"
  | "birth_year"
  | "date_of_birth"
  | "department"
  | "consent";
export type FormKind = "general" | "contact_update";
export type ReviewStatus = "pending" | "approved" | "rejected" | "converted" | "reviewed";
export type MatchStatus = "matched" | "several" | "none";

export type FormField = {
  id: string;
  label: string;
  type: FieldType;
  options: string[];
  required: boolean;
  maps_to: MapsTo | null;
  system: boolean;
  has_answers?: boolean;
};

/** A question as the builder holds it before saving (new ones have no id yet). */
export type DraftField = Omit<FormField, "id" | "system" | "has_answers"> & {
  id?: string;
  key: string;
  system?: boolean;
  has_answers?: boolean;
};

export type FormSummary = {
  id: string;
  title: string;
  description: string | null;
  kind: FormKind;
  slug: string;
  public_url: string;
  closes_on: string | null;
  closed_at: string | null;
  open: boolean;
  responses: number;
  pending: number;
  created_at: string;
};

export type FormDetail = FormSummary & { fields: FormField[] };

export type Change = {
  key: string;
  label: string;
  old: string | number | null;
  new: string | number | null;
};

export type FormResponse = {
  id: string;
  form_id: string;
  submitted_at: string;
  answers: { field_id: string; label: string; type: FieldType; value: string; removed: boolean }[];
  phone: string | null;
  match_status: MatchStatus;
  member: { id: string; full_name: string } | null;
  candidates: { id: string; full_name: string; location: string | null }[];
  review_status: ReviewStatus;
  reviewed_by: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  applied: { member_id: string; changes?: Change[]; created?: boolean } | null;
  changes: Change[] | null;
  suggested: {
    full_name: string | null;
    location: string | null;
    gender: string | null;
    birth_year: string | null;
    date_of_birth: string | null;
    phone: string | null;
  };
  can: { approve: boolean; reject: boolean; convert: boolean };
};

export type ResponsePage = {
  items: FormResponse[];
  page: number;
  page_size: number;
  total: number;
  counts: [number, number];
};

export type PublicField = Omit<FormField, "maps_to" | "has_answers">;

export type PublicForm = {
  title: string;
  description: string | null;
  church_name: string;
  open: boolean;
  closes_on: string | null;
  fields: PublicField[];
};
