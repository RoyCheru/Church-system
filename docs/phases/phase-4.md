# Phase 4: Sunday services and the gate register (offline)

Status: approved 2026-12-07 · Started 2026-12-06 · Built 2026-12-06

## Goal
On Sunday the usher opens the app at the gate and checks people in with one tap each, with or without a signal. New visitors are added in three fields. Everything recorded offline syncs on reconnect with no duplicates, even when two ushers check in the same person. Leaders see who from their team has arrived and can mark early arrivals. Sunday services create themselves from the service times in settings.

## Flow
1. **Before Sunday.** The cron tick creates each service for the coming 7 days from `church_settings.service_times`. Opening the gate also creates today's services if the tick hasn't run, which makes the gate independent of the cron.
2. **At the gate.**
   - The phone downloads the gate list (ADR-012 fields only) and keeps it in IndexedDB.
   - Search runs on the phone: by name, or by the last digits of a phone number.
   - One tap marks a person present and shows the time. Tapping again voids it (ADR-022).
   - Tabs: Not yet arrived / Checked in. Counters: total, men, women, children.
   - "New visitor": name, phone, invited by. This creates a visitor and checks them in.
3. **Offline.**
   - Every action goes into a queue in IndexedDB with a client UUID.
   - A badge shows "Offline · N to sync".
   - On reconnect, the queue is sent in batches to `POST /sync`. Each item reports its own result, and sending the same item twice changes nothing.
4. **Two ushers.**
   - Check-ins are unique per (service, member) among non-voided rows. A second check-in of the same person returns the existing record as "already in", not an error (ADR-007).
   - While online, each phone fetches other ushers' check-ins every 15 seconds.
5. **Close.** "Close register & view summary" closes the service and shows:
   - the totals (men, women, children);
   - the new visitors;
   - for a Sunday with more than one service, unique people across the day as well as per service (ADR-013).

   Offline check-ins made before the close still sync. New check-ins after it are refused.
6. **Leaders.** The gate tab shows the leader's teams for today: "Worship Team today: 18 of 24 arrived", the people not yet arrived with call buttons, and "Mark arrived early" (method `early_arrival_by_leader`, audited).

## API
1. **Migration `0005`:**
   - `services`, `service_attendance` and `jobs`, as in DATA_MODEL.
   - A `sunday_presence` SQL view: one row per member per Nairobi date with a non-voided check-in. This is the only place the ADR-013 rule lives.
2. **Job runner** (ADR-006):
   - `POST /internal/cron/tick` with the `X-Cron-Secret` header (`CRON_SECRET`; the route returns 404 without it).
   - Each tick enqueues due periodic jobs by `dedupe_key`, then runs pending jobs with `FOR UPDATE SKIP LOCKED`, within a time budget.
   - First job: `services.ensure` for the next 7 days.
   - `flask cron-tick` does the same from a shell.
