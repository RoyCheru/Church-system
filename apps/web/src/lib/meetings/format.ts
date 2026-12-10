import type { AbsenceReason, LocalMark, MarkStatus, MeetingType } from "@/lib/gate/db";
import { markIsComplete } from "@/lib/gate/outbox";

const TZ = "Africa/Nairobi";

/** "Sat 5 Dec, 4:00 pm" in church time, as in the mockup header (ADR-015). */
export function meetingWhen(startsAt: string): string {
  const d = new Date(startsAt);
  const day = new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ,
    weekday: "short",
    day: "numeric",
    month: "short",
  }).format(d);
  return `${day}, ${meetingTime(startsAt)}`;
}

export function meetingTime(startsAt: string): string {
  return new Intl.DateTimeFormat("en-GB", {
    timeZone: TZ,
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  })
    .format(new Date(startsAt))
    .replace(/[\u202f\u00a0]/g, " ")
    .toLowerCase();
}

export function nairobiDay(iso: string | Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(new Date(iso));
}

export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
] as const;

export const MEETING_TYPES: { value: MeetingType; label: string }[] = [
  { value: "practice", label: "Practice" },
  { value: "fellowship", label: "Fellowship" },
  { value: "meeting", label: "Meeting" },
  { value: "prayer", label: "Prayer" },
  { value: "other", label: "Other" },
];

export const REASONS: { value: AbsenceReason; label: string }[] = [
  { value: "sick", label: "Sick" },
  { value: "travel", label: "Travel" },
  { value: "work", label: "Work" },
  { value: "family", label: "Family" },
  { value: "no_reason", label: "No reason given" },
  { value: "other", label: "Other" },
];

export const STATUSES: { value: MarkStatus; label: string }[] = [
  { value: "present", label: "Present" },
  { value: "late", label: "Late" },
  { value: "absent", label: "Absent" },
];

export type RegisterCounts = {
  /** Present or late: they came. */
  came: number;
  late: number;
  absentWithReason: number;
  needsReason: number;
  marked: number;
  total: number;
};

export function registerCounts(marks: LocalMark[], total: number): RegisterCounts {
  let came = 0;
  let late = 0;
  let absentWithReason = 0;
  let needsReason = 0;
  for (const m of marks) {
    if (m.status === "absent") {
      if (markIsComplete(m)) absentWithReason += 1;
      else needsReason += 1;
    } else {
      came += 1;
      if (m.status === "late") late += 1;
    }
  }
  return { came, late, absentWithReason, needsReason, marked: marks.length, total };
}

/** " · 2 outside guests": shown beside a register's counts, never in them (R-49). */
export function outsideText(n: number | undefined): string {
  if (!n) return "";
  return ` · ${n} outside ${n === 1 ? "guest" : "guests"}`;
}
