import type { SundayCount } from "@/lib/dashboard/types";

/** ADR-051: "3 of 4 Sundays (75%)"; "No Sundays yet" when nothing counts. */
export function sundaysText(c: SundayCount): string {
  if (c.sundays === 0) return "No Sundays counted yet";
  const word = c.sundays === 1 ? "Sunday" : "Sundays";
  return `${c.present} of ${c.sundays} ${word} (${c.percent ?? 0}%)`;
}

export const PERIODS = [
  { value: "month", label: "This month" },
  { value: "3months", label: "Last 3 months" },
  { value: "year", label: "This year" },
] as const;

export const ABSENCE_REASONS = [
  { value: "sick", label: "Sick" },
  { value: "travel", label: "Travel" },
  { value: "work", label: "Work" },
  { value: "family", label: "Family" },
  { value: "no_reason", label: "No reason given" },
  { value: "other", label: "Other" },
] as const;

export type AbsenceFilter =
  "all" | "no_reason" | "with_reason" | "visitors" | "missed2" | "missed3";

export const ABSENCE_FILTERS: { value: AbsenceFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "no_reason", label: "No reason" },
  { value: "with_reason", label: "With reason" },
  { value: "visitors", label: "Visitors" },
  { value: "missed2", label: "Missed 2+" },
  { value: "missed3", label: "Missed 3+" },
];

export type AbsentPerson = {
  id: string;
  full_name: string;
  category: "man" | "woman" | "child";
  status: "member" | "visitor";
  consecutive_missed: number;
  last_seen: string | null;
  visits: number | null;
  reason: { reason: string; label: string; note: string | null; service_id: string } | null;
  departments: { id: string; name: string }[];
  phone: string | null;
  followup_id: string | null;
  can_add_reason: boolean;
};

export function filterAbsent(people: AbsentPerson[], f: AbsenceFilter): AbsentPerson[] {
  switch (f) {
    case "no_reason":
      return people.filter((p) => !p.reason);
    case "with_reason":
      return people.filter((p) => p.reason);
    case "visitors":
      return people.filter((p) => p.status === "visitor");
    case "missed2":
      return people.filter((p) => p.consecutive_missed >= 2);
    case "missed3":
      return people.filter((p) => p.consecutive_missed >= 3);
    default:
      return people;
  }
}
