# Phase 10b: Attendance refinements (R-50)

Status: built, awaiting approval · Started 2026-12-10

## Goal
Three owner refinements to attendance (R-50):
- **A.** Each person's attendance as "X of Y Sundays (Z%)", by month.
- **B.** Office staff can fill in past Sundays.
- **C.** Everyone with follow-up duties can see who was absent last Sunday and why.

## Working assumptions (OPEN_QUESTIONS Q-50a to Q-50c)
- **Who adds reasons:** the Bishop and Secretary at church scope, plus department leaders for their own people. There is no Pastor role.
- **Backfilled check-ins** count as visits and close open Sunday follow-ups (reactivating someone marked inactive), but send no SMS and create no notification themselves.
- **Church and department rates** stay as ADR-041 defines them; only the individual % changes.

## A. Individual attendance % (ADR-051)
- **API:** `GET /members/{id}/attendance?period=month|3months|year&month=YYYY-MM` adds:
  - `period`: kind, start, end, label, present (X), sundays (Y), percent (Z), prev/next month;
  - `trend`: the last 6 months, X/Y/% each.
- **Start date:** `first_visit_date`, else `became_member_at`, else `created_at`. If the person was present earlier than that (backfill), the start moves back to their first presence.
- **Y:** Sundays in the period that have a service, on or after the start date and on or before today.
- **Web:** the member Attendance tab gets the switcher (This month | Last 3 months | This year), previous/next month buttons, "X of Y Sundays (Z%)" and a 6-month mini trend.
- **PDF:** the member PDF shows this month and this year in the same "X of Y Sundays (Z%)" form.

## B. Attendance backfill (ADR-052)
- **Permission and settings:**
  - new permission `attendance.backfill` (Bishop through the all-permissions grant, Secretary added);
  - rule `backfill_previous_months` (default 1: the current and previous month; 0–3);
  - `church_settings.go_live_date` (a date or none), editable in Settings by `settings.manage` or `settings.rules`.
- **Per Sunday:**
  - `GET /backfill/sundays`: the Sundays in the window, each with its services, or none yet;
  - `POST /backfill/sundays/{date}/services`: sets up a past Sunday's services from the service times in settings, if it had none;
  - `GET /services/{id}/backfill`: everyone live (members and visitors), with present/how (gate or backfill) for this service;
  - `PUT /services/{id}/backfill {present: [ids]}`: ticks become `method = backfill` check-ins; unticking a backfilled check-in voids it with the reason "backfill correction". Gate check-ins are shown but can't be changed here. Idempotent and audited.
- **Per member:**
  - `GET /members/{id}/backfill`: the window's Sundays with present/how;
  - `PUT /members/{id}/backfill {dates: [...]}`: present on the first service of each date, set up if missing; unticking voids backfill rows only.
- **Paper register pre-fill:**
  - `POST /services/{id}/backfill/photo` (one photo) reads the page with the existing extraction service (mock in development and tests);
  - each line is matched to live people by phone, then exact name, then a close name (trigram);
  - returns lines with a match (or none) to tick; nothing is saved until the person reviews and saves;
  - the photo isn't stored; each read counts toward the daily page limit and is audited.
- **Rules:** backfill is allowed only for Sundays in the window, on or before today. Gate rules (close, void) are unchanged.
- **Go-live, in the follow-up engine:**
  - absence rules count only Sundays on or after `go_live_date`, or earlier Sundays that have backfilled check-ins;
  - "mark inactive" counts nobody as unseen before the first counted Sunday.
  - With no go-live date set, nothing changes.
- **Web:**
  - an **Attendance** screen (`/attendance`), reached from More and from the dashboard card, with a Sunday picker (previous/next) and tabs **Absent** and **Record attendance** (for backfill holders, in the window);
  - Record attendance uses the gate's search and person rows with tick boxes, plus **Pre-fill from a photo**;
  - the member form (add and edit) gets an optional **"Attendance this month"** section for backfill holders.

