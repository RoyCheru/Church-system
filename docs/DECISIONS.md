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

**Decision.** Sensitive = `finance.*`, `pastoral_notes.*`.
- Nobody can grant a sensitive permission (directly, or via a role that contains it) **to themselves**.
- Only a user who **already holds** that permission can grant it to others; `roles.manage` alone is not enough.
- Every grant/revoke is audited and notifies the Bishop in-app.
- The Bishop is seeded with all sensitive permissions at install.
- **Recovery** (e.g. no active holder remains): server-only CLI `flask grant-sensitive --to <user> --permission <perm>` — requires shell access on the server, is not reachable from the app, writes an audit entry and notifies all current holders + the Bishop.

## ADR-012 — Gate usher data access
**Date:** 2026-12-04 · **Status:** accepted

Gate ushers get **403 on `/members`**. They use only `GET /api/v1/gate/search` (and the gate cache endpoint) returning `id, full_name, category, location, phone_last3, status, visit_count`. The offline cache stores only these fields and is cleared on logout. The usher's `members.view` grant from the brief is therefore **not** seeded; gate search is authorised by `attendance.gate`.

## ADR-013 — Multiple services per Sunday
**Date:** 2026-12-04 · **Status:** accepted

Attendance is stored per service. For department stats, follow-up rules, visit counts and attendance %, a member is **present that Sunday if they attended any service on that date**. Church totals count **unique people per Sunday**; reports also show per-service counts separately. A shared SQL view/helper `sunday_presence(member_id, date)` is the only place this rule lives.

## ADR-014 — Delete-on-request = anonymise, Bishop-approved
**Date:** 2026-12-04 · **Status:** accepted

A `deletion_requests` record (requested_by, reason, status, approved_by Bishop) is required per request. On approval, in one transaction: clear name, phone, location, date_of_birth, birth_year; delete pastoral notes and that person's form answers; blank phone numbers in message history; delete import raw data and photo crops for that person's import rows; unlink household. Attendance and finance rows stay, re-linked to a single **"Removed member"** placeholder. The audit entry records that a deletion happened (request id, actor, time) — **no personal data**.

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
