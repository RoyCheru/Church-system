import type { UserRoleAssignment } from "@/lib/api/types";
import { cn } from "@/lib/utils";

import { StatusBadge } from "../church/status-badge";

const TONE: Record<string, "neutral" | "success" | "warning"> = {
  gate_usher: "success",
  department_leader: "warning",
  assistant_department_leader: "warning",
};

const SHORT: Record<string, string> = {
  department_leader: "Dept leader",
  assistant_department_leader: "Asst. leader",
  gate_usher: "Gate usher",
  super_admin: "Super admin",
  treasurer: "Treasurer",
};

export function RoleBadge({ role }: { role: Pick<UserRoleAssignment, "name" | "system_key"> }) {
  const key = role.system_key ?? "";
  const label = SHORT[key] ?? role.name;
  if (key === "bishop") {
    return (
      <span
        className={cn(
          "border-primary bg-primary text-primary-foreground inline-flex shrink-0 items-center rounded-full border px-3 py-1 text-sm font-bold",
        )}
      >
        {label}
      </span>
    );
  }
  return <StatusBadge tone={TONE[key] ?? "neutral"}>{label}</StatusBadge>;
}
