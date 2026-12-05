import type { DepartmentLeader } from "@/lib/api/types";

/** "Led by Daniel Gitau" / "Led by A and B" / "No leader yet". */
export function leadersLine(leaders: DepartmentLeader[]): string {
  const main = leaders.filter((l) => l.kind === "leader").map((l) => l.full_name);
  const names = main.length ? main : leaders.map((l) => l.full_name);
  if (names.length === 0) return "No leader yet";
  if (names.length === 1) return `Led by ${names[0]}`;
  return `Led by ${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

export function membersLine(n: number): string {
  return `${n} ${n === 1 ? "member" : "members"}`;
}