## C. Absent last Sunday (ADR-053)
- **New table `service_absence_reasons`:**
  - columns: id, service_id, member_id, reason (sick/travel/work/family/no_reason/other), note, recorded_by, recorded_at;
  - unique (service_id, member_id); a new reason replaces the old one, audited.
- **`GET /services/{id}/absent?department_id=`** (`followups.view`), scoped like follow-ups:
  - **Who is absent:** active members who had joined by that Sunday, plus visitors present on a Sunday in the previous N weeks (rule `absent_visitor_weeks`, default 8), who were present at no service that date.
  - **Each row:** name, category, consecutive Sundays missed (from that Sunday backwards, Sundays with services only, not before the person's start or go-live), last seen, reason (from any service that date), visitor flag and visit count, departments, phone (if the viewer may see contacts), open follow-up id.
  - **Filters** are applied on the phone: All | No reason | With reason | Visitors | Missed 2+ | Missed 3+. Sort: most consecutive missed first.
- **`PUT /services/{id}/absence-reasons/{member_id} {reason, note}`:** `followups.manage` in the member's scope (church, or the leader's departments).
- **Follow-up log:** an optional `absence_reason` on the log body sets the reason for the person's most recent missed Sunday.
- **Dashboard:** widget `absent_last_sunday` (church and department scope, needs `followups.view`): N, the date and the service id; it links to `/attendance?service=…&tab=absent`.
- **Web:**
  - the Absent tab: rows with Call / SMS / Log follow-up / Add reason, and the filter chips;
  - department leaders see their department only, with a department switcher if they lead more than one.

## Data (migration 0014)
- New table `service_absence_reasons`.
- `church_settings.go_live_date`.
- `service_attendance.method` CHECK adds `backfill`.
- New default rules: `backfill_previous_months: 1`, `absent_visitor_weeks: 8`.
- Permission `attendance.backfill`.

## Tests
- **pytest:**
  - A: start date and Sunday counting, periods, the 6-month trend.
  - B: window and permission (a leader gets 403; out of window gets 422); set-up of a past Sunday; tick and untick (gate rows untouched); per-member; photo pre-fill matches the mock; go-live stops false absence follow-ups and false inactive marking.
  - C: absent list contents, the 8-week visitor rule, consecutive count, scope (a leader sees only their department, and adding a reason outside it is refused), the reason set from the follow-up log, the dashboard widget set.
  - Permission matrix rows for every new route.
- **Vitest:** period labels and filters.
- **Playwright** (desktop and mobile):
  - the Secretary backfills a past Sunday;
  - the leader opens Absent from the dashboard and adds a reason;
  - the member tab shows "X of Y Sundays".

## Exit criteria
- Backfill is checked for permission and window.
- Go-live prevents false absence alerts.
- The Absent list matches seeded history, with leaders limited to their department.
- The individual % follows ADR-051.

## Outcome (2026-12-10)
- **API:**
  - migration 0014 (`service_absence_reasons`, `go_live_date`, method `backfill`, `attendance.backfill` granted to existing Bishop and Secretary roles);
  - `app/attendance/backfill.py` and `app/attendance/absent.py`;
  - the go-live date in the follow-up engine;
  - the individual period and trend in `app/reports`;
  - the `absent_last_sunday` widget.
- **Web:**
  - `/attendance` (Absent and Record attendance tabs, Sunday picker, photo pre-fill) and a nav entry "Attendance";
  - the member tab's period switcher and trend;
  - the member form's "Attendance this month";
  - the dashboard card;
  - Settings → Automatic rules → Attendance (go-live date, backfill window, visitor weeks);
  - an optional "Why did they miss Sunday?" when logging a Sunday follow-up.
- **Tests:**
  - pytest: 13 new tests, 9 permission matrix rows, the dashboard widget sets updated;
  - Vitest: 3 new tests (period text, filters), the nav test updated;
  - Playwright: 3 new tests (backfill, Absent with reason, member tab), on desktop and mobile.
- **Small deviations:**
  - Leaders with several departments see them together on the Absent tab, with no switcher. The dashboard card for one department links with that department.
  - Photos read for pre-fill are not stored. They count toward the daily page limit through an audit entry.
