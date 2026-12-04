# Banana Hills Main Altar — Church Management System
## Kickoff brief for Claude Code

You are the lead engineer on this project. This document is the single source of truth for what we are building. Read it fully before doing anything.

You will work in **phases**. Each phase ends with working, tested code, updated docs, and a stop for my review. **Never start the next phase until I say "approved".**

---

## 0. How you must work

1. **Phase 0 first.** Your first job is NOT to write app code. It is to turn this brief into project documents (PRD, architecture, data model, API, roadmap) and scaffold the repo. Then stop.
2. **One phase at a time.** At the start of each phase write `docs/phases/phase-N.md` with: goal, tasks, files you expect to touch, migrations, tests to write, risks. Then implement it.
3. **Definition of done for every phase:**
   - All exit criteria for the phase are met
   - Migrations run cleanly from an empty database
   - Backend tests (pytest) and frontend checks (typecheck, lint, Vitest) pass
   - Permission rules for anything new are tested on the **server**
   - `docs/` updated (PRD changes, API, data model, CHANGELOG)
   - A short summary to me: what was built, how to run it, what to test by hand, open questions
4. **Ask, don't guess.** If something in this brief is ambiguous or conflicts with itself, ask before building it. List assumptions explicitly.
5. **Don't add scope.** Do not build features that are not in this brief. Put ideas in `docs/IDEAS.md`.
6. **Security by default.** Every endpoint checks permissions server-side. The frontend hiding a button is never the protection.
7. **No secrets in code.** Use `.env` files, provide `.env.example` for both apps.
8. **Small, clear commits** using conventional commit messages (`feat:`, `fix:`, `chore:`, `docs:`, `test:`).
9. **External services are mocked in development** (SMS, AI vision, WhatsApp) behind interfaces, so the app runs fully offline from those services in dev and tests.

---

## 1. Product summary

A **mobile-first web app** (installable PWA, later wrapped as a mobile app) to run one church: **Banana Hills Main Altar**, Kenya.

It replaces paper registers and spreadsheets for:
- Member records, households and departments
- Sunday attendance taken at the gate (works offline)
- Department meeting registers (practice, fellowship, meetings)
- Visitor tracking and pastoral follow-up
- Tithes and offerings (restricted)
- SMS/WhatsApp reminders and messages
- Events, forms, and monthly reports
- **AI import of handwritten paper registers from a photo**

**Single church, not SaaS.** No multi-tenancy. Keep one `church_settings` table (name, logo, SMS sender ID, service times, rule thresholds) so it could become multi-church later.

### Users and roles (seeded defaults, all editable by super admin)
| Role | Purpose |
|---|---|
| Super Admin (the developer) | Manages users, roles, permissions and settings. **Has no access to finance or pastoral notes by default.** |
| Bishop | Sees everything, including all finance permissions. |
| Secretary | Church-wide members, imports, messages, forms, events, reports. No finance. |
| Department Leader | Their department(s) only, including sub-teams. Dashboard, meetings, registers, follow-up for their team. |
| Assistant Department Leader | Same as Department Leader for the departments assigned. |
| Gate Usher (Protocol) | Gate register and add-visitor only. Home screen opens directly on the gate register. |

Future roles (e.g. Assistant Pastor) must be creatable by the super admin **without code changes**.

---

## 2. Design reference

- I designed the dashboard in v0. I will put the exported code in `design/reference/v0-dashboard/`.
- **Treat its theme (CSS variables in `globals.css`) and components (StatCard, SectionCard, ListRow, Badge, BottomNav, Sidebar) as the design system for every screen.** Port them into the frontend in Phase 1. Do not invent a new look.
- I will also put screen mockups as images in `design/screens/` (members, gate register, import review, visitors, department register, messages, events, finance, reports, forms, departments, settings, member profile). Follow their layout and content; use the v0 theme for colours and type.
- Rules that apply to every screen:
  - Mobile first (390px), responsive to desktop. Bottom nav on mobile (Home, Members, Register [raised centre button], Messages, More); left sidebar on desktop.
  - High contrast for outdoor use in sunlight: body text ≥ 7:1, other text ≥ 4.5:1.
  - Tap targets ≥ 48px. Body text ≥ 16px on mobile.
  - Warning (orange) must be visually distinct from the brand accent.
  - Every list has search, filter chips, empty state, loading skeleton.
  - Semantic HTML, labels on inputs, `aria-label` on icon-only buttons.

