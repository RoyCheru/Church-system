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
**Date:** 2026-12-04 · **Status:** accepted (Q-06); final messaging rule open (Q-15)

`members.consent_status` = `pending` / `given` / `withdrawn`, plus `consent_given_at`, `consent_method` (form / verbal / paper / app) and `consent_recorded_by`. Imported members start `pending`. Consent is captured through the contact-update form or recorded verbally by the Secretary. Every SMS ends with a short opt-out line. Church-scope dashboards show a "consent pending" count.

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
