import type { Category, DepartmentNode, MemberDepartment, MemberStatus } from "@/lib/api/types";

/** ADR-009: same rule as the API's Member.category; used for the live badge in the form. */
export function categoryOf(gender: string | null | undefined, ageGroup: string | null | undefined) {
  if (ageGroup === "child") return "child" as const;
  if (gender === "male") return "man" as const;
  if (gender === "female") return "woman" as const;
  return null;
}

export const CATEGORY_LABEL: Record<Category, string> = {
  man: "Man",
  woman: "Woman",
  child: "Child",
};

export const STATUS_LABEL: Record<MemberStatus, string> = {
  visitor: "Visitor",
  member: "Active member",
  inactive: "Inactive",
};

/** "Worship › Worship Team" or just "Intercessors". */
export function departmentPath(d: Pick<MemberDepartment, "name" | "parent_name">): string {
  return d.parent_name ? `${d.parent_name} › ${d.name}` : d.name;
}

/** Short line under a member card: "Worship Team · Intercessors" or "First visit 29 Nov". */
export function departmentLine(departments: MemberDepartment[]): string {
  return departments
    .map((d) => (d.leader_kind === "leader" ? `${d.name} · Leader` : d.name))
    .join(" · ");
}

/** Device links for the profile quick actions. */
export function contactLinks(e164: string | null | undefined) {
  if (!e164) return null;
  const digits = e164.replace(/^\+/, "");
  return { call: `tel:${e164}`, sms: `sms:${e164}`, whatsapp: `https://wa.me/${digits}` };
}

const NAIROBI = "Africa/Nairobi";

export function formatDate(iso: string | null | undefined, opts?: Intl.DateTimeFormatOptions) {
  if (!iso) return "";
  const date = iso.length === 10 ? new Date(`${iso}T12:00:00Z`) : new Date(iso);
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: NAIROBI,
    ...opts,
  }).format(date);
}

export function monthYear(iso: string | null | undefined): string {
  return formatDate(iso, { day: undefined, month: "long", year: "numeric" });
}

/** "Adult · born 1988" / "Child · born 12 Mar 2016". */
export function ageLine(m: {
  age_group: "adult" | "child";
  birth_year: number | null;
  date_of_birth: string | null;
}): string {
  const group = m.age_group === "child" ? "Child" : "Adult";
  if (m.date_of_birth) return `${group} · born ${formatDate(m.date_of_birth)}`;
  if (m.birth_year) return `${group} · born ${m.birth_year}`;
  return group;
}

/** Flatten a department tree for pickers: [{id, label}] with sub-teams as "Parent › Child". */
export function flattenDepartments(
  nodes: DepartmentNode[],
  prefix = "",
): { id: string; label: string; depth: number }[] {
  return nodes.flatMap((n) => {
    const label = prefix ? `${prefix} › ${n.name}` : n.name;
    return [
      { id: n.id, label, depth: prefix ? prefix.split(" › ").length : 0 },
      ...flattenDepartments(n.sub_teams, label),
    ];
  });
}

/** Status chips on the members list (PRD 5.2). */
export const MEMBER_CHIPS = [
  { key: "all", label: "All", params: {} },
  { key: "men", label: "Men", params: { category: "man" } },
  { key: "women", label: "Women", params: { category: "woman" } },
  { key: "children", label: "Children", params: { category: "child" } },
  { key: "visitors", label: "Visitors", params: { status: "visitor" } },
  { key: "inactive", label: "Inactive", params: { status: "inactive" } },
] as const;

export type ChipKey = (typeof MEMBER_CHIPS)[number]["key"];

export function memberQuery(opts: {
  q?: string;
  chip?: ChipKey;
  departmentId?: string;
  location?: string;
  page?: number;
  pageSize?: number;
}): string {
  const p = new URLSearchParams();
  if (opts.q?.trim()) p.set("q", opts.q.trim());
  const chip = MEMBER_CHIPS.find((c) => c.key === (opts.chip ?? "all"));
  for (const [k, v] of Object.entries(chip?.params ?? {}) as [string, string][]) p.set(k, v);
  if (opts.departmentId) p.set("department_id", opts.departmentId);
  if (opts.location) p.set("location", opts.location);
  if (opts.page) p.set("page", String(opts.page));
  p.set("page_size", String(opts.pageSize ?? 25));
  return p.toString();
}
