/**
 * Department meetings on the phone (Phase 5, ADR-038/039/040): the meetings pack, loading one
 * register, and saving a locked register (online only, with a note).
 */
import { api } from "@/lib/api/client";
import {
  gateDb,
  getMeta,
  setMeta,
  type AbsenceReason,
  type LocalMeeting,
  type MarkStatus,
  type MeetingType,
} from "@/lib/gate/db";
import {
  mergeServerGuests,
  mergeServerMarks,
  type ServerGuest,
  type ServerMark,
} from "@/lib/gate/outbox";

export type MeetingCounts = {
  present: number;
  late: number;
  absent: number;
  marked: number;
  total: number;
  /** Shown beside the counts, never in them (R-49). */
  outside_guests: number;
};

export type MeetingSummary = {
  id: string;
  department_id: string;
  department_name: string;
  schedule_id: string | null;
  title: string;
  type: MeetingType;
  starts_at: string;
  venue: string | null;
  locked: boolean;
  locks_at: string;
  counts: MeetingCounts;
};

type PackMeeting = Omit<LocalMeeting, "can_manage" | "can_convert_guests" | "outside_guests"> & {
  marks: ServerMark[];
  outside_guests: ServerGuest[];
};

export type RegisterView = {
  meeting: Omit<
    LocalMeeting,
    "department" | "people" | "can_manage" | "can_convert_guests" | "outside_guests"
  >;
  department: LocalMeeting["department"];
  people: LocalMeeting["people"];
  marks: ServerMark[];
  outside_guests: ServerGuest[];
  counts: MeetingCounts;
  can_manage: boolean;
  can_convert_guests: boolean;
};

const PACK_AT = "meetings_pack_at";
const HOUR = 60 * 60 * 1000;

/** Download this user's meetings (yesterday to +7 days) with rosters and marks. */
export async function refreshMeetingsPack(): Promise<number> {
  const db = gateDb();
  const pack = await api<{ as_of: string; meetings: PackMeeting[] }>(
    "/api/v1/meetings/offline-pack",
  );
  const queued = new Set(
    (await db.outbox.toArray()).flatMap((e) =>
      e.item.kind === "meeting_mark" ||
      e.item.kind === "meeting_guest" ||
      e.item.kind === "meeting_guest_remove"
        ? [e.item.meeting_id]
        : [],
    ),
  );
  await db.transaction("rw", [db.meetings, db.marks, db.meta], async () => {
    // Drop what the server no longer lists inside the pack's own window (yesterday to +7 days:
    // removed or moved), and anything older than a month. Registers opened from further back
    // stay, and so does any meeting with marks still waiting to be sent.
    const inPack = new Set(pack.meetings.map((m) => m.id));
    const now = Date.now();
    const windowStart = now - 24 * HOUR; // always inside the pack (it starts at midnight yesterday)
    const windowEnd = now + 7 * 24 * HOUR;
    const expired = now - 30 * 24 * HOUR;
    const gone = (await db.meetings.toArray())
      .filter((m) => !inPack.has(m.id) && !queued.has(m.id))
      .filter((m) => {
        const t = Date.parse(m.starts_at);
        return (t >= windowStart && t < windowEnd) || t < expired;
      })
      .map((m) => m.id);
    await db.meetings.bulkDelete(gone);
    await db.marks.where("meeting_id").anyOf(gone).delete();
    for (const entry of pack.meetings) {
      // Marks merge below (they need their own transaction); the meeting row keeps the rest.
      const m: Partial<PackMeeting> = { ...entry };
      delete m.marks;
      delete m.outside_guests;
      const existing = await db.meetings.get(entry.id);
      await db.meetings.put({
        ...(m as LocalMeeting),
        outside_guests: existing?.outside_guests,
        can_manage: existing?.can_manage,
        can_convert_guests: existing?.can_convert_guests,
      });
    }
    await setMeta(PACK_AT, pack.as_of);
  });
  for (const m of pack.meetings) {
    await mergeServerMarks(m.id, m.marks);
    await mergeServerGuests(m.id, m.outside_guests ?? []);
  }
  return pack.meetings.length;
}

