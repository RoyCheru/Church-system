import { monthName } from "@/lib/dashboard/format";
import type { Collection, CollectionType } from "@/lib/finance/types";

export const TYPES: { key: CollectionType; label: string }[] = [
  { key: "tithe", label: "Tithe" },
  { key: "offering", label: "Offering" },
  { key: "thanksgiving", label: "Thanksgiving" },
  { key: "building_fund", label: "Building fund" },
  { key: "special_seed", label: "Special seed" },
];

/** The bar on the month card (mockup order and colours). */
export const TYPE_COLOUR: Record<CollectionType, string> = {
  tithe: "bg-accent",
  offering: "bg-chart-2",
  thanksgiving: "bg-success",
  building_fund: "bg-white",
  special_seed: "bg-on-primary-muted",
};

/** "48,500" or "48500.50" → cents; null when not a positive amount. */
export function parseAmount(text: string): number | null {
  const clean = text.replace(/[,\s]/g, "").replace(/^KES/i, "");
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return null;
  const cents = Math.round(Number.parseFloat(clean) * 100);
  return cents > 0 ? cents : null;
}

/** Live formatting while typing: "48500" → "48,500" (keeps up to 2 decimals). */
export function formatAmountInput(text: string): string {
  const clean = text.replace(/[^\d.]/g, "");
  const [whole = "", ...rest] = clean.split(".");
  const grouped = whole.replace(/^0+(?=\d)/, "").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return rest.length ? `${grouped}.${rest.join("").slice(0, 2)}` : grouped;
}

export function amount(cents: number): string {
  const v = cents / 100;
  return v.toLocaleString("en-KE", {
    minimumFractionDigits: cents % 100 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  });
}

export function kes(cents: number): string {
  return `KES ${amount(cents)}`;
}

/** "▲ 6% vs October" / "▼ 3% vs October" / "Same as October" / null with nothing to compare. */
export function changeVs(change: number | null, previousMonth: string): string | null {
  if (change === null) return null;
  const month = monthName(previousMonth);
  if (change === 0) return `Same as ${month}`;
  return `${change > 0 ? "▲" : "▼"} ${Math.abs(change)}% vs ${month}`;
}

export function shiftMonth(month: string, n: number): string {
  const [y, m] = month.split("-").map(Number);
  const k = y! * 12 + (m! - 1) + n;
  return `${Math.floor(k / 12)}-${String((k % 12) + 1).padStart(2, "0")}`;
}

/** Share of each type in the month total, 0–100. */
export function shares(byType: { type: CollectionType; total_cents: number }[]) {
  const total = byType.reduce((s, t) => s + t.total_cents, 0);
  return byType
    .filter((t) => t.total_cents > 0)
    .map((t) => ({ type: t.type, percent: total ? (t.total_cents / total) * 100 : 0 }));
}

export function statusBadge(c: Collection): {
  tone: "success" | "warning" | "error";
  label: string;
} {
  if (c.status === "verified") return { tone: "success", label: "Verified" };
  if (c.status === "rejected") return { tone: "error", label: "Rejected" };
  return { tone: "warning", label: "Awaiting 2nd counter" };
}

/** "Cash · Mercy Njeri / James Muriuki" etc. */
export function entryDetail(c: Collection): string {
  const parts: string[] = [c.method === "mpesa" ? `M-Pesa ${c.mpesa_ref ?? ""}`.trim() : "Cash"];
  if (c.named) parts.push(c.member_name ?? "Named gift");
  if (c.status === "verified")
    parts.push(`${c.counted_by.name ?? "?"} / ${c.verified_by.name ?? "?"}`);
  else if (c.status === "pending_verification")
    parts.push(`counted by ${c.counted_by.name ?? "?"} · ${c.verified_by.name ?? "?"} to verify`);
  else parts.push(`rejected by ${c.rejected_by ?? "?"}: ${c.reject_reason ?? ""}`);
  return parts.join(" · ");
}

/** Today in Nairobi as YYYY-MM-DD. */
export function nairobiToday(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(now);
}

/** "Sun 6 Dec 2026". */
export function longDay(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(y!, m! - 1, d!));
  return date
    .toLocaleDateString("en-GB", {
      weekday: "short",
      day: "numeric",
      month: "short",
      year: "numeric",
      timeZone: "UTC",
    })
    .replace(",", "");
}
