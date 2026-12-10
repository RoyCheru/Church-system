import type {
  Audience,
  AudiencePerson,
  Message,
  RecipientStatus,
  SkipReason,
} from "@/lib/messages/types";

/** ADR-021: every SMS ends with this line; it counts towards the SMS units. Mirrors the API. */
export const OPT_OUT = " Reply STOP to opt out.";

const GSM_BASIC = new Set(
  "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?" +
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà",
);
const GSM_EXTENDED = new Set("^{}\\[~]|€");

export type Units = { chars: number; units: number; unicode: boolean };

/** SMS parts: GSM-7 160 (153 per part when split), Unicode 70 (67). */
export function smsUnits(text: string): Units {
  const chars = [...text];
  if (chars.every((c) => GSM_BASIC.has(c) || GSM_EXTENDED.has(c))) {
    const n = chars.reduce((sum, c) => sum + (GSM_EXTENDED.has(c) ? 2 : 1), 0);
    return { chars: n, units: n <= 160 ? 1 : Math.ceil(n / 153), unicode: false };
  }
  const n = text.length; // UTF-16 code units, as the phone counts them
  return { chars: n, units: n <= 70 ? 1 : Math.ceil(n / 67), unicode: true };
}

/** Counts for the message box: the longest likely name stands in for {first_name}. */
export function composeUnits(body: string): Units {
  const filled = body
    .replaceAll("{first_name}", "Wanjiru")
    .replaceAll("{church}", "Banana Hills Main Altar")
    .replaceAll("{event}", "Youth Conference")
    .trim();
  return smsUnits(filled + OPT_OUT);
}

export function centsToShillings(cents: number | null | undefined): string {
  const c = cents ?? 0;
  return c % 100 === 0 ? String(c / 100) : (c / 100).toFixed(2);
}

export function shillingsToCents(value: string): number {
  const n = Number.parseFloat(value);
  return Number.isFinite(n) && n > 0 ? Math.round(n * 100) : 0;
}

export function kes(cents: number): string {
  const v = cents / 100;
  return `KES ${v.toLocaleString("en-KE", {
    minimumFractionDigits: cents % 100 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  })}`;
}

export const SKIP_LABEL: Record<SkipReason, string> = {
  opted_out: "asked for no SMS",
  consent_withdrawn: "withdrew consent",
  no_phone: "have no phone number",
  left_out: "were left out",
};

/** The audience to send: with the unticked people, in a stable order (ADR-054). */
export function withLeftOut(audience: Audience, leftOut: ReadonlySet<string>): Audience {
  return leftOut.size ? { ...audience, excluded_ids: [...leftOut].sort() } : audience;
}

/** Review list numbers: who can get SMS, and how many of them are still ticked. */
export function reviewCounts(
  people: readonly AudiencePerson[],
  leftOut: ReadonlySet<string>,
): { reachable: number; ticked: number } {
  const reachable = people.filter((p) => p.skip_reason === null);
  return {
    reachable: reachable.length,
    ticked: reachable.filter((p) => !leftOut.has(p.id)).length,
  };
}

export const STATUS_LABEL: Record<RecipientStatus, string> = {
  queued: "Waiting",
  submitted: "With the phone",
  sent: "Sent",
  delivered: "Delivered",
  failed: "Failed",
  skipped: "Not sent",
  cancelled: "Cancelled",
};

/** "120 of 412 sent" while sending; the outcome once done. */
export function progressText(m: Message): string {
  const c = m.counts;
  if (m.status === "scheduled")
    return `Scheduled for ${c.total} ${c.total === 1 ? "person" : "people"}`;
  if (m.status === "cancelled") return "Cancelled";
  if (m.status === "sending") return `${c.sent + c.failed} of ${c.total} sent`;
  const parts = [`${c.delivered} delivered`];
  const pending = c.sent - c.delivered + c.submitted;
  if (pending > 0) parts.push(`${pending} pending`);
  if (c.failed > 0) parts.push(`${c.failed} failed`);
  return parts.join(" · ");
}

/** Stacked bar shares (delivered / pending / failed), each 0–100. */
export function barShares(m: Message): { delivered: number; pending: number; failed: number } {
  const c = m.counts;
  if (c.total === 0) return { delivered: 0, pending: 0, failed: 0 };
  const pct = (n: number) => (n / c.total) * 100;
  return {
    delivered: pct(c.delivered),
    pending: pct(c.sent - c.delivered + c.submitted + c.queued),
    failed: pct(c.failed),
  };
}

/** Insert a variable at the caret (or the end), with a space before it if needed. */
export function insertAt(body: string, at: number | null, token: string): [string, number] {
  const i = at ?? body.length;
  const before = body.slice(0, i);
  const pad = before && !/\s$/.test(before) ? " " : "";
  const text = `${before}${pad}${token}${body.slice(i)}`;
  return [text, i + pad.length + token.length];
}

const WHEN = new Intl.DateTimeFormat("en-KE", {
  timeZone: "Africa/Nairobi",
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
});

/** "Sat 28 Nov, 6:00 pm" in Nairobi time. */
export function when(iso: string): string {
  const p = Object.fromEntries(WHEN.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
  return `${p.weekday} ${p.day} ${p.month}, ${p.hour}:${p.minute} ${String(p.dayPeriod).toLowerCase()}`;
}

/** The audience as shown on a message ("Everyone", "Choir", "Automatic"). */
export function audienceLabel(m: Message): string {
  const kind = m.audience.kind;
  if (m.source.startsWith("auto:")) return "Automatic";
  if (kind === "resend") return "Resend to failed";
  return m.title;
}
