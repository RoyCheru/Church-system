import { dayMonth } from "@/lib/dashboard/format";
import type {
  Change,
  DraftField,
  FieldType,
  FormKind,
  FormSummary,
  MapsTo,
  MatchStatus,
  PublicField,
  ReviewStatus,
} from "@/lib/forms/types";
import { formatPhone, normalisePhone } from "@/lib/phone";

export const FIELD_TYPES: { key: FieldType; label: string }[] = [
  { key: "short_text", label: "Short text" },
  { key: "phone", label: "Phone" },
  { key: "choice", label: "Choice" },
  { key: "date", label: "Date" },
  { key: "number", label: "Number" },
  { key: "rating", label: "Rating" },
];

export const TYPE_LABEL = Object.fromEntries(FIELD_TYPES.map((t) => [t.key, t.label])) as Record<
  FieldType,
  string
>;

/** Member attributes a question can fill in, and the question type each needs (ADR-049). */
export const LINKS: { key: MapsTo; label: string; type: FieldType }[] = [
  { key: "full_name", label: "Full name", type: "short_text" },
  { key: "phone", label: "Phone number", type: "phone" },
  { key: "location", label: "Location", type: "short_text" },
  { key: "gender", label: "Gender", type: "choice" },
  { key: "birth_year", label: "Year of birth", type: "number" },
  { key: "date_of_birth", label: "Date of birth", type: "date" },
  { key: "department", label: "Department interest", type: "choice" },
];

/** Links a kind of form may use: general forms only name and phone. */
export function linksFor(kind: FormKind): typeof LINKS {
  return kind === "contact_update"
    ? LINKS
    : LINKS.filter((l) => l.key === "full_name" || l.key === "phone");
}

/** "Phone · used to match the member", "Choice · Worship, Youth", "Short text". */
export function fieldSummary(f: Pick<DraftField, "type" | "options" | "maps_to">): string {
  if (f.maps_to === "phone") return "Phone · used to match the member";
  if (f.maps_to === "consent") return "Yes / No · records SMS consent";
  if (f.maps_to === "department") return "Choice · the church's departments";
  const type = TYPE_LABEL[f.type];
  if (f.type === "choice" && f.options.length) return `${type} · ${f.options.join(", ")}`;
  if (f.type === "rating") return `${type} · 1 to 5`;
  const link = LINKS.find((l) => l.key === f.maps_to);
  return link ? `${type} · updates ${link.label.toLowerCase()}` : type;
}

/** "126 responses · closes 31 Dec", "88 responses · closed 30 Nov". */
export function formMeta(f: FormSummary): string {
  const n = `${f.responses} ${f.responses === 1 ? "response" : "responses"}`;
  if (!f.open) {
    const when = f.closed_at ? f.closed_at.slice(0, 10) : f.closes_on;
    return when ? `${n} · closed ${dayMonth(when)}` : `${n} · closed`;
  }
  return f.closes_on ? `${n} · closes ${dayMonth(f.closes_on)}` : n;
}

type Tone = "neutral" | "success" | "warning" | "error";

export const REVIEW: Record<ReviewStatus, { label: string; tone: Tone }> = {
  pending: { label: "To review", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Rejected", tone: "error" },
  converted: { label: "Added as member", tone: "success" },
  reviewed: { label: "Reviewed", tone: "neutral" },
};

export const MATCH: Record<MatchStatus, { label: string; tone: Tone }> = {
  matched: { label: "Matched", tone: "success" },
  several: { label: "Choose who", tone: "warning" },
  none: { label: "Not on the list", tone: "neutral" },
};

/** How an answer reads in the responses list. */
export function answerText(type: FieldType, value: string): string {
  if (type === "phone") return formatPhone(value);
  if (type === "rating") return `${"★".repeat(Number(value))}${"☆".repeat(5 - Number(value))}`;
  if (type === "date") return dayMonth(value) + " " + value.slice(0, 4);
  return value;
}

export function changeText(c: Change): string {
  const old = c.old === null || c.old === "" ? "nothing" : String(c.old);
  return c.key === "department" ? `Would like to join ${c.new}` : `${old} → ${c.new}`;
}

/** The public form's own check before sending; the API checks again. */
export function checkAnswer(f: PublicField, raw: string): string | null {
  const v = raw.trim();
  if (!v) return f.required ? "Please answer this question." : null;
  if (f.type === "phone" && !normalisePhone(v))
    return "Enter a Kenyan mobile number, e.g. 0712 345 678.";
  if (f.type === "number" && !/^-?\d{1,9}$/.test(v)) return "Enter a whole number.";
  if (f.type === "rating" && !["1", "2", "3", "4", "5"].includes(v)) return "Choose 1 to 5.";
  if (f.type === "short_text" && v.length > 300) return "Please keep it under 300 characters.";
  return null;
}

let seq = 0;
/** A stable key for a question in the builder before it has an id. */
export function draftKey(): string {
  seq += 1;
  return `new-${seq}`;
}

export function newDraft(type: FieldType): DraftField {
  const label = {
    short_text: "New question",
    phone: "Phone number",
    choice: "Choose one",
    date: "Date",
    number: "Number",
    rating: "How would you rate it?",
  }[type];
  return {
    key: draftKey(),
    label,
    type,
    options: type === "choice" ? ["Option 1", "Option 2"] : [],
    required: false,
    maps_to: null,
  };
}

/** Move the question at ``i`` up (-1) or down (+1); the consent question stays last. */
export function move<T extends { system?: boolean }>(list: T[], i: number, step: -1 | 1): T[] {
  const j = i + step;
  if (j < 0 || j >= list.length || list[j]!.system || list[i]!.system) return list;
  const out = [...list];
  [out[i], out[j]] = [out[j]!, out[i]!];
  return out;
}