---

## 3. Tech stack and hosting

| Layer | Choice |
|---|---|
| Frontend | Next.js (App Router) + TypeScript + Tailwind + shadcn/ui + lucide-react + Recharts. PWA (service worker, installable). TanStack Query for server state. Dexie (IndexedDB) for offline queue. |
| Backend | Python 3.12, Flask (app factory, blueprints), SQLAlchemy 2.x, Alembic, Marshmallow or Pydantic for validation, flask-jwt-extended. |
| Database | PostgreSQL (Neon or Supabase free tier in prod; Docker locally). |
| File storage | Supabase Storage or Cloudinary (register photos, logos, exports). Never the API server's disk (it's wiped on restart). |
| Scheduled jobs | **No Redis/Celery on the free tier.** Use a `jobs` table plus a protected endpoint `POST /internal/cron/tick` (secret header) called every 10–15 min by an external cron (GitHub Actions or cron-job.org). All jobs idempotent. |
| SMS | Africa's Talking (sandbox in dev), with delivery-report webhook. |
| WhatsApp | WhatsApp Cloud API — later phase, behind the same messaging interface. |
| AI vision | Anthropic API (Claude) for reading register photos. Model name from env var `ANTHROPIC_MODEL`. Behind an `ExtractionProvider` interface with a mock for dev/tests. |
| Hosting | Frontend on Netlify. Flask API on Render (free tier). DB on Neon/Supabase. |
| Monitoring | Sentry (both apps), structured JSON logs. |

**Render free tier sleeps after 15 minutes idle.** Mitigations you must build:
1. The gate register works fully offline and syncs later (Phase 4).
2. The cron also pings `/health` every 10 minutes on Sundays 06:00–13:00 Nairobi time to keep the API warm.

### Repo layout (monorepo)
```
/apps/api        Flask API
/apps/web        Next.js PWA
/design          v0 reference + screen images
/docs            PRD, architecture, data model, API, phases, changelog
/scripts         seed data, utilities
docker-compose.yml   (Postgres for local dev)
```

### Conventions
- Time zone: store UTC; display and compute "Sunday", "this month" in **Africa/Nairobi**.
- Money: store integer **cents** (KES), display `KES 12,500`.
- Phones: normalise to E.164 (`+2547XXXXXXXX`); accept `07…`, `01…`, `+254…`, `254…`.
- IDs: UUIDs. Offline-created records use **client-generated UUIDs** so sync is idempotent.
- Soft delete (`deleted_at`) for members, departments, meetings, events. Never hard-delete attendance or finance.
- API: REST, JSON, `/api/v1/...`, consistent error shape `{error: {code, message, details}}`, pagination `?page=&page_size=`.

---

## 4. Permissions model (build this right; everything depends on it)

- Roles are **data**: `roles`, `permissions`, `role_permissions`.
- Users get roles through `user_roles`, each with a **scope**: `church` (everything) or a set of department IDs (`user_role_departments`). A department scope includes that department's sub-departments.
- One central function used everywhere: `can(user, permission, department_id=None) -> bool`, plus a query helper that **filters data to the user's scope** (e.g. `scoped_members(user)`).
- A person can hold several roles and lead several departments.

### Permission list (seed these)
```
dashboard.church            dashboard.department
members.view                members.view_contacts      members.edit
members.import              members.approve_membership
households.manage           departments.manage
attendance.gate             attendance.view_live
attendance.mark_early_arrival
meetings.manage             meetings.take_register
visitors.manage             followups.view             followups.manage
pastoral_notes.view         pastoral_notes.edit
messages.send               messages.templates.manage
events.manage               forms.manage
reports.church              reports.department          reports.export
finance.view_totals         finance.view_individual
finance.record              finance.verify
settings.manage             roles.manage               audit.view
```

