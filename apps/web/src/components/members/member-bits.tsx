import type { Category, MemberStatus } from "@/lib/api/types";
import { CATEGORY_LABEL } from "@/lib/members";
import { initials } from "@/lib/text";
import { cn } from "@/lib/utils";

const CATEGORY_TONE: Record<Category, string> = {
  woman: "bg-warning-soft text-warning border-warning/40",
  man: "bg-primary-soft text-primary border-primary/30",
  child: "bg-primary-soft text-primary border-primary/30",
};

/** Man / Woman / Child badge (category is computed, ADR-009). */
export function CategoryBadge({ category }: { category: Category | null }) {
  if (!category) return null;
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-sm font-bold",
        CATEGORY_TONE[category],
      )}
    >
      {CATEGORY_LABEL[category]}
    </span>
  );
}

export function MemberAvatar({
  name,
  category,
  status,
  size = "md",
}: {
  name: string;
  category: Category;
  status?: MemberStatus;
  size?: "md" | "lg";
}) {
  const tone =
    status === "visitor"
      ? "bg-success-soft text-success"
      : category === "woman"
        ? "bg-warning-soft text-warning"
        : "bg-primary-soft text-primary";
  return (
    <span
      aria-hidden="true"
      className={cn(
        "flex shrink-0 items-center justify-center rounded-full font-bold",
        size === "lg" ? "size-20 text-3xl" : "size-12 text-base",
        tone,
      )}
    >
      {initials(name)}
    </span>
  );
}
