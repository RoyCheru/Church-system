# Architecture Decision Records

Short ADRs. Each one: context → decision → consequences. New decisions are appended; superseded ones are marked, never deleted.

---

## ADR-001 — Monorepo with per-app toolchains
**Date:** 2026-12-04 · **Status:** accepted

**Context.** One small team, two apps (Flask API, Next.js PWA), shared docs and design.
**Decision.** Single repo: `apps/api` (Python, managed by **uv**), `apps/web` (TypeScript, managed by **pnpm**), `docs/`, `design/`, `scripts/`. A root `Makefile` wraps common commands. No Turborepo/Nx.
**Consequences.** Simple CI (two jobs). The apps share no code; the API contract lives in `docs/API.md`, with typed client code hand-written in `apps/web`.

## ADR-002 — Backend stack
**Date:** 2026-12-04 · **Status:** accepted

**Decision.**
- Python **3.12** pinned with `.python-version` + `requires-python` (uv downloads it; local system Python is not used).
- Flask app factory + blueprints; **Flask-SQLAlchemy 3.1** for session lifecycle with **SQLAlchemy 2.x** typed models (`DeclarativeBase`).
- **Plain Alembic** (not Flask-Migrate) so `alembic upgrade head` works the same in CI, locally and on Render.
- **Pydantic v2** for request/response validation (chosen over Marshmallow: typed, fast, works with mypy strict).
- `pydantic-settings` reads config from env.
- ruff (lint + format), mypy strict, pytest against **real Postgres** (no SQLite).
- gunicorn in production.

## ADR-003 — Frontend stack matches the v0 reference
**Date:** 2026-12-04 · **Status:** accepted

**Context.** The v0 export (`design/reference/v0-dashboard/project`) uses Next 16, React 19, Tailwind v4, shadcn v4 on **@base-ui/react** (not Radix), Recharts 3, lucide-react.
**Decision.** Use the same major versions so components port without rewrites. Add TanStack Query (server state), Dexie (IndexedDB offline queue), Vitest, Playwright, Prettier.
**Consequences.** Some third-party libraries may lag Next 16 / React 19; check compatibility before adding any.

## ADR-004 — Supabase for Postgres and file storage
**Date:** 2026-12-04 · **Status:** accepted

**Decision.** Production DB = Supabase Postgres (free tier); file storage (register photos, logos, exports) = Supabase Storage in **private buckets**, served via short-lived signed URLs. Local dev uses Postgres 16 in Docker (host port **5440**) and a filesystem-backed mock storage provider writing to `apps/api/var/` (git-ignored, never used in prod).
**Consequences.** One vendor, one account. Storage sits behind a `StorageProvider` interface, so moving to Cloudinary or S3 later is a provider swap. Supabase free projects pause after a week of inactivity; the Sunday cron and weekday ticks keep it active.

## ADR-005 — Auth tokens, cookies and a shared domain
**Date:** 2026-12-04 · **Status:** accepted

**Context.** Netlify (web) and Render (API) on different registrable domains make the refresh cookie a third-party cookie. iOS Safari (ITP) blocks these by default and Chrome is restricting them; login would silently fail on some phones.
**Decision.**
- Host on one registrable domain: `app.<domain>` (Netlify) and `api.<domain>` (Render).
- **Refresh token**: cookie `HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth/refresh`, **host-only** on `api.<domain>` (no `Domain` attribute unless `COOKIE_DOMAIN` is set). Rotated on every refresh; stored server-side hashed so it can be revoked.
- **Access token**: JWT held **in memory only**, ~15 minute lifetime, sent as `Authorization: Bearer`.
- **CORS**: credentials allowed only from `APP_ORIGIN` (`https://app.<domain>` in prod).
- **CSRF** on `/auth/refresh` and `/auth/logout`: require a custom header (`X-Requested-With: bhma`) **and** check `Origin` equals `APP_ORIGIN`.
- Everything is env-driven: `APP_ORIGIN`, `API_ORIGIN`, `COOKIE_DOMAIN`.
- **Until the domain is bought:** "Netlify proxy mode" — Netlify rewrites `/api/*` to Render so the browser sees one origin. **Dev/demo only.** Risk: Netlify proxied requests time out (~26 s) while a sleeping Render instance cold-starts (often 30–60 s), so the first request after idle can fail; the client retries once with backoff and the Sunday keep-warm reduces this.
- **Fallback if cookies still fail on a device:** keep the refresh token in memory (lost on reload, user re-logs in) plus a short-lived cookie; detected and switched automatically on refresh failure.

**Consequences.** Need a domain purchase before production (tracked in `OPEN_QUESTIONS.md`). Path-limited host-only cookie is never sent to any other endpoint, which narrows CSRF to the two protected routes.

## ADR-006 — Job runner: `jobs` table + external cron tick
**Date:** 2026-12-04 · **Status:** accepted

**Decision.** No Redis/Celery. A `jobs` table plus `POST /internal/cron/tick` protected by a secret header (`X-Cron-Secret`), called every 10–15 min by GitHub Actions (or cron-job.org). Each tick: enqueue due periodic jobs (by deterministic key), then run pending jobs with `SELECT … FOR UPDATE SKIP LOCKED`. Every job is **idempotent** (unique `dedupe_key`). The same cron pings `/health` every 10 min on Sundays 06:00–13:00 Africa/Nairobi.
**Consequences.** Time-precision is ±15 min (fine for reminders and follow-ups). Ticks must finish well under Render's request timeout; long work is chunked across ticks.

