# Phase 5: Department meetings and registers (offline)

Status: approved 2026-12-08 · Started 2026-12-07 · Built 2026-12-07

## Goal
A department leader sets up "Worship practice, every Saturday 16:00" once, and each practice appears on its own. At the practice they open the register, mark each person Present, Late or Absent (with a reason), add guests, and save, with or without a signal. The register can be changed for 48 hours (setting); after that it is locked, and only someone with `meetings.manage` can change it, with a note, and the change is audited.

## Flow
1. **Schedules.** On a department's page, a leader with `meetings.manage` adds a weekly schedule: title, type (practice / fellowship / meeting / prayer / other), weekday, time, venue. A periodic job creates each meeting for the next 14 days; opening the meetings list also creates any that are missing, so it does not depend on the cron. Leaders can also add a one-off meeting.
   - Changing a schedule's day or time moves its future meetings that have no marks yet. Pausing or deleting a schedule removes (soft delete) its future meetings with no marks. Meetings with marks are never touched.
2. **My meetings** (`/meetings`). Today's and upcoming meetings in the leader's departments, and recent ones with "6 of 9 present" or "Register not taken". Department switcher when they lead several.
3. **The register** (`/meetings/register?id=…`, ADR-040), as the v2 *Department Register* mockup:
   - Header: department path ("Worship ›"), the meeting ("Worship practice · Sat 5 Dec, 4:00 pm", ADR-015), the leader.
   - Tiles: Present (Late counts as present), Absent with a reason, Absent with no reason yet.
   - Each person: name, their role in the department ("Lead vocals"), a Present / Late / Absent toggle. Absent opens the reason chips: Sick, Travel, Work, Family, No reason given, Other (+ a short note, required for Other).
   - "Mark all present" marks everyone not yet marked.
   - "Add guest": find any member or visitor by name and mark them; they are not added to the department.
   - Bottom bar: "Save register · 6 of 9 present". Each tap is saved on the phone at once; Save sends now and returns to the list. While an absent person has no reason, the bar says "Pick a reason for 1 absent" and those marks wait on the phone.
4. **Who is on the register.** The meeting's department and its sub-teams, members active on the meeting date (Q-21). People marked as guests stay on that meeting's register.
5. **Offline.** The same outbox as the gate (ADR-035). When online, the phone keeps a pack of the leader's meetings from yesterday to 7 days ahead, with their rosters (minimal fields). Marks go out through `POST /sync` (kind `meeting_mark`). Guest search needs a connection.
6. **Lock** (ADR-038). A register is editable until `starts_at + register_lock_hours` (48 by default). The lock is computed from the clock, so a late cron never leaves a register open; a job also stamps `status = locked` for lists. Marks taken on a phone before the lock but synced after it are accepted. After the lock, changes are made online only: `PUT /meetings/{id}/register` with a note, needing `meetings.manage` for that department; every changed mark is audited with before and after.

