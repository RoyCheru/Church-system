import type {
  ImportBatchInfo,
  Me,
  ImportIssue,
  ImportRowView,
  ImportSummary,
  IssueLevel,
} from "@/lib/api/types";
import { hasAny, hasChurch } from "@/lib/auth/permissions";

export type RowFilter = "all" | "review" | "duplicates";

/** Imports need church-wide `members.import` (the API checks the same). */
export function canImport(me: Me | null | undefined): boolean {
  return hasChurch(me, "members.import");
}

/** Importing people straight in as full members needs `members.approve_membership`. */
export function canImportMembers(me: Me | null | undefined): boolean {
  return hasAny(me, ["members.approve_membership"]);
}

export function isDuplicate(row: ImportRowView): boolean {
  return row.duplicate !== null;
}

export function filterRows(rows: ImportRowView[], filter: RowFilter): ImportRowView[] {
  if (filter === "review") return rows.filter((r) => r.needs_review);
  if (filter === "duplicates") return rows.filter(isDuplicate);
  return rows;
}

/** The issue to show first: errors, then duplicates, then warnings. */
export function leadIssue(row: ImportRowView): ImportIssue | null {
  const rank: Record<IssueLevel, number> = { error: 0, duplicate: 1, warning: 2 };
  return [...row.issues].sort((a, b) => rank[a.level] - rank[b.level])[0] ?? null;
}

/** Card / banner tone: red for errors and duplicates, amber for "please check". */
export function rowTone(row: ImportRowView): "error" | "warning" | "none" {
  if (row.decision === "skip" && !isDuplicate(row)) return "none";
  const lead = leadIssue(row);
  if (!lead) return "none";
  return lead.level === "warning" ? "warning" : "error";
}

export function confidenceTone(confidence: number | null): "good" | "fair" | "poor" | null {
  if (confidence === null) return null;
  if (confidence >= 90) return "good";
  if (confidence >= 70) return "fair";
  return "poor";
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** "18 men · 21 women · 9 children" */
export function categoryLine(s: Pick<ImportSummary, "men" | "women" | "children">): string {
  return [
    plural(s.men, "man", "men"),
    plural(s.women, "woman", "women"),
    plural(s.children, "child", "children"),
  ].join(" · ");
}

/** "Import 47 members" (merges count too: they update an existing member). */
export function importButtonLabel(s: ImportSummary): string {
  const n = s.will_import + s.will_merge;
  return `Import ${plural(n, "member")}`;
}

/** Bottom bar: "3 need review · 1 duplicate will be skipped · 47 members will be added". */
export function bottomLine(s: ImportSummary): string[] {
  const parts: string[] = [];
  if (s.pages_pending > 0) parts.push(`${plural(s.pages_pending, "page")} still to read`);
  if (s.need_review > 0)
    parts.push(`${s.need_review} need${s.need_review === 1 ? "s" : ""} review`);
  if (s.duplicates_skipped > 0)
    parts.push(`${plural(s.duplicates_skipped, "duplicate")} will be skipped`);
  if (s.will_merge > 0) parts.push(`${s.will_merge} will update an existing member`);
  parts.push(`${plural(s.will_import, "member")} will be added`);
  return parts;
}

export function sourceLabel(
  b: Pick<ImportBatchInfo, "source" | "page_count" | "filename">,
): string {
  if (b.source === "image") return `Photo of paper register · ${plural(b.page_count, "page")}`;
  return `Spreadsheet · ${b.filename ?? "file"}`;
}

export type Step = "upload" | "read" | "review" | "save";

export function currentStep(b: Pick<ImportBatchInfo, "status">): Step {
  if (b.status === "reading") return "read";
  if (b.status === "review" || b.status === "failed") return "review";
  return "save";
}

export const STATUS_TEXT: Record<ImportBatchInfo["status"], string> = {
  reading: "Reading pages",
  review: "Waiting for review",
  completed: "Saved",
  undone: "Undone",
  failed: "Could not read",
  cancelled: "Discarded",
};

/** Number of pages still to read, in order. */
export function pendingPages(pages: { page_no: number; status: string }[]): number[] {
  return pages.filter((p) => p.status === "pending").map((p) => p.page_no);
}
