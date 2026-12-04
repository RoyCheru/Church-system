# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Dates in Africa/Nairobi.

## [Unreleased]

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
