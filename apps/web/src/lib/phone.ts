/**
 * Kenyan phone normalisation to E.164 (ADR-008). Mirrors apps/api/app/common/phone.py and is
 * tested against the same case table (apps/api/tests/fixtures/phone_cases.json).
 */
export function normalisePhone(raw: string | null | undefined): string | null {
  if (raw == null) return null;
  let s = raw.trim().replace(/[\s\-().]/g, "");
  if (s.startsWith("+")) s = s.slice(1);
  if (!/^\d+$/.test(s)) return null;
  let local: string;
  if (s.startsWith("254")) local = s.slice(3);
  else if (s.startsWith("0")) local = s.slice(1);
  else local = s;
  if (local.length === 9 && (local[0] === "7" || local[0] === "1")) return `+254${local}`;
  return null;
}

/** Display "+254712345678" as "0712 345 678". */
export function formatPhone(e164: string | null | undefined): string {
  if (!e164) return "";
  const local = `0${e164.replace(/^\+254/, "")}`;
  return `${local.slice(0, 4)} ${local.slice(4, 7)} ${local.slice(7)}`;
}