### Default role → permissions
- **Bishop:** all except `roles.manage` and `settings.manage` (can be granted).
- **Secretary:** church-wide members/imports/visitors/followups/messages/events/forms/reports/departments, `attendance.gate`, `pastoral_notes.view` (configurable). No finance.
- **Department Leader / Assistant:** `dashboard.department`, `members.view`, `members.view_contacts`, `attendance.view_live`, `attendance.mark_early_arrival`, `meetings.manage`, `meetings.take_register`, `followups.view`, `followups.manage`, `reports.department`, `reports.export` — all **scoped to their departments**.
- **Gate Usher:** `attendance.gate`, `visitors.manage` (quick-add only), `members.view` (name + phone tail only in gate search).
- **Super Admin:** `settings.manage`, `roles.manage`, `audit.view`, `members.view`. **No finance, no pastoral notes by default.**

### Sensitive-permission rules
- Granting or removing any `finance.*` or `pastoral_notes.*` permission writes an audit entry **and notifies the Bishop** in-app.
- Every view of an individual member's giving (`finance.view_individual`) is logged.
- Department leaders never see giving, pastoral notes, or members outside their scope.

---

## 5. Data model (starting point — refine it in `docs/DATA_MODEL.md` during Phase 0)

**People**
- `members`: id, full_name, phone (E.164, nullable for children), location, gender (male/female), age_group (adult/child), birth_year (nullable), date_of_birth (nullable, needed for birthday SMS), status (visitor/member/inactive), first_visit_date, invited_by_member_id, became_member_at, membership_approved_by, household_id, consent_given_at, source (manual/sheet/image/form/gate), import_batch_id, created_by, timestamps, deleted_at
  - **Category is computed, never stored:** adult+male = Man, adult+female = Woman, child = Child.
  - Duplicate check: normalised name + phone (children often share a parent's phone or have none).
- `households`: id, name; members link with a relationship label (parent, child, spouse, other).
- `departments`: id, name, parent_id (tree), description, active
- `department_members`: member_id, department_id, role_in_department (e.g. "Lead vocals"), joined_at, left_at
- `department_leaders`: user_id/member_id, department_id, kind (leader/assistant)
- `users`: id, member_id (nullable), email/phone, password_hash, is_active, last_login_at
- `pastoral_notes`: member_id, body, author_id, created_at

**Sunday services (gate register)**
- `services`: id, date, start_time, title ("Main service"), status (open/closed), opened_by, closed_by
  - Auto-created each Sunday by the job runner (time from settings). Ad-hoc services allowed.
- `service_attendance`: id (client UUID), service_id, member_id, checked_in_at, checked_in_by, method (gate / early_arrival_by_leader), synced_at
  - **One record per member per service.** This single record is what every department's "Sunday attendance" is computed from. Departments never re-take Sunday attendance.

**Department meetings**
- `meeting_schedules`: department_id, title, type, weekday, time, venue, active (e.g. "Worship practice, every Saturday 16:00")
- `meetings`: id, department_id, schedule_id (nullable), title, type (practice/fellowship/meeting/prayer/other), starts_at, venue, status (open/locked), created_by, locked_at
- `meeting_attendance`: id (client UUID), meeting_id, member_id, status (present/late/absent), absence_reason (sick/travel/work/family/no_reason/other), note, is_guest, marked_by, marked_at

**Follow-up**
- `followups`: id, kind (visitor_not_returned / member_absent_sundays / dept_meetings_missed / membership_suggestion), member_id, department_id (nullable), assigned_to_role or user, status (open/closed), opened_at, closed_at, closed_reason (auto_returned/logged/dismissed)
- `followup_logs`: followup_id, method (call/sms/visit/whatsapp), outcome, note, by_user, at

**Finance**
- `collections`: id, date, service_id (nullable), type (tithe/offering/thanksgiving/building_fund/special_seed), amount_cents, method (cash/mpesa), mpesa_ref, member_id (nullable; named tithes), counted_by, verified_by, verified_at, status (pending_verification/verified/rejected), note
  - `counted_by` and `verified_by` must be different people (enforced server-side).

**Imports**
- `import_batches`: id, source (sheet/image), uploaded_by, file_urls[], status (processing/review/completed/failed), counts, created_at
- `import_rows`: batch_id, raw (JSON), parsed fields, confidence, flags[] (gender_guessed, age_group_unclear, phone_unreadable, possible_duplicate:member_id), decision (import/skip/merge), resulting_member_id

**Messaging**
- `message_templates`: name, channel, body (with `{first_name}`, `{event}`, `{date}` variables), whatsapp_template_id
- `messages`: id, channel (sms/whatsapp), audience (JSON filter), body, scheduled_for, status, created_by, totals
- `message_recipients`: message_id, member_id, phone, status (queued/sent/delivered/failed), provider_message_id, failure_reason, cost, updated_at

**Other**
- `events`: title, department_id (nullable = whole church), starts_at, ends_at, venue, description, reminder rules
- `forms`, `form_fields`, `form_responses`, `form_answers` (with `matched_member_id`, `review_status`)
- `notifications`: user_id, kind, title, body, link, read_at
- `audit_logs`: actor_id, action, entity, entity_id, before, after, ip, at
- `jobs`: kind, run_at, status, attempts, last_error, payload
- `church_settings`: name, logo_url, sms_sender_id, service_times, rule thresholds (below)

---

## 6. Feature requirements

### 6.1 Members
- List with search (name, phone, location), filter chips (All, Men, Women, Children, Visitors, Inactive) and department/location filters.
- Add/edit form fields: **Full name, Phone, Location, Gender, Adult/Child**, optional year of birth / date of birth, departments, status. Show the computed category badge live.
- **Member profile** (tabs):
  - *Details:* contact & personal, departments with role and attendance %, household & people they invited, consent, pastoral notes (permission-gated).
  - *Attendance:* Sunday attendance % this year, last 12 Sundays grid, absences with reasons, department meeting attendance per department, PDF export.
  - *Giving:* only with `finance.view_individual`; totals by month, recent gifts, statement PDF; each view logged.
- Call / SMS / WhatsApp quick actions.

### 6.2 Visitor lifecycle
- Gate usher quick-adds a visitor: name, phone, invited by (search member). Creates a member with `status=visitor`, `first_visit_date`, plus attendance for today.
- Next Sundays the visitor is found by search like anyone else. They **stay a visitor**; UI shows "Visitor · 2nd visit".
- After **N visits** (setting, default 4) → `membership_suggestion` follow-up → leader **confirms** membership (records who and when). Never auto-promote.
- Visitor misses **N Sundays in a row** after their last visit (setting, default 2) → `visitor_not_returned` follow-up → **notify pastor/secretary** (in-app + optional SMS digest Monday 08:00).
- Follow-up closes automatically if the visitor checks in again.
- Welcome SMS the Monday after a first visit (setting on/off).
- Reports count "new visitors this month" by **first_visit_date**, not by status.
- **Visitors screen:** filters Need follow-up / Attending / Followed up / All; per visitor: visit count, last 6 Sundays bars, first visit, invited by, status line, Call / SMS / Log follow-up.

### 6.3 Members inactive & absence follow-up
- Member absent **3 Sundays in a row** (setting) → `member_absent_sundays` follow-up for pastor/secretary.
- No attendance for **8 weeks** (setting) → mark `inactive` automatically (reversible on next check-in). Logged.

### 6.4 Departments
- Tree (department → sub-teams), leader and assistant per department, member count, attendance bar.
- Leaders of a parent see roll-up and each sub-team separately; a sub-team leader sees only their sub-team.

### 6.5 Gate register (Sunday) — must be fast and offline
- Opens on today's service. Big search box (partial name or phone digits), instant results from a **locally cached member list**.
- One tap = present (shows time). Tap again to undo (within the session).
- Tabs: Not yet arrived / Checked in. Live counter split Men / Women / Children.
- "New visitor" quick-add (3 fields).
- **Offline:** check-ins and new visitors are saved to IndexedDB with client UUIDs and synced when online; badge shows "Offline · 12 to sync". Duplicate check-ins (two ushers) are merged server-side by (service_id, member_id).
- "Close register" shows a summary.
- **Department leader live view:** "Worship Team today: 18 of 24 arrived" + list of who hasn't arrived (with call buttons).
- **Early arrival:** a leader can mark a team member present as `early_arrival_by_leader` (for teams who arrive before the gate opens). Counted, tagged, audited.

### 6.6 Department meetings & registers
- Leaders create meetings (title, type, date/time, venue) or set **recurring schedules**; the job runner creates each upcoming meeting automatically.
- Register screen: Present / Late / Absent per member; Absent requires a reason chip (Sick, Travel, Work, Family, No reason given, Other + note). "Mark all present". Add guests (other members or visitors) without adding them to the department.
- Registers are editable for **48 hours**, then lock. Later edits need `meetings.manage`, a note, and are audited.
- Works offline (same queue as gate register).
- Missing **3 meetings in a row** (setting) → `dept_meetings_missed` follow-up assigned to **that department's leader** (not the pastor).

### 6.7 Role-based dashboard
- One dashboard screen; content depends on permissions and scope.
- `GET /api/v1/dashboard` returns **only** the widgets and data the user may see (server decides). Frontend renders whatever is returned using the v0 design components.
- Bishop / Secretary (church scope): total members (M/W/C split), last Sunday, attendance rate + trend vs last month, new visitors (with "need follow-up" count), monthly attendance stacked chart (Men/Women/Children), last Sunday donut, needs-follow-up list, upcoming events, Start Gate Register button. **Finance card only with `finance.view_totals`.**
- Department leader: same cards **scoped to their department** + department meeting attendance + "joined the team in the last 30 days" + their team's follow-ups + the church-wide average attendance rate as a single benchmark number + "My attendance" card. If they lead several departments, a switcher ("Viewing: Intercessors ▾").
- Teams under 10 people show counts ("3 of 4") instead of only percentages.
- Gate usher: no dashboard; app opens on the gate register.

### 6.8 Reports
- Monthly attendance report: whole church or one department (scope-limited). KPIs, attendance per Sunday vs previous month average, attendance by department (church) or by member (department), absence reasons summary, top attenders, frequent absentees, visitors summary.
- Export **PDF and Excel**; share link/file.

### 6.9 Finance (permission-gated)
- Record a collection: date, service, type, amount, method (Cash/M-Pesa + reference), member (for named tithes), counted by, verified by.
- Second counter receives a notification and must confirm before status is `verified`.
- Monthly totals by type, trend vs last month, list of entries with Verified / Awaiting 2nd counter badges.
- Full audit log of create/edit/verify/reject. Finance records are never deleted.
- Member giving statement PDF.

### 6.10 Messaging
- Compose SMS (WhatsApp later): audience chips (Everyone, Men, Women, Youth/department, Absentees, Visitors, custom), template picker, variables, character counter and SMS units, recipient count, estimated cost (rate from settings), send now or schedule.
- Delivery tracking per recipient via Africa's Talking delivery-report webhook (queued/sent/delivered/failed + reason). History with stacked status bar and "resend to failed".
- SMS credit balance shown (from provider API).
- Automatic messages (each toggleable in settings): event reminders, welcome visitor, birthday (only members with full date_of_birth), "we missed you" (optional).
- Respect opt-out: members can be marked `sms_opt_out`; never message them.
- Rate-limit and batch sends; never send twice (idempotency key per message+recipient).

### 6.11 Events
- Calendar (month grid with dots) + list. Event: title, date/time, venue, department or whole church, description.
- "Send reminder" → creates a scheduled message to the event's audience; shows "Reminder scheduled/sent".

### 6.12 Forms
- Simple builder: short text, phone, choice, date, number, rating; required flag; ordering.
- Public link (no login) + QR code; close date.
- Responses table, Excel export.
- **Member matching by phone.** Contact-update forms propose changes to the matched member; a secretary approves them (no silent overwrites). Unmatched responses can be turned into new members after review.

### 6.13 Import members — sheet (CSV/Excel)
- Upload → auto column mapping (e.g. "Tel", "Phone No." → phone) with manual override → normalise (phones, names, gender values like M/F/Male/Female and Swahili Mwanaume/Mwanamke; flag anything unrecognised) → duplicate detection → **review screen** → import.
- Review screen: editable rows, flags (amber = needs review, red = error/duplicate), filter chips (All / Needs review / Duplicates), summary ("48 rows · 18 men · 21 women · 9 children · 3 need review · 1 duplicate"), actions "Skip duplicates", "Import 47 members".
- Import history: date, source, counts, by whom. Batches can be undone within 24 hours.

### 6.14 Import members — photo of a paper register (AI)
- Upload one or more photos (camera on mobile). Store originals in file storage linked to the batch.
- Send each page to the vision model with a **strict JSON schema** for output: rows of {full_name, phone, location, gender, age_group, section_heading, confidence per field, notes}. Tell the model to use section headings on the page ("MEN", "WOMEN", "CHILDREN") to infer gender/age group, to expand "same as above"/ditto marks, and to return null rather than guess unreadable values.
- If gender or age group is missing, suggest it from name + page context **with a confidence score**; always flag as "guessed — please confirm". Never auto-save guesses.
- Reuse the same review screen as the sheet import, plus the page thumbnail beside the rows.
- Build a small **evaluation set** (10–20 sample register photos + expected output in `apps/api/tests/fixtures/registers/`) and a script that reports field accuracy, so prompt changes can be measured.
- Cost controls: max pages per batch, image downscaling, per-day limit in settings.

### 6.15 Settings (super admin / Bishop as permitted)
- Church profile (name, logo, location, service times, SMS sender ID).
- Users: invite, deactivate, assign roles with scope (church or departments).
- **Role editor:** create/edit roles, toggle permissions (the "What each role can do" screen, editable). Sensitive-permission changes notify the Bishop.
- Automatic rules with thresholds: visitor follow-up after N missed Sundays (2), suggest membership after N visits (4), member absence alert after N Sundays (3), inactive after N weeks (8), department meetings missed (3), register lock hours (48), welcome SMS on/off, birthday SMS on/off.
- Data & privacy: consent tracking, export all data (Excel), backup status.

### 6.16 Data protection (Kenya Data Protection Act 2019)
- Record consent per member (date, how). Children's records linked to a guardian.
- Minimum necessary data per role (scoping above).
- Export and delete-on-request process for a member (attendance/finance kept anonymised where legally needed — document the approach and ask me).
- Audit log for sensitive reads and all writes.

---

## 7. Phased delivery plan

Each phase lists its goal and **exit criteria**. Stop after each phase for my approval.

### Phase 0 — Plan and scaffold (no feature code)
- Write `docs/PRD.md` (from this brief, structured: problem, users, goals, non-goals, features with acceptance criteria, rules, NFRs), `docs/ARCHITECTURE.md`, `docs/DATA_MODEL.md` (ERD in Mermaid), `docs/API.md` (endpoint list per module), `docs/ROADMAP.md`, `docs/DECISIONS.md` (ADR-style log), `docs/OPEN_QUESTIONS.md`.
- Scaffold monorepo, docker-compose Postgres, Flask app factory with `/health`, Next.js app, lint/format/typecheck/test tooling for both, GitHub Actions CI running them.
- **Exit:** docs reviewed by me, `docker compose up` + both apps start, CI green. List every assumption and open question.

### Phase 1 — Foundation: auth, permissions, design system, app shell
- Users, login (phone or email + password), JWT access token + refresh token (httpOnly, Secure, SameSite=None for cross-site Netlify↔Render), password reset by admin.
- Roles/permissions tables, seed defaults, `can()` and scoping helpers, audit log, notifications table, church settings.
- Port the v0 design system (theme tokens + components) and build the app shell: bottom nav (mobile), sidebar (desktop), role-aware navigation, Restricted screen, PWA manifest + icons.
- Seed script with realistic demo data (Kenyan names, Banana Hill area locations) for dev only.
- **Exit:** each seeded role logs in and sees the right navigation; permission tests cover every default role; design matches the v0 reference.

### Phase 2 — Members, households, departments
- Members CRUD, list/search/filters, computed category, households, department tree, department membership and leaders, member profile *Details* tab, pastoral notes (gated).
- **Exit:** a department leader can only list/view members of their departments (tested); secretary can manage all; profile renders per design.

### Phase 3 — Sheet import + AI photo import (onboarding)
- Sheet import end to end with review screen and undo.
- Photo import with `ExtractionProvider` (mock + Anthropic), JSON schema validation, flags, shared review screen, page thumbnails, evaluation script and fixtures, cost limits.
- **Exit:** importing a sample sheet and a sample photo produces correct reviewed members; eval script runs and prints accuracy; nothing is saved without review.

### Phase 4 — Sunday services & gate register (offline)
- Auto-create Sunday services (job runner skeleton + `/internal/cron/tick`), gate register UI, local member cache, check-in/undo, visitor quick-add, live counts, offline queue + sync with idempotency, close register + summary.
- Department leader live view and early-arrival marking.
- Keep-warm pings on Sunday mornings.
- **Exit:** with the network disabled, an usher can check in 30 people and add 2 visitors; on reconnect all sync with no duplicates (automated test for the sync logic). Two ushers checking in the same person produce one record.

### Phase 5 — Department meetings & registers
- Schedules, auto-created meetings, register with Present/Late/Absent + reasons, guests, 48h lock + audited edits, offline support.
- **Exit:** leader creates a recurring practice, takes a register offline, it syncs; locked registers reject edits without permission.

### Phase 6 — Role-based dashboard, events, reports, member attendance
- `GET /dashboard` with widget registry and scoping; church and department variants; department switcher; small-team counts.
- Events CRUD + calendar.
- Monthly reports (church/department) with PDF + Excel export.
- Member profile *Attendance* tab.
- **Exit:** Bishop, Secretary, Dept Leader and Usher each get exactly the widgets in §6.7 (API tests assert the payload per role); exports open correctly.

### Phase 7 — Follow-up engine & visitor lifecycle
- Job runner rules: visitor not returned, member absent Sundays, department meetings missed, membership suggestions, inactive marking, auto-close on return.
- Visitors screen, follow-up lists, log follow-up, membership confirmation, in-app notifications (+ Monday digest).
- **Exit:** with seeded attendance history, running the cron produces exactly the expected follow-ups (tests with frozen time); thresholds change behaviour when edited in settings.

### Phase 8 — Messaging (SMS) and automatic messages
- Messaging interface + Africa's Talking provider (sandbox) + mock, templates, audiences, scheduling, batching, delivery webhook, history and resend to failed, credit balance, opt-out, automatic welcome/birthday/event reminders.
- **Exit:** sandbox send to a test audience shows delivered/failed statuses from the webhook; no duplicate sends on retried cron ticks (test).

### Phase 9 — Finance
- Collections with two-person verification, permissions split (`view_totals`, `view_individual`, `record`, `verify`), monthly summaries, member *Giving* tab, statements, audit of individual-giving views, Bishop notification on finance permission changes.
- **Exit:** tests prove: same person cannot count and verify; super admin and department leaders get 403 on all finance endpoints by default; every individual-giving view is logged.

### Phase 10 — Forms
- Builder, public form + QR, responses, Excel export, member matching by phone, approval flow for contact updates.
- **Exit:** a contact-update response updates a member only after approval; unmatched response can become a new member.

### Phase 11 — Hardening and deployment
- Security pass (OWASP top 10, rate limiting on auth and public forms, CORS, headers), input validation everywhere, DB indexes for hot queries, backups, Sentry, structured logs.
- Deploy: Netlify (web), Render (API), Neon/Supabase (DB), file storage, GitHub Actions cron for `/internal/cron/tick` and Sunday keep-warm, environment docs.
- `docs/USER_GUIDE.md` for Bishop, Secretary, Department Leaders and Ushers (simple language).
- **Exit:** production deploy works on a real Android phone outdoors; Lighthouse PWA + accessibility ≥ 90 on dashboard and gate register.

### Later (not now — put in `docs/IDEAS.md`)
WhatsApp Cloud API · M-Pesa Paybill reconciliation · QR check-in for members · children check-in/out with pickup codes · mobile app (Capacitor or Expo) · multi-church support · Assistant Pastor role (just a new role — no code needed).

---

## 8. Testing requirements
- **Backend:** pytest with a real Postgres test DB; factories for test data; frozen time for rule tests. Mandatory tests: permission scoping for every module, offline sync idempotency, follow-up rules, finance two-person rule, import parsing and dedupe.
- **Frontend:** typecheck, lint, Vitest for logic (offline queue, phone normalisation, category computation). Playwright smoke tests for: login per role, gate register check-in (offline + online), import review, dashboard per role.
- CI runs all of the above on every push.

---

## 9. Your first reply

1. Confirm you've read this brief.
2. List your questions and assumptions.
3. Propose the Phase 0 plan (`docs/phases/phase-0.md`).
4. Wait for my "approved" before creating files.
