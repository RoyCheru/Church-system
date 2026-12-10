# Phase 10a: Outside guests at meetings

Status: built, awaiting approval · Started 2026-12-10

## Goal
A meeting register can record someone who is not in the church records and doesn't need to be (a visiting bishop, a guest speaker, a friend of the choir). The register keeps them. Guest search says clearly when nobody matches and offers to add the person as an outside guest.

## Owner decisions (R-49, 2026-12-10; amends R-29 / ADR-040)
- **Kept:** name + optional short note (e.g. "Bishop, guest speaker from Nakuru"). No phone.
- **Counting:** shown, not counted. "14 of 17 present · 2 outside guests"; the department's percentage is unchanged.
- **Separate:** never in Members, birthday SMS, follow-ups, dashboards' people lists or exports of members. Someone with permission (church-scope `members.edit` or `visitors.manage`: the Secretary, the Bishop) can turn one into a visitor.

## Correction
The "duplicate meetings" seen on 2026-12-10 were not a bug. The extra copies were soft-deleted when the schedule was switched off and on (`retire_future`), and only one live meeting exists per date. Dropped from this phase.

## Design (ADR-050)
- **New table `meeting_guests`:**
  - columns: id (made on the phone), meeting_id, full_name, note, added_by, added_at (phone time), removed_at, removed_by, converted_member_id, timestamps;
  - never deleted: removing one sets `removed_at`, and every change is audited.
- **Offline first, like marks:**
  - two new outbox kinds on `POST /sync`: `meeting_guest` (add, idempotent by id) and `meeting_guest_remove`;
  - adding needs no search, so it works with no connection.
- **Lock rule as for marks:**
  - before the lock, anyone who can take that register adds or removes;
  - something added offline before the lock is still accepted;
  - after the lock, `meetings.manage` with a note (`POST`/`DELETE` on `/meetings/{id}/outside-guests`), audited.
- **Register and lists:** the register (`GET /meetings/{id}/register`, offline pack) returns `outside_guests` and `counts.outside_guests`. `GET /meetings` counts include `outside_guests`. Present, late, absent and totals are unchanged.
- **Reports:** the department and church monthly reports show `meetings.outside_guests` beside the meeting rate (screen, PDF and Excel); the rate is unchanged.
- **Make visitor:** `POST /meeting-guests/{id}/convert {gender, age_group}`, with church-scope `members.edit` or `visitors.manage`:
  - creates a visitor (source `meeting`, consent pending) and marks them present at that meeting as a guest;
  - links the outside guest to the new member, so they are no longer listed separately.
  - Migration: allow member source `meeting`.
- **Guest search UI:** when a search finds nobody, it says "Nobody by that name in the church records" and offers **Add "…" as an outside guest** (name prefilled, optional note). Offline, the Add guest button opens straight to the outside-guest form.

## Tests
- **pytest:**
  - an outside guest is saved via sync, idempotent, and shown on the register;
  - counts and rates are unchanged, with `outside_guests` counted separately;
  - removal works; the lock rule applies; locked edits need manage and a note;
  - other departments' leaders are refused;
  - converting needs `members.edit`/`visitors.manage` (a leader gets 403) and creates a visitor plus a mark;
  - outside guests never appear in members, follow-ups or member exports;
  - report counts.
- **Vitest:** outbox handling of the new kinds.
- **Playwright:** the leader searches a name not in the records, adds them as an outside guest, saves, and they are still there after reopening with counts unchanged; the same works offline.

## Exit criteria
An outside guest is saved with the register and shown, not counted (test). Guest search says when nobody matches (test).

## Outcome (2026-12-10)
- **API:**
  - `meeting_guests` (migration 0013, which also allows member source `meeting`);
  - sync kinds `meeting_guest` and `meeting_guest_remove`;
  - online add and remove for locked registers; make visitor;
  - counts and reports carry `outside_guests`.
- **Web:**
  - the outside guests list on the register (Remove, Make visitor);
  - Add guest shows "Nobody by that name…" and offers to add the name as an outside guest; offline it opens straight to that form;
  - the meetings list and Save button show "· N outside guests".
- **Tests:**
  - pytest: 6 new tests, 3 permission matrix rows, exact-count assertions updated;
  - Vitest: 6 new tests;
  - Playwright: 2 new tests (desktop and mobile).
- **Known:** `meetings.spec.ts` "opens again after a reload with no connection" needs a production build (the service worker registers only in production). It times out against `next dev`; this is not a change in this phase.
