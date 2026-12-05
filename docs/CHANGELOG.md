# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Dates in Africa/Nairobi.

## [Unreleased]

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
