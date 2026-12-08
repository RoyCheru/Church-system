# Phase 6: Role-based dashboard, events, reports, member attendance

Status: approved 2026-12-08 · Started 2026-12-08 · Built 2026-12-08

## Goal
Each person opens the app and sees the figures they are allowed to see, and only those. The Bishop and Secretary see the whole church; a department leader sees their team (with a switcher if they lead several) beside a single church-wide benchmark; an usher goes straight to the gate. The church keeps an events calendar. Leaders and the office produce a monthly attendance report for the church or one department and export it as PDF or Excel. A member's profile gains its Attendance tab.

## Definitions (used everywhere: dashboard, reports, profile)
These are proposed in ADR-041 and tested with fixed data.
- **Sunday:** a Nairobi date with at least one service. "Present on a Sunday" = a live (not voided) check-in at any service that date (ADR-013). Sundays in the future or with no services are not counted.
- **Members:** people with status `member`, not anonymised and not placeholders. Visitors and inactive people are not members. **Total members** = members today, split Men / Women / Children by the computed category (ADR-009).
- **Present on a Sunday** (headcount, "Last Sunday 286") = everyone checked in: members, visitors and inactive people who came.
- **Attendance rate** for a month = the average, over that month's Sundays, of *members present ÷ members on that Sunday* (a member counts from their `became_member_at`, or `created_at` if unset). Trend = this month's rate minus last month's, in percentage points. Before the first Sunday of a month, "this month" means last month.
- **Department rate** = the same, counting only that department's members (and its sub-teams, as Q-21) on each Sunday.
- **Meeting attendance** (department) = marks Present or Late ÷ all marks on registers taken in the period.
- **New visitors** in a month = people whose `first_visit_date` is in that month (PRD §6), whatever their status now.
- **Small teams:** a group with fewer than 10 people shows counts ("3 of 4") instead of only a percentage. The API sends both numbers on every figure, plus `small: true`.

## Dashboard
1. **`GET /api/v1/dashboard?scope=church|department&department_id=`** returns `{scope, viewing, switcher, widgets: [...]}`. Each widget has a `key`, a `kind` and its data. A **widget registry** on the server lists every widget with the permission and scope it needs. The server builds only the widgets the user may see. The web renders whatever comes back, in the order sent.
2. **Church scope** (`dashboard.church`, church-wide):
   - `start_gate` (also needs `attendance.gate`);
   - `total_members` (M / W / C);
   - `last_sunday` (headcount and date);
   - `attendance_rate` (with trend vs last month);
   - `new_visitors` (this month, with the "need follow-up" count, R-30);
   - `monthly_attendance` (average Sunday headcount per month, last 6 months, stacked Men / Women / Children);
   - `last_sunday_breakdown` (donut);
   - `needs_followup` (R-30);
   - `consent_pending` (count of members whose consent is pending, linked to Members);
   - `upcoming_events` (next 4);
   - `finance_month` only with `finance.view_totals`, empty until Phase 9 (R-31).
