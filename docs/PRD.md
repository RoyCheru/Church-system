# Product Requirements — Banana Hills Main Altar CMS

Version 0.1 · 2026-12-04 · Source: `CLAUDE_CODE_KICKOFF.md` + owner answers (see `DECISIONS.md`).

---

## 1. Problem
Banana Hills Main Altar (Kenya) runs on paper registers and spreadsheets. Sunday attendance is counted on paper at the gate, departments keep their own books, visitors are not followed up consistently, giving is recorded by hand, and messaging is manual. Leaders cannot see who has stopped coming until it is too late, and nobody has a reliable picture of church health month to month.

## 2. Users
| Role | Needs | Default scope |
|---|---|---|
| **Bishop** | Whole-church picture, finance, pastoral oversight, approvals (deletion requests, sensitive grants are notified). | Church |
| **Secretary** | Run member records, imports, visitors, follow-ups, messages, events, forms, reports. No finance. | Church |
| **Department Leader / Assistant** | Their team (incl. sub-teams): who came Sunday, meeting registers, follow-ups for their people. | Their departments |
| **Gate Usher (Protocol)** | Check people in at the gate fast, add visitors, often offline. | Gate only |
| **Super Admin (developer)** | Users, roles, permissions, settings. No finance or pastoral notes by default. | Church (admin only) |

Roles are data; new roles (e.g. Assistant Pastor) are created without code.

## 3. Goals
1. Every Sunday's attendance captured digitally at the gate, even with no network.
2. Every visitor and absent member surfaces as a follow-up to the right person automatically.
3. Department leaders run their own registers and see their team's health.
4. Existing paper registers and spreadsheets are imported in hours, not weeks (AI photo import + sheet import, always human-reviewed).
5. Bishop sees church health and giving totals at a glance; finance has two-person verification and a full audit trail.
6. Messages (SMS now, WhatsApp later) reach the right audience with delivery tracking.
7. Data handled according to the Kenya Data Protection Act 2019.

**Success measures (first 3 months live):** ≥ 90 % of Sundays recorded via the app; median gate check-in < 5 s per person; ≥ 80 % of visitor follow-ups logged within 7 days; 100 % of collections verified by a second counter.

## 4. Non-goals
- Multi-church / SaaS (one `church_settings` row keeps the door open).
- Online giving / M-Pesa Paybill reconciliation, WhatsApp, QR check-in, children pickup codes, native app (see `IDEAS.md`).
- Accounting (ledgers, expenses, budgets). Finance = collections only.
- Public website or member self-service portal (except public forms).

---

## 5. Features and acceptance criteria

Notation: **AC** = acceptance criterion. Every AC with data access implies a server-side permission test.

### 5.1 Authentication and roles (Phase 1)
- Login with phone **or** email + password. Access JWT in memory (~15 min), rotating refresh cookie (ADR-005). Admin-initiated password reset.
- **AC1** Each seeded role logs in and sees only the navigation its permissions allow.
- **AC2** Every endpoint returns 403 (standard error shape) when the permission is missing, regardless of UI.
- **AC3** Super admin can create a role, toggle permissions, assign it to a user with church or department scope — no code change.
- **AC4** Nobody can grant `finance.*` / `pastoral_notes.*` to themselves; only a current holder can grant them; each grant/revoke is audited and notifies the Bishop (ADR-011).
- **AC5** Gate usher's app opens directly on the gate register.
- **AC6** Every user except super admin must be linked to a member record (ADR-020).

### 5.2 Members (Phase 2)
- List: search (name, phone, location); chips All / Men / Women / Children / Visitors / Inactive; department and location filters; empty state; loading skeleton; pagination.
- Add/edit: Full name, Phone, Location, Gender, Adult/Child, optional year of birth / date of birth, departments, status, consent. Category badge updates live.
- Profile tabs: **Details** (Phase 2), **Attendance** (Phase 6), **Giving** (Phase 9).
- Quick actions: Call / SMS / WhatsApp (device links).
- Duplicate warning on save: normalised name + phone.
- **AC1** A department leader can list/view only members of their departments (incl. sub-departments); any other member id returns 404/403.
- **AC2** Secretary can create/edit any member.
- **AC3** Category is never stored; changing gender/age group changes the badge everywhere.
- **AC4** Pastoral notes appear only with `pastoral_notes.view`; edits need `pastoral_notes.edit`.
- **AC5** Gate ushers get 403 on `/members` (ADR-012).

### 5.3 Households and departments (Phase 2)
- Households with relationship labels (parent, child, spouse, other); children linked to a guardian.
- Department tree (department → sub-teams), leader + assistant, member count, attendance bar.
- **AC1** Parent-department leaders see roll-up plus each sub-team; sub-team leaders see only their sub-team.
- **AC2** Adding/removing a leader updates their scoped role in the same transaction (ADR-010).

