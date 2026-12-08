/** Month grid for the events calendar: Monday first, Nairobi calendar dates (ISO strings). */

export type Cell = { date: string; day: number; weekday: number } | null; // weekday 0 = Monday

function iso(y: number, m: number, d: number): string {
  return `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

/** Weeks of the month ``YYYY-MM``; days outside the month are ``null``. */
export function monthGrid(month: string): Cell[][] {
  const [y, m] = month.split("-").map(Number) as [number, number];
  const first = new Date(Date.UTC(y, m - 1, 1));
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const lead = (first.getUTCDay() + 6) % 7; // Monday = 0
  const cells: Cell[] = Array.from({ length: lead }, () => null);
  for (let d = 1; d <= days; d++) {
    cells.push({ date: iso(y, m, d), day: d, weekday: (lead + d - 1) % 7 });
  }
  while (cells.length % 7) cells.push(null);
  const weeks: Cell[][] = [];
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));
  return weeks;
}

/** ``YYYY-MM`` shifted by ``n`` months. */
export function shiftMonth(month: string, n: number): string {
  const [y, m] = month.split("-").map(Number) as [number, number];
  const index = y * 12 + (m - 1) + n;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
}

/** Today in Nairobi as ``YYYY-MM-DD``. */
export function nairobiToday(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(now);
}

/** First and last day of the month, for ``?from=&to=``. */
export function monthRange(month: string): { from: string; to: string } {
  const [y, m] = month.split("-").map(Number) as [number, number];
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
  return { from: iso(y, m, 1), to: iso(y, m, last) };
}
