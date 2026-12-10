# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Dates in Africa/Nairobi.

## [Unreleased]

### Added — Phase 10c (2026-12-10, R-51)
- **Review recipients:** on the new message form, "Review recipients" lists everyone in the chosen audience.
  - Untick anyone the message should not go to; the count, cost and Send button update.
  - It applies to this message only; their future messages are unaffected.
  - People with no phone, opted out or consent withdrawn are shown greyed with the reason.
  - On the message's People list, left-out people show "Left out by <sender>".

### Added — Phase 10b (2026-12-10, R-50)
- **Individual attendance:** a member's Attendance tab reads "X of Y Sundays (Z%)":
  - from their first visit or joining;
  - by month with previous/next, or Last 3 months / This year;
  - with a 6-month mini trend.
  - The member PDF uses the same wording.
- **Recording past Sundays** (Bishop and Secretary, this month and last; a setting):
  - the new **Attendance** screen's *Record attendance* tab, which can set up a Sunday the app never saw and pre-fill from a photo of the paper register (reviewed before saving);
  - or "Attendance this month" tick boxes on the add/edit member form.
  - Gate check-ins are never changed.
- **Go-live date** in Settings: absence alerts and "mark inactive" only count Sundays from that date, or earlier Sundays whose attendance was filled in.
- **Absent last Sunday:**
  - a dashboard card links to the Attendance screen's *Absent* tab;
  - the tab lists members and recent visitors who missed, with Sundays missed in a row, last seen, reason, visits and departments, and Call / SMS / Log follow-up / Add reason;
  - filters: All, No reason, With reason, Visitors, Missed 2+, Missed 3+;
  - leaders see their department only.
  - Logging a Sunday follow-up can record why they missed.

### Fixed
- A visitor's profile said "Ready to become a member?" for every visitor. It now says so only when the "Suggest membership" rule has suggested them (with their Sunday count). Other visitors show "Visitor · N visits so far" with a plain **Confirm as member** button. Member detail adds `membership_suggested`.
- A message's **People** list never loaded: the recipients endpoint failed (500) for any message with people on it. Fixed, with a test.

### Added — Phase 10a (2026-12-10)
- **Outside guests at meetings** (R-49): a register can keep someone who is not in the church records, with an optional note (for example "guest speaker from Nakuru").
  - Works with no connection: added on the phone and synced later.
  - Shown under the register and in its counts line ("14 of 17 present · 2 outside guests"), never counted in attendance or rates.
  - Never in Members, SMS, follow-ups or member exports.
  - Monthly reports (PDF and Excel) show outside guests beside the meeting attendance.
  - The Secretary or Bishop can turn one into a visitor, marked present at that meeting.
- **Guest search says "Nobody by that name in the church records"** and offers to add the name as an outside guest.

### Changed — Phase 10a
- Offline, **Add guest** opens the outside-guest form instead of being disabled.
- A locked register's outside guests change with a note, like its marks.

### Added — Phase 10 (2026-12-09)
- **Forms screen**, as the mockup:
  - the list with responses, close date, Open/Closed and how many are waiting for review;
  - **New form** (contact update, or other);
  - **Builder:** questions with Required/Optional; tap one to edit, move up/down or remove; add short text, phone, choice, date, number or rating questions; a question can fill in a member detail;
  - **Responses:** matched by phone, review panel, Excel export;
  - **Share:** link, copy, QR code, close date, Close now/Reopen, delete.
- **Public form** at `/f/{link}`: no login, large inputs, a thank-you screen and a closed screen; protected by a honeypot and a per-IP rate limit.
- **Review before any change (AC1, ADR-049):** a contact update lists each change as "old → new", all ticked. The Secretary unticks anything wrong and approves the rest. Every applied change is audited.
- **Shared family phones:** the Secretary chooses who answered.
- **Not on the list (AC2):** "Add as a new member", with the name, phone, location and more filled in from the answers and a duplicate-name check.
- **SMS consent (R-48):** contact forms always ask; Yes records consent (by form), No opts the person out.
- **Department interest (R-46):** notifies that department's leaders, who decide; nobody is added automatically.
- **Member profile:** a "Form answers" card for those who manage forms.
- **Removing a member** also deletes their form answers.
- **Database:** migration 0012 (`forms`, `form_fields`, `form_responses`, `form_answers`).
- **Settings:** `FORM_RATE_LIMIT`.
- **Dependency:** `segno` (QR codes, pure Python).
- **Seed:** a contact-update form with answers to review, the youth camp registration and a closed feedback form.