## ADR-007 — Client-generated UUIDs and idempotent offline sync
**Date:** 2026-12-04 · **Status:** accepted

**Decision.** All IDs are UUIDs. Records created offline (check-ins, visitors, meeting marks) carry a client UUID. The server upserts by id, and additionally enforces natural uniqueness: `service_attendance (service_id, member_id)`, `meeting_attendance (meeting_id, member_id)`. A second usher checking in the same person returns the existing record (200, not an error). Sync is batched and each item reports its own result.

## ADR-008 — Units and formats
**Date:** 2026-12-04 · **Status:** accepted

- Time: stored as UTC `timestamptz`; "Sunday", "this month", "today" computed in **Africa/Nairobi**. Dates without time (e.g. `services.date`) are Nairobi local dates.
- Money: integer **cents** (KES), displayed `KES 12,500`.
- Phones: E.164 `+2547XXXXXXXX` / `+2541XXXXXXXX`; input accepts `07…`, `01…`, `+254…`, `254…`. One normaliser per app, tested with the same table of cases.

## ADR-009 — Member category is computed
**Date:** 2026-12-04 · **Status:** accepted

`category` = Man (adult+male), Woman (adult+female), Child (child). Never stored. SQL uses a `CASE` expression (shared helper); the frontend computes it for the live badge.

## ADR-010 — Permissions are data; one `can()` everywhere
**Date:** 2026-12-04 · **Status:** accepted

**Decision.**
- `roles`, `permissions`, `role_permissions`, `user_roles` (scope `church` or `departments`) + `user_role_departments`. A department scope includes all descendant departments.
- Central `can(user, permission, department_id=None)` and scoping query helpers (`scoped_members(user)`, etc.). Every endpoint declares its permission via a decorator; tests assert 403s per role.
- **`department_leaders` is the source of truth for leadership.** Adding a leader/assistant creates the scoped `user_roles` row (Department Leader / Assistant role, scope = that department) **in the same transaction**; removing it removes the derived scope. Derived rows are marked `derived_from_leadership` so manual grants are never touched.
- Roles can be created by the super admin without code (e.g. Assistant Pastor).

## ADR-011 — Granting sensitive permissions
**Date:** 2026-12-04 · **Status:** accepted

**Decision.** Sensitive = `finance.*`, `pastoral_notes.*`, `members.approve_deletion` (ADR-019).
- Nobody can grant a sensitive permission (directly, or via a role that contains it) **to themselves**.
- Only a user who **already holds** that permission can grant it to others; `roles.manage` alone is not enough.
- Every grant/revoke is audited and notifies the Bishop in-app.
- The Bishop is seeded with all sensitive permissions at install.
- **Recovery** (e.g. no active holder remains): server-only CLI `flask grant-sensitive --to <user> --permission <perm>` — requires shell access on the server, is not reachable from the app, writes an audit entry and notifies all current holders + the Bishop.

## ADR-012 — Gate usher data access
**Date:** 2026-12-04 · **Status:** accepted

Gate ushers get **403 on `/members`**. They use only `GET /api/v1/gate/search` (and the gate cache endpoint) returning `id, full_name, category, location, phone_last3, status, visit_count`. The offline cache stores only these fields and is cleared on logout. The usher's `members.view` grant from the brief is therefore **not** seeded; gate search is authorised by `attendance.gate`. Ushers get `visitors.quick_add` instead of `visitors.manage` (ADR-019).

## ADR-013 — Multiple services per Sunday
**Date:** 2026-12-04 · **Status:** accepted

Attendance is stored per service. For department stats, follow-up rules, visit counts and attendance %, a member is **present that Sunday if they attended any service on that date**. Church totals count **unique people per Sunday**; reports also show per-service counts separately. A shared SQL view/helper `sunday_presence(member_id, date)` is the only place this rule lives.

## ADR-014 — Delete-on-request = anonymise, Bishop-approved
**Date:** 2026-12-04 · **Status:** accepted

A `deletion_requests` record (requested_by, reason, status, approved_by — a holder of `members.approve_deletion`, i.e. the Bishop) is required per request. On approval, in one transaction: clear name, phone, location, date_of_birth, birth_year; delete pastoral notes and that person's form answers; blank phone numbers in message history; delete import raw data and photo crops for that person's import rows; unlink household. Attendance and finance rows stay, re-linked to a single **"Removed member"** placeholder. The audit entry records that a deletion happened (request id, actor, time) — **no personal data**.

## ADR-015 — Design source of truth
**Date:** 2026-12-04 · **Status:** accepted

Visual style (tokens, type, colours) = v0 dashboard theme (`globals.css`) and its components. Layout and content = **v2** screen mockups in `design/screens/`; v1 files are history only. Department Register header shows the meeting ("Worship practice · Sat 5 Dec, 4:00 pm"); Sunday attendance comes **only** from the gate.

## ADR-016 — External services behind interfaces, mocked in dev/tests
**Date:** 2026-12-04 · **Status:** accepted