### 5.4 Imports — sheet (Phase 3)
- Upload CSV/XLSX → auto column mapping with manual override → normalise (phones, names, gender incl. M/F/Male/Female/Mwanaume/Mwanamke) → duplicate detection → **review screen** → import.
- Review: editable rows; amber = needs review, red = error/duplicate; chips All / Needs review / Duplicates; summary line; "Skip duplicates"; "Import N members".
- History with counts and uploader; **undo within 24 h**.
- **AC1** Nothing is written to `members` until the reviewer confirms.
- **AC2** Sample sheet imports produce the expected members; unrecognised gender values are flagged, never guessed silently.
- **AC3** Undo removes exactly the batch's members (if untouched since) and is audited.

### 5.5 Imports — photo of a paper register (Phase 3)
- Upload one or more photos (camera on mobile); originals stored privately and linked to the batch.
- Each page → vision model with strict JSON schema; headings infer gender/age group; ditto marks expanded; unreadable = null.
- Missing gender/age group: suggestion with confidence, flagged "guessed — please confirm".
- Same review screen + page thumbnail.
- Evaluation set + script printing per-field accuracy.
- Cost controls: max pages per batch, downscaling, per-day page limit (settings).
- **AC1** Mock provider used in dev/tests; the eval script runs and prints accuracy.
- **AC2** Model output failing schema validation marks the page failed with a reason; no partial rows saved.
- **AC3** Guesses are never auto-accepted.

