/** Wording for follow-ups and visitors (Phase 7). Dates are Nairobi calendar dates. */

import { dayMonth, plural } from "@/lib/dashboard/format";
import { ordinal } from "@/lib/text";

export { ordinal };
import type { Followup, FollowupKind, LogMethod, LogOutcome, Visitor } from "@/lib/followups/types";

export const KIND_LABEL: Record<FollowupKind, string> = {
  visitor_not_returned: "Visitors not returned",
  member_absent_sundays: "Members absent",
  dept_meetings_missed: "Team meetings missed",
  membership_suggestion: "Ready to become members",
};

export const METHOD_LABEL: Record<LogMethod, string> = {
  call: "Call",
  sms: "SMS",
  visit: "Visit",
  whatsapp: "WhatsApp",
};

export const OUTCOME_LABEL: Record<LogOutcome, string> = {
  reached: "Reached",
  no_answer: "No answer",
  will_come: "Will come",
  moved_away: "Moved away",
  other: "Other",
};

const REASON_LABEL: Record<string, string> = {
  sick: "Sick",
  travel: "Travel",
  work: "Work",
  family: "Family",
  no_reason: "No reason given",
  other: "Other",
};

/** The profile and gate wording: "Visitor · 2nd visit" (PRD 6.2). */
export function visitorBadge(visits: number): string {
  return visits > 0 ? `Visitor · ${ordinal(visits)} visit` : "Visitor";
}

/** "Called 30 Nov · Will come". */
export function logLine(log: { method: LogMethod; outcome: LogOutcome; at: string }): string {
  const verb = { call: "Called", sms: "Texted", visit: "Visited", whatsapp: "WhatsApp" }[
    log.method
  ];
  return `${verb} ${dayMonth(nairobiDate(log.at))} · ${OUTCOME_LABEL[log.outcome]}`;
}

/** An ISO timestamp → its Nairobi calendar date "YYYY-MM-DD". */
export function nairobiDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-CA", { timeZone: "Africa/Nairobi" });
}

export type StatusLine = { text: string; tone: "warning" | "success" | "neutral" };

/** The coloured line on a visitor card. */
export function visitorStatus(v: Visitor, latestSunday: string | null): StatusLine {
  if (v.group === "need") {
    return { text: `Missed last ${plural(v.missed, "Sunday")} — follow up`, tone: "warning" };
  }
  if (v.group === "followed" && v.last_log) {
    return { text: logLine(v.last_log), tone: "neutral" };
  }
  if (v.group === "followed") return { text: "Followed up", tone: "neutral" };
  if (!v.last_seen) return { text: "No visit recorded yet", tone: "neutral" };
  const when =
    v.last_seen === latestSunday ? "Came last Sunday" : `Last came ${dayMonth(v.last_seen)}`;
  return { text: `${when} · ${ordinal(v.visits)} visit`, tone: "success" };
}

/** "First visit 1 Nov · Invited by John Mwangi" (or "Walked in"). */
export function visitorDetail(v: Visitor): string {
  const first = v.first_visit_date ? `First visit ${dayMonth(v.first_visit_date)}` : null;
  const invited = v.invited_by ? `Invited by ${v.invited_by}` : "Walked in";
  return [first, invited].filter(Boolean).join(" · ");
}

/** The reason a follow-up is open, in one line. */
export function followupLine(f: Followup): string {
  const missed = f.detail.missed ?? 0;
  switch (f.kind) {
    case "visitor_not_returned":
      return `Hasn't come back for ${plural(missed, "Sunday")}`;
    case "member_absent_sundays":
      return `Missed ${plural(missed, "Sunday")} in a row`;
    case "membership_suggestion":
      return `Came ${plural(f.detail.visits ?? 0, "Sunday")} · ready to become a member`;
    case "dept_meetings_missed": {
      const team = f.department?.name ? `${f.department.name} ` : "";
      const reasons = [...new Set((f.detail.reasons ?? []).filter(Boolean) as string[])]
        .map((r) => REASON_LABEL[r] ?? r)
        .join(", ");
      const line = `Missed ${missed} ${team}${missed === 1 ? "meeting" : "meetings"} in a row`;
      return reasons ? `${line} · ${reasons}` : line;
    }
  }
}

/** How a closed follow-up ended. */
export function closedLine(f: Followup): string {
  const when = f.closed_at ? ` ${dayMonth(nairobiDate(f.closed_at))}` : "";
  switch (f.closed_reason) {
    case "auto_returned":
      return `Came back${when}`;
    case "confirmed":
      return `Became a member${when}`;
    case "dismissed":
      return `Dismissed${when}${f.closed_by ? ` by ${f.closed_by}` : ""}`;
    case "logged":
      return f.last_log ? logLine(f.last_log) : `Followed up${when}`;
    default:
      return "Closed";
  }
}