`SmsProvider` (Africa's Talking / mock), `WhatsAppProvider` (later), `ExtractionProvider` (Anthropic / mock), `StorageProvider` (Supabase / local mock). Selected by env (`*_PROVIDER=mock|…`). Default is `mock` in development and always in tests; the app runs fully offline from these services.

## ADR-017 — AI register extraction & evaluation data
**Date:** 2026-12-04 · **Status:** accepted

Model name from `ANTHROPIC_MODEL`. Strict JSON schema output, validated server-side; nothing saved without human review. Evaluation set: 10–15 synthetic handwritten registers (fake names) committed under `apps/api/tests/fixtures/registers/`; 2–3 real consented photos live **only in private storage**, never in git (`fixtures/registers/private/` is git-ignored). Synthetic placeholder fixtures are used until the owner provides the set.

## ADR-018 — Bootstrap accounts via CLI
**Date:** 2026-12-04 · **Status:** accepted

The super admin and the first Bishop are created with CLI commands (`flask create-superadmin`, `flask create-user --role bishop`) using values passed at the prompt/env, not seed data. Demo seed data is development-only and refuses to run when `APP_ENV=production`.

## ADR-019 — Permission additions and seed changes
**Date:** 2026-12-04 · **Status:** accepted (owner answers Q-05, Q-07, Q-08, Q-09, Q-10)

New permission keys (added to the brief's list):
| Key | Seeded to | Sensitive |
|---|---|---|
| `visitors.quick_add` | Gate Usher (also Secretary, Bishop) | no |
| `members.approve_deletion` | Bishop only | **yes** (ADR-011 rules apply) |
| `members.export_data` | Bishop, Secretary | no — every export audited |

Seed changes:
- Gate Usher: `attendance.gate`, `visitors.quick_add`. **Not** `members.view`, **not** `visitors.manage`.
- Secretary: `pastoral_notes.view` **off** at install; the Bishop may grant it.
- New system role **"Treasurer / Finance Counter"**: `finance.record`, `finance.verify` only; no users seeded; assigned by the Bishop.
- The Bishop is an eligible counter and verifier. The counter ≠ verifier rule still applies per collection.
- `members.export_data` covers the all-data export and a member's own data-access request. Finance sheets in the all-data export are included only if the exporter also has `finance.view_individual`.

## ADR-020 — Every user (except super admin) is a member
**Date:** 2026-12-04 · **Status:** accepted (Q-04)

`users.member_id` is required for every user except holders of the Super Admin role (optional for them). Enforced in the user service on create/update and on role assignment; tested.

## ADR-021 — Consent status
**Date:** 2026-12-04 · **Status:** accepted (Q-06; messaging rule R-42, 2026-12-09)

`members.consent_status` = `pending` / `given` / `withdrawn`, plus `consent_given_at`, `consent_method` (form / verbal / paper / app) and `consent_recorded_by`. Imported members start `pending`. Consent is captured through the contact-update form or recorded verbally by the Secretary. Every SMS ends with a short opt-out line. Church-scope dashboards show a "consent pending" count. **R-42:** `pending` members receive SMS (with the opt-out line); `withdrawn` consent and `sms_opt_out` are never messaged.

## ADR-022 — Check-ins are voided, never deleted
**Date:** 2026-12-04 · **Status:** accepted (Q-13); supersedes "undo" wording in ADR-007

`service_attendance` gets `voided_at`, `voided_by` and `void_reason`. Uniqueness is (service_id, member_id) among non-voided rows, so a member can be re-checked-in after a void.
- **Register open:** the original usher, or anyone with `attendance.gate`, can void. An offline tap-again before sync just drops the queued item, because nothing has reached the server yet.
- **Register closed:** only holders of `members.edit` at church scope plus `attendance.gate` (Secretary, Bishop) can void, a reason is required, and it is audited.

## ADR-023 — Alert recipients are configurable
**Date:** 2026-12-04 · **Status:** accepted (Q-03)

"Pastor" = any user with `followups.manage` at church scope (Bishop and Secretary by default). `church_settings.alert_recipients` lets an admin choose recipients per alert type (visitor not returned, member absent, membership suggestion, Monday digest). The default is all church-scope `followups.manage` holders. `dept_meetings_missed` always goes to that department's leaders.

## ADR-024 — Data retention (provisional — to confirm with the Bishop)
**Date:** 2026-12-04 · **Status:** proposed (Q-14, Q-16)

Configurable in `church_settings.retention`, applied by an idempotent retention job (Phase 11):
| Data | Default |
|---|---|
| Finance | 7 years (see Q-16: minimum keep vs anonymise) |
| Attendance | kept while a member; anonymised 5 years after becoming inactive |
| Never-returned visitors | anonymised 12 months after last visit |
| Message logs | 12 months |
| Audit logs | 5 years |
| Register photos | deleted 90 days after the import completes |

Anonymisation reuses the ADR-014 routine.

## ADR-025 — Child birthday SMS
**Date:** 2026-12-04 · **Status:** accepted (Q-11)

A separate toggle (`child_birthday_sms`, default **off**). The SMS goes to the linked guardian's phone, addressed to the parent. It is sent only when the child has a guardian with a phone and a full date of birth.

## ADR-026 — Sensitive grants are authorised by holding the permission, not by `roles.manage`
**Date:** 2026-12-05 · **Status:** accepted (needed to implement ADR-011 with ADR-019's seeds)

**Context.** ADR-011 says only holders may grant sensitive permissions. By default the Super Admin has `roles.manage` but no finance, and the Bishop has finance but no `roles.manage`. If both were required, nobody could do what the owner asked: "the Bishop assigns the Treasurer role" and "the Bishop can grant pastoral notes to the Secretary".

**Decision.** Each permission in a change is checked on its own:
- **Non-sensitive** permissions (added or removed on a role, or contained in a role being assigned or removed): the actor needs `roles.manage`.
- **Sensitive** permissions: the actor must hold that permission at church scope. `roles.manage` is neither needed nor enough.
- No self-grant: a user can't be given a role containing sensitive permissions by themselves, and nobody can add a sensitive permission to a role they hold.
- Everyone who can grant something can also see Users & roles: `GET /users`, `/roles`, `/permissions` are open to `roles.manage` holders and to holders of any sensitive permission.

**Consequences.**
- The Bishop can assign the Treasurer role and toggle pastoral notes, but can't assign the Secretary role. The Super Admin can't touch finance.
- A role that mixes both kinds (e.g. Bishop) needs both `roles.manage` and every sensitive permission. With the defaults, nobody has both, so **new Bishops are created with the CLI** (`flask create-user --role bishop`, ADR-018) unless the Bishop is given `roles.manage`. → OPEN_QUESTIONS Q-19.
- Taken literally, a Treasurer (holding record + verify) can give the Treasurer role to someone else. → OPEN_QUESTIONS Q-18.

## ADR-027 — Session details
**Date:** 2026-12-05 · **Status:** accepted (implements ADR-005)

- Refresh tokens are 48 random bytes, stored as SHA-256 hashes in `auth_sessions`. Lifetime is 30 days (`REFRESH_TOKEN_DAYS`), rotated on every use.
- **Logout is `DELETE /api/v1/auth/refresh`.** The cookie is limited to that path, so a `/auth/logout` route would never receive it.
- Concurrent refreshes from several tabs are serialised in the browser with the Web Locks API. The server stays strict: a reused token revokes the whole session family.
- Admin password reset and deactivation revoke all of that user's sessions. Temporary passwords are 12 characters, with lookalike characters (O/0/I/l/1) left out, and force a change at next login.
- Argon2id password hashes. Unknown users are checked against a dummy hash so response times don't reveal which accounts exist.

## ADR-028 — Phase 1 creates the core people tables (schema only)
**Date:** 2026-12-05 · **Status:** accepted

The user→member link (ADR-020) and leadership-derived scope (ADR-010) need `members`, `departments` and `department_leaders` in Phase 1. Their tables are created in migration 0002; endpoints and screens arrive in Phase 2. Leaders are linked to a user through `users.member_id` (unique), so `department_leaders` has no `user_id` column. If a member who already leads a department later gets a login, the derived role is created at that point.

## ADR-029 — Local ports
**Date:** 2026-12-05 · **Status:** accepted

The API runs on **5050** in development, because 5000 is often taken (another local Flask app, or AirPlay on macOS). The web app runs on 3000 and Postgres on 5440.

## ADR-030 — Only the Bishop grants finance and pastoral notes
**Date:** 2026-12-05 · **Status:** accepted (owner answer to Q-18; amends ADR-011 and ADR-026)

**Decision.**
- Two new sensitive permissions: `finance.grant` and `pastoral_notes.grant`. Both are held by the Bishop role only.
- Any change involving a `finance.*` permission needs `finance.grant` at church scope. This covers adding or removing it on a role, and assigning or removing a role that contains it. The same rule applies to `pastoral_notes.*` with `pastoral_notes.grant`.
- Holding `finance.record`, `finance.verify` or `pastoral_notes.view` no longer lets anyone grant them.
- `members.approve_deletion` has no grant key, so it keeps the ADR-026 rule: only a holder can grant it.
- **The grant keys are reserved:**
  - The role editor can't add or remove them.
  - `sync-permissions` keeps them on the Bishop role and strips them from any other role, so "Bishop only" holds on existing databases too.
  - The Bishop role itself changes hands only through the handover (ADR-031).
- Self-grant stays blocked, and every change is still audited and notifies the Bishop.

**Consequences.**
- A Treasurer can no longer pass on the Treasurer role.
- The Bishop can still assign the Treasurer role and grant pastoral notes to the Secretary.
- The Super Admin still can't touch finance.

## ADR-031 — Bishop handover and the "always a Bishop" rule
**Date:** 2026-12-05 · **Status:** accepted (owner answer to Q-19; replaces the CLI-only path in ADR-026)

**Normal handover (in the app):** a `bishop_handovers` record moves through these states:
1. **pending**: the current Bishop picks a member who has an active login.
2. **confirmed**: a Super Admin confirms. The confirming Super Admin must not be either Bishop. In one transaction, the incoming member gets the church-wide Bishop role and the outgoing Bishop loses it.
3. **completed**: the new Bishop chooses the previous Bishop's role. Any church-wide role except Bishop and Super Admin is allowed, or "no role".

A handover can also end as **rejected** by a Super Admin, or **cancelled** by the initiating Bishop while it is pending. Only one handover can be open at a time. Each step is audited and notifies the people involved.

The incoming member must already have a login. Super Admins invite users, so that is one extra step before the handover.

**Emergency (Bishop unavailable):** `flask emergency-bishop --to <user> --reference <letter ref> --by <super admin>`.
- The command needs shell access on the server, plus the named Super Admin's password.
- The reference to the written letter from church leadership is stored on the audit entry.
- The Bishop role moves to the named user, and current holders lose it.
- Every user with church-wide scope is notified.

**Invariant: at least one active Bishop, and normally exactly one.** The server refuses:
- removing the Bishop role from the last active holder;
- deactivating the last active Bishop;
- assigning or removing the Bishop role through the ordinary `/users/{id}/roles` endpoints. Only the handover and the CLI can do that.

`create-user --role bishop` works only when there is no active Bishop, i.e. at install.

**Who may act:** the "who" here is the Bishop *role* itself, so these steps check the `bishop` and `super_admin` system roles directly rather than a permission key.

## ADR-032 — Anonymise members in place
**Date:** 2026-12-05 · **Status:** accepted (refines ADR-014; owner confirmed Q-20)

**Context.** ADR-014 says to re-link a removed person's attendance and finance rows to one shared "Removed member" row. That breaks the "one check-in per member per service" unique index as soon as two removed people attended the same service. It would also merge them into one person in "unique people per Sunday" counts.

**Decision.** When a deletion request is approved, the member row itself becomes a "Removed member". All of the following happen in one transaction:
- **Name and personal fields:**
  - `full_name` is set to "Removed member".
  - Phone, location, date of birth and year of birth are cleared.
  - The invited-by and guardian links are cleared.
  - Consent is set to withdrawn, and the member is opted out of SMS.
  - `anonymised_at` and `deleted_at` are set.
- **Notes and links:**
  - Pastoral notes are deleted.
  - The member is removed from their household.
  - Department memberships are ended.
  - Leadership is removed, which also removes the derived scope.
  - Other members' invited-by and guardian links to this person are cleared.
- **Login:** a linked login is deactivated, its sessions and roles are removed, and its email and phone are replaced with a non-personal placeholder (`removed-<id>@removed.invalid`). Earlier audit entries about that login have their before/after values redacted.
- **History:** attendance and finance rows keep pointing at the same row, so counts stay correct. Gender and age group are kept, so past category counts don't change.
- **Later phases:** form answers, message phones and import crops are cleared too, as those tables arrive (Phases 3, 8 and 10).
- **Audit entries never hold personal data.**
  - Member audit entries record changed field names, not values.
  - The anonymisation entry records only the request id.

The `is_placeholder` column is no longer needed for this, and stays unused.

## ADR-033 — Undoing an import deletes untouched members
**Date:** 2026-12-05 · **Status:** accepted (Phase 3, approved 2026-12-06)

**Decision.** Within 24 hours of saving, an import can be undone. Undo **hard-deletes** the members the batch created, but only those nobody has touched since. A member counts as touched if any of these is true:
- the row was edited (`updated_at` differs from `created_at`);
- they have a login, lead a department, belong to a household, have pastoral notes or a deletion request;
- they are someone's guardian or inviter;
- they were added to a department other than the batch's own.

Touched members are kept, and the undo result names them. Fields filled in on existing members by a merge are put back to their earlier values. The batch becomes `undone`, and the undo is audited (counts only, no names).

**Why delete rather than soft-delete.** People created by mistake should not stay in the database (data minimisation), and nothing else refers to an untouched member yet. Attendance and finance never point at them, because those arrive in later phases and would make the member "touched" anyway. Since Phase 4, a check-in also counts as touched (attendance is never deleted).

## ADR-034 — The browser drives photo reading, one page per request
**Date:** 2026-12-05 · **Status:** accepted (Phase 3, approved 2026-12-06)

**Decision.** Uploading photos only stores them. The review screen then calls `POST /imports/{id}/pages/{n}/read` for each pending page in turn and shows "Reading page X of Y". Each request reads one page, so no request runs long and the free hosting tier's request timeout is never hit. A page that fails can be retried (at most 3 attempts). If the browser closes, reading continues from the next pending page when the import is opened again.

**Later.** When the Phase 4 job runner exists, reading can move to it without changing the API the review screen uses.

## ADR-035 — Offline session and storage for the gate
**Date:** 2026-12-06 · **Status:** accepted (Phase 4, approved 2026-12-07)

**Decision.** The gate works with no signal; nothing else does.
- The gate list (ADR-012 fields only), today's services, local check-ins and the outbox of unsent changes live in IndexedDB (`bhma-gate`). Every check-in has a client UUID, so sending it twice is harmless.
- The last signed-in user who can use the gate (church-scope `attendance.gate`) is remembered on the phone: id, name, permission keys, home page. No password or token is stored there.
- A refresh that fails because the network is down is **not** a logout: the app opens in offline mode on the remembered user. A refresh the server refuses (401) is a logout.
- Logging out, or another user signing in, wipes all of it. Logging out first tries to send the outbox and warns, with a count, if anything would be lost.
- A service worker caches the app's pages and build files (never API responses), so the gate opens after a reload with no connection.

**Why.** Sunday mornings at the gate often have no signal (PRD 5.6). Keeping the offline copy to the gate's minimal fields limits what a lost phone exposes.

## ADR-036 — Phone search offline uses the last 3 digits
**Date:** 2026-12-06 · **Status:** accepted (Phase 4, approved 2026-12-07)

**Decision.** The phone keeps only the last 3 digits of each number (ADR-012). Offline, typing digits matches the end of a number. Online, 4 or more digits are also checked on the server, which returns the same minimal fields. The mockup shows 4 digits ("…0518"); ADR-012 wins, so the gate shows 3.

## ADR-037 — Check-in times and late syncs
**Date:** 2026-12-06 · **Status:** accepted (Phase 4, approved 2026-12-07)

**Decision.** The check-in time comes from the phone, but the server limits it to the service's date (Nairobi) and never later than now. After a register is closed, items timed before `closed_at` are still accepted (they were taken while it was open and synced late); newer ones are refused with "This register is closed." Each sync item is applied on its own (a savepoint per item), so one refusal never loses the rest.

## ADR-038 — Department register lock
**Date:** 2026-12-07 · **Status:** accepted (Phase 5, approved 2026-12-08)

**Decision.** A register can be changed until `starts_at + register_lock_hours` (church setting, 48 by default). The lock is **computed from the clock** on every request, so a late or missed cron tick never leaves a register open; an hourly job only stamps `status = locked` for lists.
- Marks taken on a phone before the lock but synced after it are accepted (as ADR-037 does for the gate). A mark timed after the lock is refused with "This register is locked."
- After the lock, changes are made online only, through `PUT /meetings/{id}/register` with a note. They need `meetings.manage` for that department (403 otherwise, 400 without a note). Each changed mark is audited with before, after and the note (ids only, no names).

## ADR-039 — Meeting marks are upserts; the later mark wins
**Date:** 2026-12-07 · **Status:** accepted (Phase 5, approved 2026-12-08)

**Decision.** Unlike a check-in, a mark changes (Present → Late → Absent). There is one row per person per meeting. A new mark replaces the stored one only if its `marked_at` is later; the phone's time is clamped to now, so a phone with a clock in the future cannot win every conflict. Resending the same mark returns `duplicate` with the stored mark, and the phone takes the server's answer. An absence needs a reason ("Other" also needs a note); until it has one, the mark stays on the phone and is not sent. Marks are never deleted (ADR-022), and a meeting is soft-deleted with its marks kept.

## ADR-040 — Offline for department registers
**Date:** 2026-12-07 · **Status:** accepted (Phase 5, approved 2026-12-08)

**Decision.** ADR-035 extends to users who can take a register (`meetings.take_register` or `meetings.manage`, any scope).
- While online, the phone keeps a pack of the user's meetings from yesterday to +7 days with their rosters (name, category, role in the department; no phone numbers), refreshed every minute. Registers opened from further back are kept too. A meeting the server no longer lists inside that window, or older than 30 days, is dropped unless it has unsent marks.
- Marks go out through the same outbox and `POST /sync` (kind `meeting_mark`).
- One register page serves every meeting (`/meetings/register?id=…`), so the service worker's single cached copy opens any register offline. Offline, the app opens `/gate` and `/meetings` only.
- Everything is wiped on logout or when another user signs in, as in ADR-035.

## ADR-041 — Attendance figures
**Date:** 2026-12-08 · **Status:** accepted (Phase 6, approved 2026-12-08)

**Decision.** One module (`app/reports/metrics.py`) computes every attendance figure the app shows: dashboard, reports and the member profile.
- **Sunday:** a Nairobi Sunday, on or before today, with at least one service. Services on other days count only in the per-service list.
- **Present:** a live (not voided) check-in at any service that date (the `sunday_presence` view, ADR-013). Headcounts ("Last Sunday 286") count everyone present: members, visitors and inactive people.
- **Members:** status `member`, not anonymised, not a placeholder. A member counts on a Sunday from `became_member_at`, or else `created_at`. Demo data dates its members from 1 January.
- **Attendance rate** for a month: the average over its Sundays of *members present ÷ members that Sunday*. The trend is this month minus last month, in points. Before a month's first Sunday, the dashboard reports the previous month. Visitors are not in the rate (Q-23).
- **Department figures:** the same, for the department and its sub-teams (current members and leaders).
- **Meeting attendance:** Present or Late ÷ all marks on registers in the period.
- **New visitors:** by `first_visit_date`. A visitor "needs follow-up" when `visitor_missed_sundays` Sundays have passed since their last visit (R-30).
- **Rounding:** halves round up (62.5 % → 63 %). Groups under 10 people also show counts ("3 of 4").

## ADR-042 — Dashboard widget registry; PDF with ReportLab
**Date:** 2026-12-08 · **Status:** accepted (Phase 6, approved 2026-12-08)

**Decision.** `GET /dashboard` builds widgets from a registry. Each entry names its scopes (church, department) and the permissions it needs in the scope being viewed. The server returns only what the user may see, and the web renders what comes back. API tests fix the exact list per role.

Report PDFs use **ReportLab**, which is pure Python, so Render needs no system libraries; charts are drawn as simple bars. Excel uses openpyxl. Exports are audited with ids and the month only.

"Share" uses the phone's share sheet with the file and falls back to a download; reports are never published as links.

## ADR-043 — Leaders manage their departments' events
**Date:** 2026-12-08 · **Status:** accepted (Phase 6, R-33, approved 2026-12-08)

**Decision.** The Department Leader and Assistant roles hold `events.manage`, scoped to their departments like their other permissions. A whole-church event needs the permission at church scope (Secretary, Bishop). Migration 0007 adds the key to existing leader system roles; `sync-permissions` never edits an existing role.

Everyone with a dashboard sees whole-church events and their departments' events. "Send reminder" records a scheduled reminder (R-32); messaging (Phase 8) sends it and will decide whether sending also needs `messages.send`.

## ADR-044 — Follow-ups are episodes keyed by an anchor date
**Date:** 2026-12-08 · **Status:** accepted (Phase 7, approved 2026-12-09)

**Decision.** A follow-up belongs to one absence: its anchor is the date the person was last seen (last visit, last Sunday present, last Present/Late at that department's meetings; the join date if never; nothing for a membership suggestion, which happens once). `dedupe_key = kind:member:department:anchor` is unique across open and closed follow-ups, so a re-run tick adds nothing (AC3), and a follow-up that was logged or dismissed is not reopened until the person comes back and is absent again. Rules only count completed Sundays (before today, with services). A new live check-in closes the person's open Sunday follow-ups, and a Present/Late mark closes their meetings follow-up for that department, in the same transaction (`auto_returned`). Logging closes a follow-up unless "Keep open" (R-37); confirming membership closes it as `confirmed`. Logs are append-only.

**Consequences.** Rules are recomputed from attendance each run (hourly job, cheap at church size) rather than kept as counters, so corrections to attendance are picked up on the next run. Closed follow-ups stay as the history of pastoral care.

## ADR-045 — Automatic inactive status and reactivation
**Date:** 2026-12-08 · **Status:** accepted (Phase 7, approved 2026-12-09)

**Decision.** A `member` with no Sunday check-in and no Present/Late meeting mark (R-38) for `inactive_after_weeks` weeks, who joined at least that long ago, is set to `inactive` by the follow-up run, audited as `member.marked_inactive` with no actor. Their next live Sunday check-in or Present/Late meeting mark sets them back to `member` (or to `visitor` if they came in as a visitor and were never confirmed, i.e. no `became_member_at` but a `first_visit_date`), audited as `member.reactivated`. The rule runs after the follow-up rules, so someone who stops coming gets an absence follow-up first and it stays open. This applies to people marked inactive by hand too. Visitors are never marked inactive; their absence is handled by `visitor_not_returned`. The rule can be switched off in settings.

## ADR-046 — SMS through SMS Gateway for Android
**Date:** 2026-12-09 · **Status:** accepted (Phase 8, R-40)

**Decision.** SMS goes out through a church Android phone running SMS Gateway for Android (open source) in Cloud Server mode (`https://api.sms-gate.app/3rdparty/v1`, Basic auth). It sits behind `SmsProvider` (`send`, `status`, `device`), chosen by `SMS_PROVIDER` = `android` / `mock` / `africastalking` (a documented stub until the church pays for Africa's Talking). Delivery reports arrive by signed webhook (HMAC-SHA256 of body + `X-Timestamp`, key from the app); a poll covers missed reports. The phone's `lastSeen` is the health signal.

**Consequences.** No sender ID or credit balance: messages show the phone's number and cost is the bundle rate from settings. Sending depends on one phone being on, charged and online, so the app shows its health and refuses "Send now" when it is quiet. Carrier limits on a SIM apply (often 30-200 SMS an hour); the setup guide covers testing them.

## ADR-047 — Sending pipeline: one message per person, idempotent, paced by the phone
**Date:** 2026-12-09 · **Status:** accepted (Phase 8, R-41)

**Decision.** A message's audience is resolved into `message_recipients` (unique per message and member). Each recipient becomes one gateway message whose id is the recipient's UUID, so a retried hand-over is refused by the gateway (409) and counted as done: no duplicates across retried ticks (PRD 5.13 AC2). A `messages.dispatch` job on every cron tick claims queued recipients with `FOR UPDATE SKIP LOCKED` in batches and resumes where it stopped; "Send now" also hands over the first batch immediately. Pacing between SMS is the phone's own delay setting (3-5 s) and hourly limit. Statuses only move forward (queued → submitted → sent → delivered, or failed).

**Consequences.** Throughput is bounded by the phone, not the server: about 12-20 SMS a minute, so 400 people take roughly 20-35 minutes. Progress shows from the phone's reports. Automatic messages use the same pipeline with an `auto_key` so each is created once.

## ADR-048 — Collections: two named people, locked once verified, church-scope access only
**Date:** 2026-12-09 · **Status:** accepted (Phase 9, R-43 to R-45)

**Decision.** A collection is recorded by a counter (`finance.record`), who names the verifier: an active holder of `finance.verify` at church scope who is not the counter. Only that verifier can confirm or reject it, and only they are notified; the counter may name someone else while it is pending. `counted_by <> verified_by` is enforced by the API and a database CHECK. The counter can edit a pending entry (audited before/after; it stays pending). A verified entry is locked: a holder of `finance.verify` + `finance.view_totals` (the Bishop) who is not the counter can reject it with a reason, and a corrected entry is recorded. Collections are never deleted. Totals count verified entries only. Every finance endpoint needs a `finance.*` permission at church scope. Member names on entries need `finance.view_individual`, except for that entry's counter and verifier. Reading a member's giving or statement writes an audit entry. Finance entries in the general audit log are hidden from anyone without `finance.view_totals`.

**Consequences.** Nobody can enter and approve their own money. A verifier who is away blocks only their entries until the counter re-assigns. The Super Admin (who holds `audit.view`) sees no amounts.

## ADR-049 — Forms: phone matching, review before any change
**Date:** 2026-12-09 · **Status:** accepted (Phase 10, R-46 to R-48)

**Decision.** Forms are `contact_update` (fields may be linked to member attributes: name, phone, location, gender, year/date of birth, department interest; plus a built-in SMS consent question) or `general`. A public form (no login, honeypot, rate-limited per IP, only an IP hash stored) records answers; the phone answer is normalised and matched to live members (one / several / none). Nothing changes a member until a holder of `forms.manage` + `members.edit` approves: the review lists each change as old → new, all ticked, and only ticked changes apply (audited as `member.updated` with the response id). Consent Yes/No is recorded on approval (ADR-021). Department interest notifies the department's leaders and adds nobody. An unmatched response can be turned into a new member (source `form`) after review. Fields with answers are removed, never deleted. A removed member's answers are deleted (ADR-014).

**Consequences.** No silent overwrites from a public link. A shared family phone needs the Secretary to choose who answered. The public endpoint never reveals whether a phone is known.

## ADR-050 — Outside guests at meetings
**Date:** 2026-12-10 · **Status:** accepted (Phase 10a, R-49; amends ADR-040 / R-29)

**Decision.** A meeting register may record people who are not in the church records: a `meeting_guests` row with name and an optional note (no phone), added on the phone through the offline outbox (`meeting_guest`, `meeting_guest_remove` on `/sync`, idempotent by client id) under the same lock rule as marks; after the lock only `meetings.manage` with a note. They are shown beside the register's counts and never change attendance rates. They stay out of Members and everything built on it (SMS, follow-ups, dashboards' people, member exports). A church-scope holder of `members.edit` or `visitors.manage` may turn one into a visitor (source `meeting`), which also marks that member present at the meeting. Rows are never deleted; removal is a soft remove, audited.

**Consequences.** Department leaders can record a visiting speaker without creating a member. Guest names are personal data of people who never joined: they are kept only on the meeting record and fall under the retention review (ADR-024) in Phase 11.

## ADR-051 — Individual attendance %
**Date:** 2026-12-10 · **Status:** proposed, built (R-50 A; refines ADR-041 for one person; build in Phase 10b)

**Decision.**
- A person's Sunday attendance is shown as "X of Y Sundays (Z%)" for a period. The default is the calendar month, with previous/next navigation and a switcher: This month, Last 3 months, This year.
- **Y:** the Sundays in the period (as ADR-041 defines a Sunday: one with at least one service, on or before today) on or after the person's start date. The start date is `first_visit_date`, or else the join date (`became_member_at`, then `created_at`).
- **X:** those Sundays on which the person was present at any service (ADR-013).
- The profile also shows a 6-month mini trend (one value per month).
- The church and department rates in ADR-041 are unchanged.

**Consequences.** People who joined recently are not penalised for Sundays before they came. Sundays with no service register don't count against anyone. One function in `app/reports/metrics.py` computes it for the profile, the PDF and reports.

## ADR-052 — Attendance backfill and go-live date
**Date:** 2026-12-10 · **Status:** proposed, built (R-50 B; build in Phase 10b)

**Decision.**
- **Who and when:** a new permission `attendance.backfill` (Bishop and Secretary by default, church scope) may record past Sunday attendance within a window: the current and previous month (setting).
- **Two ways in:**
  - per member, tick boxes for this month's past Sundays on the add/edit member form;
  - per Sunday, open a past service and tick the people present, reusing the gate register screen. It can be pre-filled from a photo of a paper register through the existing extraction service in an attendance mode; nothing is saved before review.
- **Storage:** rows are `service_attendance` with `method = backfill`, idempotent, audited, and never deleted (ADR-022). They count everywhere a gate check-in counts.
- **Go-live:** `church_settings.go_live_date` is added. Absence-based follow-up rules only consider Sundays on or after it, or earlier Sundays that have backfilled data.

**Consequences.** History can be completed after go-live without the follow-up engine treating everyone as absent for the weeks before the app was used. Working assumption: a backfilled check-in counts as a visit and can close open follow-ups, but sends no SMS and creates no notification on its own (see R-50 open points).

## ADR-053 — Absent last Sunday and service absence reasons
**Date:** 2026-12-10 · **Status:** proposed, built (R-50 C; build in Phase 10b; rules extend Phase 7)

**Decision.**
- **Who is absent:** for a Sunday, active members (status `member`), plus visitors with a Sunday present in the last 8 weeks (setting), who were not present at any service that date. Inactive, anonymised and placeholder people are left out.
- **Each row shows:**
  - consecutive Sundays missed, counted back from that Sunday over Sundays with a service, never before the person's start date or the go-live date;
  - last seen date, departments, and visit count for visitors;
  - the reason, if one was recorded.
- **Reasons:** a new table `service_absence_reasons` (service_id, member_id, reason, note, recorded_by, recorded_at), with one live reason per service and person; a later one replaces it, audited. Reasons use the meeting list (Sick, Travel, Work, Family, No reason given, Other + note).
- **Who adds a reason:** the Bishop or Secretary at church scope (`followups.manage`), or the member's department leader for their department. A logged follow-up outcome may set it.
- **Where it shows:** the dashboard card "Absent last Sunday: N" links to the service's Absent tab. Department leaders see the same, limited to their department and sub-teams.

**Consequences.** Sunday absence reasons become data that the monthly report's absence reasons can include alongside meeting reasons. The follow-up rules (ADR-044) can use the same consecutive-missed count.

## ADR-054 — Leaving people out of one message
**Date:** 2026-12-10 · **Status:** proposed, built (R-51; Phase 10c)

**Decision.**
- **Where:** on the compose screen, before Send or Schedule. "Review recipients (N)" lists everyone in the chosen audience, with a tick beside each. Unticking leaves the person out.
- **Scope:** this message only. Nobody's opt-out or consent changes; they still get future messages.
- **Storage:** the audience carries `excluded_ids`. Each left-out person still gets a recipient row: status `skipped`, `skip_reason = left_out`, no phone or text, no cost. The message's People list shows "Left out by <sender>", and the audit entry records how many were left out.
- **Checks:** a left-out id that is not in the audience is ignored. If everyone reachable is left out, the send is refused ("Nobody in this audience can receive SMS.").
- **Scheduled messages:** the list is fixed when the message is created, as today. To change it, cancel and create again.

**Consequences.** No migration: `skip_reason` is free text with no CHECK. Resending to failed numbers never includes left-out people, because they never failed.