### Fixed
- The rate-limit test left the shared limiter switched on for the tests after it; it now switches it off again.

### Added — Phase 9 (2026-12-09)
- **Finance screen**, as the mockup:
  - **Month card** (the Bishop): verified total, change vs last month, the bar and totals by type, the amount still awaiting verification, and previous months.
  - **Record a collection:** date, service, type, amount, Cash or M-Pesa with reference, member for named tithes, counted by (you) and verified by (chosen).
  - **Waiting for you to verify:** Confirm, or Reject with a reason.
  - **Entries:** by day, with Verified / Awaiting 2nd counter / Rejected.
  - **Finance audit log.**
- **Two people for every collection (ADR-048, R-43):** the counter names the verifier, who is notified. Only that person can confirm. The counter can never verify their own entry; the API and the database both enforce this.
- **Corrections (R-44):** the counter can edit or re-assign a pending entry, and every change is audited. A verified entry is locked: the Bishop rejects it with a reason and a corrected entry is recorded. Nothing is deleted.
- **Treasurer (R-45):** records and verifies and sees the entries, but not the monthly totals or the names on others' named gifts.
- **Member Giving tab** (`finance.view_individual`): the year by month and by type, the gifts, and a statement PDF. Each opening and download is recorded in the audit log.
- **Private by default:** every finance endpoint needs a church-wide finance permission. The Super Admin and leaders get 403, and collection entries are hidden from the general audit log.
- **Dashboard:** the finance card shows the verified month total, its change, by type and the amount awaiting verification.
- **Member export:** includes giving only for those who may see it.
- **Database:** migration 0011 (`collections`).
- **Seed:** 11 Sundays of demo collections, including named M-Pesa tithes and one awaiting verification.

### Added — Phase 8 (2026-12-09)
- **SMS through the church phone (ADR-046, R-40):** SMS Gateway for Android in cloud mode, behind the `SmsProvider` interface (`SMS_PROVIDER` = `android` / `mock` / `africastalking` stub). Messages come from the phone's number; no sender ID or credits.
- **Messages screen**, as the mockup:
  - "Sending via church phone (07xx…)" with its online state;
  - audience chips with counts (Everyone, Men, Women, Absentees, Visitors, departments);
  - template chips, Insert {first_name} / {event}, characters and SMS units;
  - Schedule for later, recipients, people skipped and why, and an estimated cost;
  - Recent messages with the delivered / pending / failed bar and "120 of 412 sent" progress.
- **Message page:** everyone and their status with failure reasons, **Resend to failed numbers**, Cancel / stop the rest. **Templates page** to add, edit and delete.
- **Sending pipeline (ADR-047, R-41):** one SMS per person, handed to the gateway in batches on each cron tick (the first batch at once). It resumes after an interruption and never sends anyone the same SMS twice. The phone paces sending (3–5 s apart, hourly limit).
- **Delivery reports:** a signed webhook marks each person sent, delivered or failed. Reports that never arrive are fetched after 30 minutes.
- **Phone health:** if the phone hasn't checked in for 15 minutes, Messages shows a warning, "Send now" is refused (scheduling still works) and admins and senders get one notification.
- **Opt-out (ADR-021, R-42):** every SMS ends with "Reply STOP to opt out." A STOP reply opts the person out. Opted-out, consent-withdrawn and phoneless people are skipped. Members with pending consent do receive SMS.
- **Automatic messages:** welcome (the Monday after a first visit), birthdays, children's birthdays to the parent (off by default), event reminders at their scheduled time, and "we missed you" once per absence follow-up (off by default). The Monday 08:00 follow-up summary also goes by SMS to those who get alerts (R-35). All are switched in Settings → Automatic rules; their texts are editable templates.
- **Settings:** church phone number and cost per SMS replace the SMS sender name.
- **Setup guide:** `docs/SMS_GATEWAY_SETUP.md` (SIM and bundle, battery, Wi-Fi and charging, pacing, webhooks, testing bulk limits).
- **Database:** migration 0010 (`message_templates`, `messages`, `message_recipients`, `sms_gateway_state`, `church_settings.sms_phone_number`, `events.reminder_message_id`). Anonymising a member blanks their message phone and text.