3. **Department scope** (`dashboard.department` for a department in scope, sub-teams included):
   - the same cards limited to the department: total, last Sunday ("present on 29 Nov · 12 of 15"), rate, new visitors invited by the team's members, monthly chart, donut;
   - plus `meeting_attendance` (last 30 days), `joined_recently` (joined in the last 30 days), `team_followups` (R-30), `church_benchmark` (the church rate as a single number) and `my_attendance` (the viewer's own Sunday rate this year).
4. **Switcher:** "Viewing: Intercessors ▾" lists the departments the user leads (and "Whole church" if they also hold `dashboard.church`). The choice is kept in the address (`?department=`), so a reload stays on it.
5. **Who gets what:** Bishop: church (+ finance); Secretary: church, no finance; department leader and assistant: department only; usher: `GET /dashboard` → 403 and the app opens on the gate (already so). API tests assert the **exact widget list** per role (PRD §5.8 AC1).
6. **Speed:** the dashboard is a handful of grouped queries (no per-member loops); a test seeds about 600 people and 26 Sundays and checks it stays under the PRD's 800 ms.

## Events
7. **Model + migration 0007:** `events` as in DATA_MODEL (title, `department_id` null = whole church, `starts_at`, `ends_at`, venue, description, `reminder_status` none/scheduled/sent, `reminder_scheduled_for`, `reminder_requested_by`, timestamps, `deleted_at`).
8. **API:**
   - `GET /events?from=&to=` (month grid and list): whole-church events plus events of departments in the viewer's scope (R-33).
   - `POST /events`, `PATCH /events/{id}`, `DELETE /events/{id}` (soft delete): `events.manage` for the event's department; a whole-church event needs it at church scope.
   - `POST /events/{id}/reminder` `{send_at}` (same permission) records the reminder as **scheduled** with the audience size ("Send reminder to Elders (14)"). Phase 8 sends it (R-32).
   - **Leaders add events for their departments (R-33):** the Department Leader and Assistant roles gain `events.manage`, scoped to their departments like their other permissions. Migration 0007 adds it to those two system roles in existing databases (sync-permissions never edits existing roles); a role edited in the role editor keeps any other changes.
9. **Web `/events`** as the mockup: month grid with dots (Sundays in blue, today highlighted), "Upcoming this month" cards with the date tile, department chip, and a reminder button or reminder status. Add and edit in a sheet. The `upcoming_events` dashboard card links here.

## Reports
10. **`GET /reports/monthly?month=YYYY-MM&department_id=`**: `reports.church` for the whole church, or `reports.church` / `reports.department` (in scope) for one department. It returns:
    - KPIs: average attendance with the change vs the previous month; attendance rate of N members; new visitors and how many need follow-up; services counted, and whether all registers are closed;
    - per-Sunday headcount against the previous month's average (the dashed line);
    - by department (church) or by member (department: Sundays present of N, meetings present of N);
    - absence reasons from meeting registers;
    - top attenders and frequent absentees (top 10 each; members only);
    - visitors summary by `first_visit_date` (new, returned at least once, became members);
    - per-service counts separately (ADR-013).
11. **Exports:** `GET /reports/monthly.pdf` and `.xlsx`, same parameters, needing `reports.export` as well. Excel uses openpyxl (already a dependency), one sheet per section. PDF uses **ReportLab** (pure Python, no system libraries on Render: ADR-042), A4, the church name and month in the header, the KPIs, the per-Sunday chart and the tables. Each export is audited (ids and the month only).
12. **Web `/reports`** as the mockup: "Whole church / <department>" tabs, the month stepper, KPI tiles, the per-Sunday bar chart with the dashed previous-month average, department bars (below the church average in warning orange), absence-reason chips, and PDF / Excel / Share. **Share** uses the phone's share sheet with the file (Web Share API) and falls back to a download. Nothing is published as a public link.

## Member attendance tab
13. **`GET /members/{id}/attendance`** (who can see the member, as the Details tab): Sunday rate this year (counts "23 of 48 Sundays"), the last 12 Sundays (present / absent per date), meeting absences with reasons (last 12 months), and meeting attendance per department.
14. **`GET /members/{id}/attendance.pdf`** needs `reports.export` too; audited.
15. **Web:** the Attendance tab replaces "coming soon": the rate, a 12-dot grid with dates, per-department bars and the absence list, plus Export PDF.

## Tests
- **pytest:**
  - the definitions above on fixed data: multiple services one Sunday, voided check-ins, visitors in headcount but not the rate, members joining mid-month, empty months;
  - the exact widget list per role and per scope;
  - switcher and scope (a leader asking for another department's dashboard or report gets 404);
  - the events CRUD and reminder permissions;
  - reports: the church and department variants, the export permission, a leader exporting another department (404: PRD §5.10 AC1);
  - the exports open: openpyxl reads the workbook back; the PDF starts with `%PDF` and pypdf extracts the church name and the KPIs;
  - the member attendance tab;
  - the permission matrix for every new route;
  - dashboard timing on the larger seed.
- **Vitest:** formatting of rates, trends and small-team counts; calendar month grid (Monday first, Nairobi dates).
- **Playwright** (desktop and Pixel 7): the dashboard per role (Bishop, Secretary, leader with the switcher, usher sent to the gate); add an event and schedule a reminder; open a report, switch month, and download the PDF and Excel.

## Decisions to record
- **ADR-041:** the attendance definitions above (rate, headcount, members, small teams).
- **ADR-042:** the dashboard widget registry, and PDF via ReportLab.
- **ADR-043:** leaders hold `events.manage` for their departments (R-33), added to existing leader roles by migration.

## Open questions
- **Q-23 (open):** the attendance rate counts members only; visitors count in "present" but not in the rate (assumed above).

Decided by the owner on 2026-12-08:
- **R-30, needs follow-up before Phase 7:** Phase 6 lists members absent 3 or more Sundays in a row (the `member_absent_sundays` setting), computed live from attendance, and counts visitors who have not come back for 2 Sundays (`visitor_missed_sundays`). Phase 7 replaces both with the `followups` table and call logs.
- **R-31, finance card before Phase 9:** in the registry now, shown only with `finance.view_totals`; it reads "No collections recorded yet" until Phase 9.
- **R-32, "Send reminder" before Phase 8:** records the reminder as scheduled, with its audience and time; Phase 8 sends it and marks it "sent".
- **R-33, who adds events:** the Secretary and Bishop for the whole church, and department leaders and assistants for their own departments. Everyone with a dashboard sees whole-church events and their departments' events.

## Deviations from the mockup
- The mockup's check-in card says "2 ushers assigned". The app does not assign ushers to Sundays, so the card shows the next service time instead.
- On the desktop dashboard, the new visitors card reads "in November · N need follow-up", as on mobile, until Phase 7 logs follow-ups.

## Out of scope (later phases)
- Logging calls on follow-ups, the visitors screen and the Monday digest (Phase 7).
- Sending reminders by SMS or WhatsApp (Phase 8).
- Finance figures (Phase 9).
- Giving statements (Phase 9).

## Risks
- **Rate definitions:** if the Bishop counts differently, every figure changes, so the definitions live in one module with their own tests.
- **ReportLab:** adds one dependency. The PDF has charts drawn as simple bars, so no browser engine is needed.
- **Dashboard speed:** on the free database it depends on indexes (`services.date`, `service_attendance (service_id)`); the timing test guards it.

## Exit criteria
- Bishop, Secretary, department leader and usher each get exactly the widgets in brief §6.7 (API tests assert the payload per role).
- The PDF and Excel exports open correctly; a department leader cannot export another department.
- `make check` green; migrations from an empty database; docs and CHANGELOG updated.

## Outcome
All exit criteria are met:
- **Exact widgets per role:** pytest asserts the full list in order.
  - Bishop: church cards plus finance.
  - Secretary: church cards, no finance.
  - Department leader and assistant: the department cards.
  - The Bishop viewing one department: the department cards plus the gate card.
  - Usher, super admin and treasurer: 403.
  - Playwright checks the same on screen for each role, on desktop and Pixel 7.
- **Exports open:** in pytest, openpyxl reads the workbook back (sheet names, KPIs, Sunday counts), and pypdf reads the church name, scope, month and members from the PDF. In Playwright, the downloaded PDF starts with `%PDF` and the Excel file is a valid zip.
- **A leader cannot export another department:** 404, and 403 for the whole church (pytest, PDF and Excel).
- **Figures:** tested on fixed data:
  - two services on one Sunday;
  - voided check-ins;
  - visitors in headcounts but not in the rate;
  - a member joining mid-month;
  - sub-teams in department figures;
  - an empty month;
  - the month before its first Sunday;
  - follow-up thresholds changed in settings.
- **Speed:** with 600 people and 26 Sundays, a warm dashboard request takes under 800 ms (pytest).
- **Checks:** `make check` is green; migrations run up, down and up again on an empty database; `alembic check` reports no drift.
- **Test counts:** 306 pytest, 89 Vitest, and 8 new Playwright tests (4 per device).

### Deviations from the plan
- **Report paths:** `/reports/monthly` (plus `.pdf` and `.xlsx`) and `/reports/options`, instead of the `/reports/attendance` placeholders in API.md.
- **Reminders need `events.manage` only:** the API.md placeholder also required `messages.send`, but leaders schedule reminders for their own departments (R-33) and hold no messaging permission. Phase 8 decides what sending needs.
- **Consent pending** is a church-scope card for holders of `members.view`, as in PRD 5.8. It is not in the mockup; on desktop the church row becomes five cards.
- **Follow-up cards:** they show up to five people, with "and N more" instead of "View all", because the follow-up screen comes in Phase 7. People without a phone number on file get "Open" (their profile) instead of the call button.
- **The demo seed** now dates demo members from 1 January; otherwise they would count only from the day the seed ran, after the seeded Sundays.

### Notes for review
- **Q-23** resolved with the approval, as built (R-34): the rate counts members only; visitors count in "present".
- **Dev database:** services named "Test 12345" on 6 December come from earlier browser test runs, and they inflate "Services counted" for December in the dev report. Reseeding a fresh database removes them.
- **Dev console warning:** in development, Next.js logs "Could not validate … instant navigation" on every page, including older ones such as /members. It comes from the framework's dev checks, not from this phase, and production builds are unaffected.
- **Browser suite:** only the new dashboard tests were run. They sign in once per role because the API allows 10 logins a minute.