## API
1. **Models + migration 0006:** `meeting_schedules`, `meetings`, `meeting_attendance` as in DATA_MODEL, plus `meeting_attendance.updated_at` and `updated_by`. Unique (meeting_id, member_id); CHECK absence reason only and always when absent; CHECK note when reason is `other`. Unique (schedule_id, starts_at) for auto meetings.
2. **Schedules:** `GET/POST /departments/{id}/meeting-schedules`, `PATCH/DELETE /meeting-schedules/{id}`. `meetings.manage`, scoped to the department.
3. **Meetings:** `GET /meetings?department_id=&from=&to=` (scoped, with counts), `POST /meetings` (one-off), `GET/PATCH/DELETE /meetings/{id}` (soft delete; marks are kept, ADR-022). `meetings.manage` to change; `meetings.take_register` or `meetings.manage` to read.
4. **Register:** `GET /meetings/{id}/register` (roster + marks + locked flag + lock time). `PUT /meetings/{id}/register` `{marks: [...], note?}`: open → `meetings.take_register`; locked → `meetings.manage` + note, audited per changed mark.
5. **Guests:** `GET /meetings/{id}/guest-search?q=` returns name, category, location only, church-wide (Q-22). `meetings.take_register` for that meeting's department.
6. **Offline pack:** `GET /meetings/offline-pack` → meetings in scope from yesterday to +7 days, each with its roster and current marks.
7. **Sync:** `POST /sync` gains `meeting_mark` items (`id`, `meeting_id`, `member_id`, `status`, `absence_reason`, `note`, `marked_at`). Upsert on (meeting_id, member_id); the later `marked_at` wins (ADR-039); results `ok` / `duplicate` / `rejected` (locked, out of scope, missing reason).
8. **Jobs:** `meetings.ensure` (hourly, 14 days ahead) and `meetings.lock` (stamps status on registers past their lock time).
9. **Permission matrix** extended for every new route; scope tests (leader of A cannot read or mark B's meeting: 404).

## Web
10. **`/meetings`** list and **`/meetings/register?id=…`** register (mockup layout, mobile first, 48 px targets).
11. **Department page:** "Meetings" section with schedules (add, edit, pause) and the next meetings.
12. **Offline:** Dexie version 2 adds `meetings` and `rosters`; the outbox carries `meeting_mark`; offline mode (ADR-035) extends to users who can take a register; the offline shell allows `/gate` and `/meetings`. Logout warns about unsent marks as it does for check-ins.
13. **Locked register:** read-only with "Locked on Mon 7 Dec, 4:00 pm"; holders of `meetings.manage` get "Edit with a note".

## Tests
14. **pytest:** schedule → meetings (frozen time, Nairobi weekdays, DST-free), schedule edits leave marked meetings alone, register rules (reason required, Other needs a note), mark-all, guests, sync upsert and ordering, late sync before lock, locked edit 403 without permission, 400 without note, audit entries, scope, permission matrix.
15. **Vitest:** register state (counts, mark all, absent without reason held back), outbox `meeting_mark` merge.
16. **Playwright** (desktop + Pixel 7): the leader creates a weekly practice, opens it, goes offline, marks the register (one absent with a reason, one late, a guest added before going offline), saves, reconnects, and the server shows the marks; a locked register refuses edits for a leader without `meetings.manage` and accepts them with a note for one who has it.

## Decisions to record
- **ADR-038: register lock.** Computed from `starts_at + register_lock_hours`; marks taken before the lock sync late; locked edits are online only, need `meetings.manage` and a note, and are audited.
- **ADR-039: meeting marks are upserts.** Unlike check-ins, a mark changes (Present → Absent). One row per person per meeting; the latest `marked_at` (clamped to now) wins, so two phones settle on the same answer.
- **ADR-040: offline for leaders.** ADR-035 extends to users with `meetings.take_register`: their meetings pack and the outbox stay on the phone and are wiped on logout.

## Open questions
- **Q-21:** does a department's register include its sub-teams' members (a Praise & Worship fellowship lists the Choir and Instrumentalists too)? *Working assumption:* yes, the department and all its sub-teams.
- **Q-22:** to add a guest, a leader searches all members and visitors by name, seeing only name, category and location (no phone). Is that acceptable, given leaders otherwise see only their own departments? *Working assumption:* yes, with these minimal fields; adding a brand-new person stays with the gate and the Members page.

## Deviations from the mockup
- **Late** is a third button (the brief requires it; the mockup shows Present and Absent only).
- **Header chip** shows the meeting, not "Sun 6 Dec · Main service" (ADR-015).

## Out of scope (later phases)
- The "3 meetings missed in a row" follow-up to the leader (Phase 7).
- Meeting attendance on dashboards and in reports (Phase 6).

## Risks
- **Two leaders, conflicting marks offline:** the later tap wins (ADR-039); acceptable for a register, and both taps are kept as `marked_by`/`marked_at` of the winner only.
- **Phone clocks:** `marked_at` is clamped to now, so a phone set in the future cannot win every conflict.

## Exit criteria
- A leader creates a recurring practice, takes a register offline, and it syncs (automated).
- Locked registers reject edits without permission (403) and require a note with it (automated).

## Outcome
All exit criteria are met:
- **Recurring practice, register offline, syncs:** Playwright (desktop and Pixel 7) has the leader add a weekly meeting on the department page, open today's register, go offline, mark an absence (the Save bar waits for a reason), a late arrival and "Mark all present", see "Offline · N to sync", reconnect, and the server holds exactly those marks. pytest covers schedules in Nairobi time, sync upserts, ordering and clock clamping; Vitest covers the outbox.
- **Locked registers:** pytest: a register taker without `meetings.manage` gets 403 after the lock, a manager without a note gets 400 `note_required`, and with a note the change is saved and audited. Playwright: a locked register is read-only, and "Edit with a note" saves only once a note is given.
- **Also tested:** a register opens again after a reload with no connection; registers opened from further back survive the pack refresh.
- **Checks:** `make check` is green; migrations run up, down and up again on an empty database; `alembic check` reports no drift.
- **Test counts:** 278 pytest, 80 Vitest; the 6 new Playwright meetings tests pass on desktop and Pixel 7.

### Deviations from the plan
- **Register address:** `/meetings/register?id=…` instead of `/meetings/{id}`. A page per id could not open offline from the service worker's cache (Next.js refetches a dynamic page whose cached copy carries another id); one static page reading the id serves every register.
- **No sidebar item:** meetings are reached from each department page ("Open registers"), from More ("Department meetings") and from the offline screen, so the sidebar stays as in the mockup.
- **Roster:** current members of the department and its sub-teams, plus anyone already marked (people who left keep their past marks). Leaders show as "Leader" / "Assistant leader".
- **Locked-register 403 in the browser:** no default role can take registers without managing meetings, so that case is tested in pytest with a custom role.

### Notes for review
- **Q-21** (sub-teams on the register) and **Q-22** (church-wide guest search with minimal fields) resolved with the approval, as built (R-28, R-29).
- **Possible logout on reload (older, Phase 1 behaviour):** while testing, a reload that happened during a token refresh once logged the leader out. The server had rotated the refresh token, but the browser dropped the new cookie as the page unloaded, so the old one was refused. It is rare and was not changed here; a short grace period for the just-rotated token would fix it. Your call whether to do that now.
- **Full browser suite not re-run:** the full Playwright run was stopped at the owner's request. The 6 meetings tests pass. The gate tests last passed in Phase 4 and were not re-run after this phase changed the service worker and offline session. The 4 older members tests still expect the original department names ("Praise & Worship", "Choir").
- **Port 3000 was in use** by another project's dev server while testing, so the app ran on 3100 with `APP_ORIGIN=http://localhost:3100` for the API. Nothing in the repository changed for that.