export async function packAge(): Promise<string | undefined> {
  return getMeta<string>(PACK_AT);
}

async function storeRegister(view: RegisterView): Promise<void> {
  const db = gateDb();
  const existing = await db.meetings.get(view.meeting.id);
  await db.meetings.put({
    ...view.meeting,
    department: view.department,
    people: view.people,
    outside_guests: existing?.outside_guests,
    can_manage: view.can_manage,
    can_convert_guests: view.can_convert_guests,
  });
  await mergeServerMarks(view.meeting.id, view.marks);
  await mergeServerGuests(view.meeting.id, view.outside_guests ?? []);
}

/** Load one register from the server into the phone (any date the user may see). */
export async function loadRegister(meetingId: string): Promise<RegisterView> {
  const view = await api<RegisterView>(`/api/v1/meetings/${meetingId}/register`);
  await storeRegister(view);
  return view;
}

export type LockedChange = {
  member_id: string;
  status: MarkStatus;
  absence_reason: AbsenceReason | null;
  note: string | null;
};

/** A locked register changes online only, with a note (ADR-038). */
export async function saveLockedEdits(
  meetingId: string,
  marks: LockedChange[],
  note: string,
): Promise<RegisterView> {
  const view = await api<RegisterView>(`/api/v1/meetings/${meetingId}/register`, {
    method: "PUT",
    json: { marks, note },
  });
  await gateDb().marks.bulkDelete(marks.map((m) => `${meetingId}:${m.member_id}`));
  await storeRegister(view);
  return view;
}

/** A locked register's outside guests change online only, with a note (ADR-050). */
export async function addLockedOutsideGuest(
  meetingId: string,
  guest: { full_name: string; note: string | null },
  editNote: string,
): Promise<RegisterView> {
  const view = await api<RegisterView>(`/api/v1/meetings/${meetingId}/outside-guests`, {
    method: "POST",
    json: { ...guest, edit_note: editNote },
  });
  await storeRegister(view);
  return view;
}

export async function removeLockedOutsideGuest(
  guestId: string,
  editNote: string,
): Promise<RegisterView> {
  const view = await api<RegisterView>(`/api/v1/meeting-guests/${guestId}`, {
    method: "DELETE",
    json: { edit_note: editNote },
  });
  await storeRegister(view);
  return view;
}

/** The church office turns an outside guest into a visitor, marked present here (R-49). */
export async function convertOutsideGuest(
  guestId: string,
  details: { gender: "male" | "female"; age_group: "adult" | "child" },
): Promise<RegisterView> {
  const view = await api<RegisterView>(`/api/v1/meeting-guests/${guestId}/convert`, {
    method: "POST",
    json: details,
  });
  await storeRegister(view);
  return view;
}

export type GuestHit = {
  id: string;
  full_name: string;
  category: LocalMeeting["people"][number]["category"];
  location: string | null;
  status: string;
};

export async function searchGuests(meetingId: string, q: string): Promise<GuestHit[]> {
  const res = await api<{ items: GuestHit[] }>(
    `/api/v1/meetings/${meetingId}/guest-search?q=${encodeURIComponent(q)}`,
  );
  return res.items;
}

/** A guest found online joins this meeting's roster on the phone (not the department). */
export async function addGuestToRoster(meetingId: string, guest: GuestHit): Promise<void> {
  const db = gateDb();
  await db.transaction("rw", [db.meetings], async () => {
    const m = await db.meetings.get(meetingId);
    if (!m || m.people.some((p) => p.id === guest.id)) return;
    await db.meetings.put({
      ...m,
      people: [
        ...m.people,
        {
          id: guest.id,
          full_name: guest.full_name,
          category: guest.category,
          role: null,
          is_guest: true,
        },
      ],
    });
  });
}
