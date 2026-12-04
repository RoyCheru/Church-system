# Changelog

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Dates in Africa/Nairobi.

## [Unreleased]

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
