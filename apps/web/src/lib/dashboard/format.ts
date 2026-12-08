/**
 * Wording for dashboard and report figures (ADR-041). Africa/Nairobi dates; small teams (under
 * 10 people) show counts beside percentages ("3 of 4").
 */

const TZ = "Africa/Nairobi";

/** "2026-12-13" → "13 Dec". Dates from the API are Nairobi calendar dates. */
export function dayMonth(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const date = new Date(Date.UTC(y!, m! - 1, d!));
  return `${d} ${date.toLocaleString("en-GB", { month: "short", timeZone: "UTC" })}`;
}

/** "2026-11-01" → "November" (or "November 2026" with the year). */
export function monthName(iso: string, withYear = false): string {
  const [y, m] = iso.slice(0, 7).split("-").map(Number);
  const date = new Date(Date.UTC(y!, m! - 1, 1));
  return date.toLocaleString("en-GB", {
    month: "long",
    ...(withYear ? { year: "numeric" } : {}),
    timeZone: "UTC",
  });
}

export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? "–" : `${value}%`;
}

/** "▲ 3% vs October" style detail. ``null`` trend → "No figures for October yet". */
export function trendText(trend: number | null, previousMonth: string): string {
  const month = monthName(previousMonth);
  if (trend === null) return `No figures for ${month} to compare`;
  if (trend === 0) return `Same as ${month}`;
  return `${Math.abs(trend)}% ${trend > 0 ? "up" : "down"} on ${month}`;
}

export function changeText(change: number | null, previousMonth: string): string {
  const month = monthName(previousMonth);
  if (change === null) return `No figures for ${month} to compare`;
  if (change === 0) return `Same as ${month}`;
  return `${Math.abs(change)} ${change > 0 ? "more" : "fewer"} than ${month}`;
}

/** "12 of 15" for small groups, else "80%". */
export function share(present: number, total: number, small: boolean): string {
  if (total === 0) return "–";
  const pct = Math.floor((100 * present) / total + 0.5);
  return small ? `${present} of ${total}` : `${pct}%`;
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const first = parts[0]?.[0] ?? "";
  const last = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "";
  return (first + last).toUpperCase();
}

/** Parts of an event time for the date tile and the detail line, in Nairobi. */
export function eventParts(startsAt: string, endsAt?: string | null) {
  const start = new Date(startsAt);
  const fmt = (opts: Intl.DateTimeFormatOptions) =>
    start.toLocaleString("en-GB", { timeZone: TZ, ...opts });
  const time = (d: Date) =>
    d
      .toLocaleString("en-US", { timeZone: TZ, hour: "numeric", minute: "2-digit" })
      .replace(/ /g, " ")
      .toLowerCase();
  return {
    month: fmt({ month: "short" }).toUpperCase(),
    day: fmt({ day: "numeric" }),
    weekday: fmt({ weekday: "long" }),
    weekdayShort: fmt({ weekday: "short" }).toUpperCase(),
    time: endsAt ? `${time(start)} – ${time(new Date(endsAt))}` : time(start),
    date: new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(start),
  };
}

export const CATEGORY_LABEL = { man: "Men", woman: "Women", child: "Children" } as const;