### Added — Phase 7 (2026-12-09)
- **Follow-up rules (ADR-044):** run every hour by the cron tick. Thresholds and on/off switches come from settings.
  - A visitor who hasn't come back for 2 Sundays.
  - A member absent 3 Sundays in a row.
  - A team member marked absent at 3 meetings in a row, whatever the reason (R-36); this goes to the team's leaders.
  - A visitor present on 4 Sundays: "ready to become a member". Membership is still confirmed by a person.
  - Only finished Sundays count. Each absence opens one follow-up, however often the rules run.
- **Closing:** a follow-up closes when the person checks in (Sunday) or is marked present (that team's meeting), when membership is confirmed, or when someone logs it (unless "Keep open", R-37) or dismisses it.
- **Inactive (ADR-045):** members with no Sunday or meeting attendance for 8 weeks become inactive and are active again when they next attend (R-38). Audited.
- **Alerts:** one in-app notification per kind after each run, and a Monday 08:00 summary. The SMS versions come with messaging (R-35). Who receives them is chosen in settings (ADR-023).
- **Visitors screen**, as the mockup: Need follow-up / Attending / Followed up / All, visits, the last 6 Sundays, first visit, who invited them, Call, SMS and Log follow-up.
- **Follow-up list:** open and closed follow-ups by kind, with "Log follow-up" and "Confirm membership".
- **Profiles:** "Visitor · 2nd visit", and the member's follow-ups with their notes.
- **Settings > Automatic rules:** switches and numbers for each rule, the welcome and birthday SMS switches (sent from Phase 8), and who gets alerts. The Bishop can change them through the new `settings.rules` permission (R-39); the rest of settings stays with `settings.manage`.
- **Database:** migration 0008 (`followups`, `followup_logs`); 0009 gives existing Bishop roles `settings.rules`.
- **Seed:** the demo seed runs the rules once.

### Changed — Phase 7
- The dashboard's "Needs follow-up" and "Team follow-up" cards and the "need follow-up" visitor counts on the dashboard and in reports now read the open follow-ups. They replace the R-30 calculation.

### Added — Phase 6 (2026-12-08)
- **Dashboard by role (ADR-042):** the server sends only the cards a user may see.
  - Bishop and Secretary see the whole church: members by category, last Sunday, attendance rate and trend, new visitors, six months of attendance, last Sunday's mix, who needs follow-up, consent pending and upcoming events. The Bishop alone also sees the collections card, empty until Finance.
  - Leaders see their team, with meeting attendance, who joined lately, the church average and their own attendance. Leaders of several departments get a "Viewing" switcher.
  - Ushers still go straight to the gate.
- **Attendance figures (ADR-041):** one set of rules for the dashboard, reports and profiles. Groups under 10 people show "3 of 4".
- **Needs follow-up before Phase 7 (R-30):** members absent 3 Sundays in a row and visitors who have not come back, worked out from attendance and the settings.
- **Events:**
  - A month calendar with dots and an upcoming list, for the whole church or a department.
  - Leaders add their own departments' events (R-33, ADR-043).
  - "Send reminder" schedules a reminder to the audience ("Elders (14)"); sending comes with messaging (R-32).
- **Monthly report:** for the whole church or one department.
  - KPIs against last month and each Sunday against last month's average.
  - Departments below the church average in orange, or each member for a department.
  - Absence reasons, visitors, top attenders, frequent absentees and per-service counts.
  - **PDF and Excel** exports (ReportLab, openpyxl), and Share through the phone's share sheet.
- **Member Attendance tab:** Sunday rate this year, the last 12 Sundays, meetings per department, absences with reasons, and a PDF.
- **Database:** migration 0007 (`events`; leader roles gain `events.manage`).
- **Seed:** demo members dated from 1 January, and four upcoming events.
- **Tests:**
  - 306 pytest: exact widgets per role, the figures on fixed data, rules from settings, the switcher and scope, events, reports and exports that open, the export permission, dashboard speed on 600 people and 26 Sundays, and the permission matrix.
  - 89 Vitest.
  - Playwright on desktop and Pixel 7 for the dashboard per role, events with reminders, report downloads and the Attendance tab.

### Changed — Phase 6
- The web app uses recharts for charts, as the v0 reference does.

### Added — Phase 5 (2026-12-07)
- **Meeting schedules:** weekly meetings per department (title, type, day, time, venue), created two weeks ahead by a job and when the list opens; pausing, moving or removing a schedule changes only future meetings nobody has marked. One-off meetings too.
- **Registers:** Present / Late / Absent per person, absence reasons (Sick, Travel, Work, Family, No reason given, Other + note), "Mark all present", guests from anywhere in the church (name, category and location only), roles in the department shown under each name, the meeting in the header (ADR-015).
- **Offline (ADR-040):** the leader's meetings from yesterday to +7 days kept on the phone; every tap saved at once and queued; an absence waits on the phone until it has a reason; marks sync through `POST /sync` (`meeting_mark`, the later mark wins, ADR-039). Any register opens offline after a reload.
- **Lock (ADR-038):** registers lock 48 hours after the start (setting `register_lock_hours`); marks taken before the lock still sync; after it, changes need `meetings.manage`, a note, and are audited.
- **Web:** `/meetings` (today, coming up, earlier; department filter; new meeting), `/meetings/register?id=…`, a Meetings card on each department page, a link in More.
- **Jobs:** `meetings.ensure` and `meetings.lock`, hourly.
- **Database:** migration 0006 (`meeting_schedules`, `meetings`, `meeting_attendance`).
- **Seed:** weekly practice and prayer meeting for the demo leaders, with two past registers.
- **Tests:** 278 pytest (schedules in Nairobi time, schedule changes, register rules, guests, scope, sync upserts and clock clamping, late sync before the lock, locked edits 403/400/audited, lock hours from settings, permission matrix), 80 Vitest (marks outbox, drafts, conflicts, pack pruning, counts), Playwright on desktop and Pixel 7 for the meetings flows.

### Changed — Phase 5
- Offline mode (ADR-035) also covers register takers; the offline screen links to the gate and/or meetings.
- A member with a meeting mark counts as "touched", so undoing their import keeps them (ADR-033).
- The logout warning speaks of "register records" (gate and meetings).

### Added — Phase 4 (2026-12-06)
- **Sunday services:** created from `church_settings.service_times` (default Sunday 09:00) by a periodic job 7 days ahead, and on demand by `GET /services/today`; ad-hoc services; close with a summary (men, women, children, early arrivals, new visitors).
- **Gate register (offline first, ADR-035):** the gate list, check-ins and an outbox in IndexedDB; search by name or the last 3 phone digits (ADR-036), with the server checking longer numbers when online; tap to check in, tap again to undo (a void once synced, never a delete); visitor quick-add (name, phone, gender, adult/child, invited by); live Men/Women/Children counters; "Offline · N to sync" badge; sync every 15 s and on reconnect; other ushers' taps pulled in.
- **Sync:** `POST /sync`, idempotent by client UUID, one record per person per service (partial unique index), each item applied on its own, times limited to the service date and now (ADR-037).
- **Leader view:** "Team today: N of M arrived", who hasn't arrived with call buttons, "Arrived early" for leaders who may mark it.
- **Offline session:** a network failure no longer logs you out; the remembered gate user opens the gate offline; other pages say "You're offline". Logging out syncs first and warns before deleting unsent records.
- **Service worker** (`public/sw.js`): pages network-first with a cached fallback to `/gate`, build files cache-first, API never cached.
- **Job runner** (ADR-006): `jobs` table with dedupe keys, retries and stale-job recovery; `POST /internal/cron/tick`, `flask cron-tick`, `.github/workflows/cron.yml`.
- **Database:** migration 0005 (`services`, `service_attendance`, `jobs`, view `sunday_presence` for ADR-013).
- **Seed:** four past Sundays of attendance.
- **Tests:** 263 pytest (services, sync idempotency and clamping, voids before and after close, live view scope, early arrivals, jobs, permission matrix), 70 Vitest (outbox with fake-indexeddb, search, counters), 52 Playwright (desktop + Pixel 7) including 30 offline check-ins + 2 visitors, two ushers → one record, reload offline, leader early arrival.

### Changed — Phase 4
- A member with a check-in counts as "touched", so undoing their import keeps them (ADR-033).

### Added — Phase 3 (2026-12-05)
- **Sheet import:** CSV (UTF-8, BOM, Windows-1252; delimiter detected) and XLSX. Header row and columns found automatically from English and Swahili names, and the mapping can be changed. Section headings (MEN, WANAWAKE, WATOTO…) set gender and age group for the rows below. Limits: 5 MB, 2,000 rows.
- **Photo import:** register photos stored privately (original, 1600 px copy, 480 px thumbnail), read one page per request (ADR-034) through `ExtractionProvider` (mock, or Anthropic with a strict JSON schema validated by Pydantic). Failed pages save no rows and can be retried. Limits: 10 pages per import and 50 per day, editable in church settings.
- **Review:** every row editable; errors (no name, unreadable phone, unknown gender or age group), guesses that must be confirmed, low confidence, duplicates of existing members and within the batch. Nothing is written to `members` until "Import N members", which is blocked while anything needs review. Duplicates can be skipped, added anyway, or merged (fills only empty fields).
- **Undo** within 24 hours removes only members nobody has touched since (ADR-033); merged fields are restored. Imports can also be discarded before saving.
- **Storage:** `StorageProvider` (mock files with signed URLs in dev; Supabase private bucket) behind an interface; `/api/v1/files/...` serves mock files for a valid signature only.
- **CLI:** `flask eval-extraction [--provider mock|anthropic]` prints accuracy per field over the 12 synthetic register pages.
- **Database:** migration 0004 (`import_batches`, `import_pages`, `import_rows`, `members.import_batch_id`).
- **Web:** import hub with past imports and undo, sheet and photo upload pages (camera on phones), the review screen (cards on phones, table on desktop, page thumbnails, column mapping, sticky save bar), import links in the Members add menu.
- **Tests:** 237 pytest (parsing table, review rules, commit, merge, undo window with frozen time, extraction failures, limits, storage signatures, permission matrix), 52 Vitest, 40 Playwright (desktop + Pixel 7).

### Changed — Phase 3
- Anonymising a member also clears their import rows.
- `PATCH /settings` accepts `import_limits`.

### Added — Phase 2 (2026-12-05)
- **Members API:** scoped list with search (name, location, phone with contacts permission), category/status/department/location filters and header counts; create/edit with duplicate warning; soft delete; confirm membership; consent; pastoral notes (gated, reads audited, author-only edits); per-member data export (audited).
- **Delete-on-request:** request → Bishop approves or rejects → member anonymised in place (ADR-032). Member audit entries never contain personal values.
- **Households** (church scope) and **departments**: tree with roll-up counts, CRUD with cycle and delete rules, department members, leaders with derived scope.
- **Q-18 (ADR-030):** `finance.grant` and `pastoral_notes.grant`, Bishop only; holding finance permissions no longer lets anyone pass them on.
- **Q-19 (ADR-031):** two-person Bishop handover in the app; `flask emergency-bishop` with a letter reference; there is always an active Bishop.
- **Database:** migration 0003 (households, household members, department members, pastoral notes, deletion requests, Bishop handovers, `pg_trgm` index).
- **Web:** members list, add/edit form with live category badge, member profile *Details* tab, departments tree and detail, Settings cards for the Bishop handover and deletion requests; shared member picker.
- **Seed:** department memberships, leaders for every department, two households, an invited visitor and a pastoral note.
- **Tests:** 141 pytest (leader scoping from both sides, matrix over Phase 2 routes, handover, anonymisation), 45 Vitest, 36 Playwright (desktop + Pixel 7).

### Changed — Phase 2
- Granting finance or pastoral-note access needs the Bishop's grant keys (was: any holder).
- The Bishop role can't be given or removed through Users & roles; use the handover.
- `create-user --role bishop` works only when no active Bishop exists.

### Added — Phase 1 (2026-12-05)
- **Auth:**
  - Login with phone (any Kenyan format) or email.
  - 15-minute access JWT held in memory.
  - Rotating refresh token in a host-only, path-limited HttpOnly cookie, with reuse detection.
  - CSRF header and Origin check on refresh and logout.
  - Login rate limiting.
  - Change password; admin reset with a temporary password and forced change.
- **Permissions:**
  - 36 permission keys and 7 system roles (ADR-019), synced idempotently by `flask sync-permissions`.
  - `can()` with department subtrees (recursive CTE), plus scope helpers.
  - Department-leader scope derived from `department_leaders` (ADR-010).
  - Sensitive-grant guard (ADR-011, ADR-026), which notifies and audits.
- **API:** users (invite, update, deactivate/activate, reset password, assign/remove roles), roles (CRUD, permission toggles), permission catalogue, church settings, notifications, audit log.
- **CLI:** `sync-permissions`, `create-superadmin`, `create-user`, `grant-sensitive` (recovery), `seed-demo` (dev only).
- **Database:** migration 0002 adds identity, permissions, settings, audit, notifications, plus core `members`, `departments` and `department_leaders` tables (ADR-028).
- **Web:**
  - v0 design system ported (theme tokens, Atkinson Hyperlegible + Source Serif 4, Button with 48px sizes, StatCard, SectionCard, ListRow, StatusBadge, skeletons).
  - Role-aware app shell: sidebar on desktop; bottom nav on mobile with a raised Register button.
  - Login, change password, Restricted screen, More/account page, notifications.
  - Settings: church profile, Users & roles, invite, user detail, and the "What each role can do" editor.
  - Placeholder pages for later phases.
  - PWA manifest and icons.
- **Tests:**
  - 96 pytest tests, including a permission matrix covering every default role × every Phase 1 endpoint.
  - 32 Vitest tests: shared phone cases, nav filtering, refresh-once lock.
  - 28 Playwright smoke tests: every role's navigation, restricted page, session restore, logout, invite → forced password change, role editor rules.
  - CI gains an `e2e` job.

### Changed — Phase 1
- The API's local port is now 5050 (ADR-029).
- Emails are stored lower-case.
- `docs/API.md` and `docs/DATA_MODEL.md` now describe what was built.

### Added — Phase 0 (2026-12-04)
- Project docs: PRD, architecture, data model (Mermaid ERD), API plan, roadmap, decision log (ADR-001…018), open questions, ideas.
- Monorepo layout: `apps/api`, `apps/web`, `docs`, `design`, `scripts`.
- `docker-compose.yml` with Postgres 16 (host port 5440) and a `bhma_test` database.
- API scaffold: Flask app factory, env settings, JSON logs, standard error shape, `GET /health` (checks DB), SQLAlchemy 2 + Alembic baseline migration, ruff/mypy/pytest.
- Web scaffold: Next.js 16 + TypeScript + Tailwind v4, ESLint, Prettier, Vitest, Playwright config.
- GitHub Actions CI for both apps; root `Makefile`; `CLAUDE.md`.

### Changed — Phase 0 owner answers (2026-12-04)
- Permissions: added `visitors.quick_add`, `members.approve_deletion` (sensitive), `members.export_data`; Secretary `pastoral_notes.view` off at install; seeded "Treasurer / Finance Counter" role (ADR-019).
- Users must link to a member, except super admin (ADR-020). Consent status (ADR-021). Check-ins voided, never deleted (ADR-022). Configurable alert recipients (ADR-023). Provisional retention policy (ADR-024). Child birthday SMS to guardian (ADR-025).
- Remote: `github.com/RoyCheru/Church-system` (private).