3. **Services:**
   - `GET /services/today` (creates today's services if they are missing) and `GET /services?date=`.
   - `POST /services` for ad-hoc services.
   - `POST /services/{id}/close` and `GET /services/{id}/summary`.
4. **Gate:**
   - `GET /gate/cache?since=` returns ADR-012 fields: id, full name, category, location, last 3 phone digits, status, visit count. With `since`, it returns only rows changed since then, plus ids to remove (deleted, anonymised or merged).
   - `GET /gate/search?q=` for online search. Digits match the whole phone number server-side, so a full number finds the person; the full number is never returned.
   - `GET /services/{id}/attendance?since=`: the check-ins and voids of everyone on this service, for the counters and the other usher's taps.
   - `POST /services/{id}/attendance/{id}/void` (ADR-022).
     - While the register is open, `attendance.gate` is enough.
     - Once it's closed, `attendance.gate` + `members.edit` at church scope + a reason are needed (Q-17 default), and the void is audited.
5. **Sync:** `POST /sync` takes `{items: [...]}`, at most 200 per batch. Each item has a client `id` and a `kind`:
   - `checkin`: `service_id`, `member_id`, `at`. Checked against `attendance.gate`.
   - `void`: `attendance_id`. Open register only; closed-register voids are online only, with a reason.
   - `visitor`: client member `id`, name, phone, `invited_by_member_id`, `service_id`, `at`. Creates a visitor (source `gate`, consent `pending`) and its check-in. Needs `visitors.quick_add`.
   - `early_arrival`: `service_id`, `member_id`. Needs `attendance.mark_early_arrival`, and the member must be in one of the leader's departments.

   Each item returns one of: `ok`, `duplicate` (already applied, or the person was already checked in), `rejected` (with a reason the usher can read), or `conflict`. Times are taken from the phone, but limited to the service's date in Nairobi and never in the future.
6. **Leader live view:** `GET /services/today/live` returns the user's departments (subtrees included): arrived/total and not-arrived members, with phone numbers only for `members.view_contacts`. Scoped by `attendance.view_live`.
7. **Settings:** service times are already editable (`PATCH /settings`). Changing them affects services from the next tick onward, never past or already-open ones.
8. **ADR-033 follow-up:** a member with a check-in counts as "touched", so undoing an import keeps them.
9. **Keep-warm:** `.github/workflows/cron.yml` runs the tick every 15 minutes and pings `/health` every 10 minutes on Sundays 06:00–13:00 Nairobi. It does nothing until the owner sets the `API_URL` variable and the `CRON_SECRET` secret (deploy is Phase 11).

## Web
10. **`/gate`** (ADR-035, offline):
    - Following the v2 Mobile Gate Register mockup.
    - A service picker when there are several services today, and "Start a service" when there are none.
    - Search results appear from the phone's own copy of the list, quickly enough to feel instant (PRD < 100 ms).
    - The visitor quick-add form; void with a confirmation; the "Close register" summary.
11. **Offline storage** (Dexie):
    - IndexedDB holds the gate list, today's services, check-ins, the outbox, and the last signed-in user (gate fields only).
    - All of it is cleared on logout and when a different user logs in.
12. **Offline session** (ADR-035):
    - If the session can't be refreshed because the network is down, as opposed to the server refusing it, the app keeps the last signed-in user and opens the gate in offline mode instead of logging out.
    - Only the gate works offline. Other screens show "You're offline".
    - The outbox syncs as soon as a refresh succeeds.
13. **Service worker** (`public/sw.js`, written by hand; no plugin):
    - It caches the app shell, `/gate`, `/login` and the static assets, so the gate reloads without a signal.
    - It never caches API responses; the gate data lives in IndexedDB.
14. **Leaders:** `/gate` shows the live view to anyone with `attendance.view_live` but without `attendance.gate`. The Secretary and Bishop hold both, so they get a "My teams" tab next to the register.

## Tests
15. **pytest:**
    - Services are created from settings, idempotently, across ticks and in Nairobi time (frozen time, including the Saturday-to-Sunday date change).
    - Cron secret required.
    - Sync:
      - the same batch applied twice produces one record;
      - two ushers checking in the same person produce one record;
      - a void, then a check-in again;
      - late offline items after a close are accepted, new ones refused;
      - visitor plus check-in;
      - a mixed batch with a forbidden item.
    - **AC1 at API level:** 30 check-ins + 2 visitors sent twice produce exactly 32 attendance rows and 2 new members.
    - Gate cache fields (ADR-012) and the usher's 403 on `/members`.
    - Void rules open and closed.
    - Leader scoping on the live view and early arrival.
    - `sunday_presence` counts one person once on a two-service Sunday (AC3).
    - Permission matrix over the new routes.
16. **Vitest** (with `fake-indexeddb`):
    - The outbox: enqueue; tap-again drops an unsent check-in; the retry keeps the same ids; results are applied.
    - Local search by name and phone tail.
    - Counters.
17. **Playwright** (desktop + Pixel 7):
    - The usher goes offline (`context.setOffline`), checks in 30 people and adds 2 visitors, sees "Offline · 32 to sync", goes back online. All 32 sync, and the server shows 32 with no duplicates.
    - Two browser contexts as two ushers check in the same person: one record.
    - The page reloads while offline and the gate still opens.
    - The leader's live view and early arrival.

## Decisions to record
- **ADR-035: offline session and storage for the gate.**
  - The last signed-in user (id, name, permission keys, home) and the gate data are kept in IndexedDB.
  - A failed refresh because of no network is not a logout. A refused refresh (401) is.
  - Everything is cleared on logout or when another user logs in.
  - Only the gate works offline.
- **ADR-036: phone search offline.** The cache keeps only the last 3 digits (ADR-012). Offline, typing digits matches the end of the phone number. Online, a longer number is checked on the server. The mockup shows 4 digits ("…0518"); ADR-012 wins, so the gate shows 3.
- **ADR-037: check-in times and late syncs.** Times come from the phone but are limited to the service date and never in the future. A check-in timed before the close is accepted even if it arrives later; anything newer is refused with "Register closed".

## Open question
- **Q-17** (from Phase 0): after a register is closed, voiding uses `attendance.gate` + `members.edit` at church scope (Secretary and Bishop), with no new permission key. The plan follows that default unless the owner says otherwise.

## Risks
- **iOS Safari** may clear IndexedDB and service-worker caches after about 7 days without use, and its offline support is less reliable. On a phone that hasn't opened the gate that week, the list downloads again when there's signal. Android/Chrome is the target (PRD).
- **Access token expiry while offline.** The token lasts 15 minutes. After that, the outbox waits until a refresh succeeds, which works as long as the refresh cookie (30 days) is valid.
- **Large congregations.** The gate list is about 150 bytes per person, so 3,000 people is about 0.5 MB, fine for IndexedDB. Search stays on the phone.

## Exit criteria
- With the network disabled, an usher checks in 30 people and adds 2 visitors. On reconnect everything syncs, with no duplicates (automated: Playwright and pytest).
- Two ushers checking in the same person produce one record.
- Services appear on their own from settings. Leaders see who from their team has arrived and can mark early arrivals.

## Outcome
All exit criteria are met:
- **Offline, 30 check-ins + 2 visitors:** Playwright (desktop and Pixel 7) turns the network off, checks in 30 people, adds 2 visitors, sees "Offline · 32 to sync", reconnects, and the server reports exactly 32; a reload and another sync leave it at 32. The outbox has the same scenario in Vitest (fake-indexeddb), and pytest covers server idempotency.
- **Two ushers, one record:** two browser contexts check in the same person while offline and reconnect; the server has one record. pytest covers the same at the database (partial unique index) and sync levels.
- **Services and leaders:** services appear from settings (periodic job and on demand); the leader sees their team's arrivals and marks an early arrival (Playwright + pytest scope tests).
- **Also tested:** the gate opens after a reload with no connection (service worker).
- **Checks:** `make check` is green; migrations run up, down and up again on an empty database; `alembic check` reports no drift.
- **Test counts:** 263 pytest, 70 Vitest, 52 Playwright (4 desktop-only settings tests skipped on mobile, as before).

### Deviations from the plan
- **Visitor quick-add** also asks for gender and adult/child (two taps), because the gate counters and the member category need them. The mockup has name and phone only.
- **Phone tail** shows 3 digits, not the mockup's 4 (ADR-036).
- **Visitors are added through `POST /sync`** (kind `visitor`), not a separate `/gate/visitors` route, so they queue offline like check-ins. The live view is `GET /services/today/live`.
- **Offline only for the gate:** other pages show "You're offline" with a button back to the gate.
- **Logout** now sends unsynced gate records first and asks before deleting any that can't be sent.

### Notes for review
- **Q-17** resolved with the approval: voiding after close uses `attendance.gate` + church-scope `members.edit` (Secretary, Bishop) and needs a reason; no new permission key.
- **Demo data:** during hand-testing on 2026-12-06 the Bishop account renamed "Praise & Worship" → "Worshippers" and "Choir" → "Worship Team". Four older members/departments Playwright tests expect the seed names and fail until those are renamed back (or the dev database is reseeded).
