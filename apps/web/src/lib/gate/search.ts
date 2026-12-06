/**
 * Gate search on the phone (PRD: results in under 100 ms, from the local list).
 *
 * Names: every typed word must start a word of the name ("gra wan" finds Grace Wanjiru), or
 * appear inside it. Digits: matched against the last 3 phone digits, all the phone keeps
 * offline (ADR-012, ADR-036). Longer numbers are checked on the server when online.
 */
import { nameKey, type GatePerson, type LocalCheckin } from "@/lib/gate/db";

export const RESULT_LIMIT = 50;

export function isPhoneQuery(q: string): boolean {
  const compact = q.replace(/[\s+()-]/g, "");
  return compact.length >= 3 && /^\d+$/.test(compact);
}

function score(person: GatePerson, words: string[]): number {
  const key = person.name_key ?? nameKey(person.full_name);
  const parts = key.split(" ");
  let total = 0;
  for (const w of words) {
    if (parts.some((p) => p === w)) total += 3;
    else if (parts.some((p) => p.startsWith(w))) total += 2;
    else if (key.includes(w)) total += 1;
    else return 0;
  }
  return total;
}

export function searchPeople(
  people: GatePerson[],
  query: string,
  limit = RESULT_LIMIT,
): GatePerson[] {
  const q = query.trim();
  if (!q) return [];
  if (isPhoneQuery(q)) {
    const digits = q.replace(/\D/g, "");
    const tail = digits.slice(-3);
    return people.filter((p) => p.phone_last3 === tail).slice(0, limit);
  }
  const words = nameKey(q).split(" ").filter(Boolean);
  return people
    .map((p) => ({ p, s: score(p, words) }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s || a.p.full_name.localeCompare(b.p.full_name))
    .slice(0, limit)
    .map((x) => x.p);
}

export type Counts = { total: number; men: number; women: number; children: number };

export function countCheckins(checkins: LocalCheckin[], people: Map<string, GatePerson>): Counts {
  const c: Counts = { total: 0, men: 0, women: 0, children: 0 };
  for (const ci of checkins) {
    c.total += 1;
    const cat = people.get(ci.member_id)?.category;
    if (cat === "man") c.men += 1;
    else if (cat === "woman") c.women += 1;
    else if (cat === "child") c.children += 1;
  }
  return c;
}

/** "Visitor · 2nd visit", "Woman · Kanunga · …518". */
export function ordinal(n: number): string {
  const v = n % 100;
  const suffix = v >= 11 && v <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
  return `${n}${suffix}`;
}

const CATEGORY_LABEL = { man: "Man", woman: "Woman", child: "Child" } as const;

export function personLine(p: GatePerson): string {
  const parts: string[] = [];
  if (p.status === "visitor") {
    // visit_count is the Sundays before today (the list is downloaded before check-ins).
    parts.push(`Visitor · ${ordinal(p.visit_count + 1)} visit`);
  } else {
    parts.push(CATEGORY_LABEL[p.category]);
  }
  if (p.location) parts.push(p.location);
  if (p.phone_last3) parts.push(`…${p.phone_last3}`);
  return parts.join(" · ");
}