### 5.6 Sunday services and gate register (Phase 4)
- Services auto-created per Sunday from settings (multiple per Sunday allowed); ad-hoc services allowed.
- Gate screen: today's service, large search (partial name or phone digits) over a **local cache**, one tap = present (time shown), tap again = void (ADR-022: never deleted; after close only Secretary/Bishop with a reason); tabs Not yet arrived / Checked in; live counter Men / Women / Children; "New visitor" (name, phone, invited by); "Close register" summary.
- Offline: check-ins and visitors queued in IndexedDB with client UUIDs; badge "Offline · N to sync"; auto-sync on reconnect.
- Leader live view: "Worship Team today: 18 of 24 arrived" + not-arrived list with call buttons. Early arrival marking (`early_arrival_by_leader`), counted, tagged, audited.
- Keep-warm pings Sunday 06:00–13:00 Nairobi.
- **AC1** Network disabled: usher checks in 30 people and adds 2 visitors; on reconnect all sync, no duplicates (automated test).
- **AC2** Two ushers checking in the same person → one record.
- **AC3** A member is present for a Sunday if present at any service that date (ADR-013).
- **Attendance backfill** (refinement R-50 B, 2026-12-10, ADR-052; built in Phase 10b):
  - Permission `attendance.backfill` (Bishop, Secretary). Window: the current and previous month (setting).
  - **Per member:** an optional "Attendance this month" set of tick boxes for past Sundays on the add/edit member form.
  - **Per Sunday:** open a past service and tick the members who were present, reusing the gate register screen. It can be pre-filled from a photo of a paper register (the extraction's attendance mode), reviewed before saving.
  - Stored as `service_attendance.method = backfill`, audited.
  - `church_settings.go_live_date`: absence-based follow-up rules only look at Sundays on or after it, or Sundays with backfilled data, so going live doesn't flood alerts.
  - **AC4** A Secretary backfills two past Sundays; a department leader gets 403; a Sunday outside the window is refused; no absence follow-ups are raised for Sundays before go-live without data.

### 5.7 Department meetings and registers (Phase 5)
- Meetings (title, type, date/time, venue) and recurring schedules; job runner creates upcoming meetings.
- Register: Present / Late / Absent; Absent requires reason (Sick, Travel, Work, Family, No reason given, Other + note); Mark all present; guests (members/visitors) without joining the department. Header shows the meeting, e.g. "Worship practice · Sat 5 Dec, 4:00 pm".
- Editable 48 h (setting) then locked; later edits need `meetings.manage` + note, audited.
- Offline via the same queue.
- **AC1** Leader creates a recurring practice, takes a register offline, it syncs.
- **AC2** Locked registers reject edits without permission (403) and require a note with it.

### 5.8 Role-based dashboard (Phase 6)
- `GET /api/v1/dashboard` returns only the widgets the user may see.
- Church scope: total members (M/W/C), last Sunday, attendance rate + trend, new visitors (+ need follow-up), monthly stacked chart, last-Sunday donut, needs-follow-up list, consent-pending count, upcoming events, Start Gate Register; finance card only with `finance.view_totals`.
- Department scope: same, scoped, + meeting attendance, joined in last 30 days, team follow-ups, church-average benchmark, My attendance, department switcher.
- Teams < 10 people show counts ("3 of 4").
- **AC1** API tests assert the exact widget set for Bishop, Secretary, Dept Leader, Usher (usher → no dashboard).

### 5.9 Events (Phase 6)
- Month calendar with dots + list; event title, date/time, venue, department or whole church, description.
- "Send reminder" creates a scheduled message; status Reminder scheduled/sent (sending lands in Phase 8).

### 5.10 Reports (Phase 6)
- Monthly attendance report: church or one department (scope-limited). KPIs; per-Sunday vs previous month average; by department (church) or by member (department); absence reasons; top attenders; frequent absentees; visitors summary (by `first_visit_date`). Per-service counts shown separately.
- Export PDF and Excel.
- **AC1** Exports open correctly; a department leader cannot export another department.

### 5.11 Member attendance tab (Phase 6)
- Sunday % this year, last 12 Sundays grid, absences with reasons, per-department meeting attendance, PDF export.
- **Individual attendance %** (refinement R-50 A, 2026-12-10, ADR-051; built in Phase 10b):
  - Default period: the calendar month, with previous/next navigation; switcher **This month | Last 3 months | This year**.
  - Shown as "X of Y Sundays (Z%)".
  - **Y** = Sundays with a recorded service on or after the person's `first_visit_date` (or join date), leaving out Sundays with no service register. Any service that date = present once (ADR-013).
  - The member profile shows a 6-month mini trend.
  - **AC1** A member who first came mid-month is measured only from that Sunday; a Sunday with no service is not in Y.

### 5.11a Absent last Sunday (refinement R-50 C, 2026-12-10, ADR-053; built in Phase 10b)
- Dashboard card **"Absent last Sunday: N"** → the Attendance screen for that service, **Absent** tab.
- **Absent** = active members, plus visitors seen in the last 8 weeks (setting), who did not attend that Sunday. Inactive people are left out.
- Each row: name, category, consecutive Sundays missed, last seen date, reason badge, visitor badge with visit count, departments; **Call / SMS / Log follow-up / Add reason**.
- Filters: **All | No reason | With reason | Visitors | Missed 2+ | Missed 3+**. Default sort: consecutive Sundays missed, most first.
- New table `service_absence_reasons` (service_id, member_id, reason, note, recorded_by, recorded_at). A reason can be added by the Bishop or Secretary (church scope) or by the member's department leader (scoped). A logged follow-up outcome may set it.
- Department leaders get the same view, limited to their department.
- **AC1** The list matches seeded history with frozen time; a leader sees only their department and cannot add a reason for someone outside it (403/404).

### 5.12 Follow-up engine and visitor lifecycle (Phase 7)
- Rules (thresholds in settings, defaults in §6): visitor not returned, member absent Sundays, department meetings missed (→ that department's leader), membership suggestion after N visits, auto-inactive after N weeks (reversible on check-in), auto-close on return.
- Visitors screen: filters Need follow-up / Attending / Followed up / All; visit count, last 6 Sundays bars, first visit, invited by, status line, Call / SMS / Log follow-up. UI shows "Visitor · 2nd visit".
- Membership is confirmed by a person (who + when recorded); never auto-promoted.
- In-app notifications + optional Monday 08:00 SMS digest; welcome SMS the Monday after a first visit (toggle).
- **AC1** With seeded history and frozen time, the cron produces exactly the expected follow-ups.
- **AC2** Changing thresholds in settings changes the outcome.
- **AC3** Re-running a tick never duplicates follow-ups.

### 5.13 Messaging — SMS (Phase 8)
- Compose: audience chips (Everyone, Men, Women, department, Absentees, Visitors, custom), templates with variables, character counter + SMS units, recipient count, cost estimate (rate in settings), send now / schedule.
- Delivery tracking via Africa's Talking webhook (queued/sent/delivered/failed + reason); history with stacked status bar; resend to failed; credit balance.
- Automatic: event reminders, welcome visitor, birthday (adults with full DOB), child birthday to guardian (separate toggle, default off, ADR-025), "we missed you" (optional) — each toggleable.
- **Review recipients (R-51):** before sending or scheduling, the sender can open the audience's list and untick people. They are left out of this message only (shown as "Left out" on its People list). The count and cost update. Future messages are unaffected (ADR-054).
- Every SMS ends with a short opt-out line (ADR-021).
- Opt-out respected; rate-limited batches; idempotency key per message+recipient.
- **AC1** Sandbox send shows delivered/failed from the webhook.
- **AC2** Retried cron ticks never send twice.
- **AC3** Opted-out members are never messaged.

### 5.14 Finance (Phase 9)
- Record collection: date, service, type, amount, method (Cash / M-Pesa + ref), member (named tithes), counted by, verified by.
- Second counter notified; must confirm before `verified`. `counted_by ≠ verified_by` enforced server-side.
- Counters/verifiers: the Bishop and users given the seeded "Treasurer / Finance Counter" role (`finance.record`, `finance.verify`), ADR-019.
- Monthly totals by type, trend, entries with Verified / Awaiting 2nd counter badges; member Giving tab; statement PDF.
- Records never deleted; full audit; every individual-giving view logged.
- **AC1** Same person cannot count and verify.
- **AC2** Super admin and department leaders get 403 on every finance endpoint by default.
- **AC3** Every `finance.view_individual` read writes an audit entry.

### 5.15 Forms (Phase 10)
- Builder (short text, phone, choice, date, number, rating; required; ordering); public link (no login) + QR; close date; responses table; Excel export.
- Match by phone; contact-update responses propose changes that a secretary approves; unmatched responses can become new members after review.
- **AC1** A contact-update response changes a member only after approval.
- **AC2** An unmatched response can become a new member.

### 5.16 Settings (Phases 1, 7, 8)
- Church profile (name, logo, location, service times, SMS sender ID, SMS rate).
- Users: invite, deactivate, assign roles with scope.
- Role editor ("What each role can do"), sensitive changes notify the Bishop.
- Rule thresholds (§6) and automatic message toggles.
- Alert recipients per alert type (ADR-023).
- Data & privacy: consent tracking, export all data (Excel, `members.export_data`), backup status, deletion requests, retention periods (ADR-024).

### 5.17 Data protection (all phases; Kenya DPA 2019)
- Consent per member: status pending/given/withdrawn, date, method, recorded by (ADR-021). Imported members start pending; consent is captured via the contact-update form or recorded verbally by the Secretary. Church-scope dashboards show the pending count. Children linked to a guardian.
- Minimum data per role (scoping; usher cache limited per ADR-012).
- Export a member's data (`members.export_data`, audited); delete-on-request by anonymisation with Bishop approval (`members.approve_deletion`, ADR-014).
- Retention periods configurable (ADR-024, provisional).
- Audit log for sensitive reads and all writes.

---

## 6. Business rules and default thresholds (editable in settings)
| Rule | Default |
|---|---|
| Visitor follow-up after N missed Sundays (after last visit) | 2 |
| Suggest membership after N visits | 4 |
| Member absence alert after N consecutive Sundays | 3 |
| Mark inactive after N weeks without attendance | 8 |
| Department meetings missed in a row → leader follow-up | 3 |
| Register lock after N hours | 48 |
| Welcome SMS (Monday after first visit) | on |
| Birthday SMS (adults) | on |
| Child birthday SMS to guardian | off |
| "We missed you" SMS | off |
| Import: max pages per batch / per-day pages | 10 / 50 |
| Attendance backfill window (R-50) | current + previous month |
| "Absent last Sunday" includes visitors seen in the last N weeks (R-50) | 8 |
| Go-live date: absence rules start here (R-50) | not set |

Other rules:
- "Present on a Sunday" = present at any service that date (ADR-013).
- New visitors per month counted by `first_visit_date`.
- Visit count = number of distinct Sundays present.
- Soft delete for members, departments, meetings, events; never hard-delete attendance or finance.
- "Pastor" alerts go to users with `followups.manage` at church scope (Bishop, Secretary by default); recipients configurable per alert type (ADR-023).
- Permissions added to the brief's list: `visitors.quick_add`, `members.approve_deletion` (sensitive), `members.export_data` (ADR-019).
- Every user except super admin is linked to a member (ADR-020).
- Retention periods are configurable; defaults in ADR-024 are provisional until the Bishop confirms them.

## 7. Non-functional requirements
| Area | Requirement |
|---|---|
| Platform | Mobile-first PWA (390 px), responsive to desktop; installable; later wrapped as an app. |
| Offline | Gate register and meeting registers fully usable offline; sync is idempotent. |
| Performance | Gate search results < 100 ms from local cache; dashboard API p95 < 800 ms warm. |
| Accessibility | Body text ≥ 7:1 contrast, other text ≥ 4.5:1; tap targets ≥ 48 px; body ≥ 16 px on mobile; semantic HTML; labels; `aria-label` on icon buttons; Lighthouse a11y ≥ 90. |
| Design | v0 theme + components; v2 mockup layouts; every list has search, filter chips, empty state, skeleton. Warning orange distinct from brand accent. |
| Security | Server-side permission on every endpoint; rate limiting on auth and public forms; OWASP top 10 pass; no secrets in code. |
| Privacy | Kenya DPA 2019 (§5.17). |
| Reliability | Cold-start tolerant (offline-first gate, keep-warm); daily DB backups. |
| Observability | Sentry in both apps; structured JSON logs. |
| Cost | Free tiers: Netlify, Render, Supabase; SMS pay-per-use; AI per-day caps. |
| Locale | English UI; Africa/Nairobi time; KES. |
