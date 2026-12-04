# Phase 0 — Plan and scaffold

Status: awaiting owner review · Started 2026-12-04

## Goal
Turn the kickoff brief into project documents and scaffold the monorepo with working tooling and CI. **No feature code.**

## Tasks
1. Docs: `PRD.md`, `ARCHITECTURE.md`, `DATA_MODEL.md` (Mermaid ERD), `API.md`, `ROADMAP.md`, `DECISIONS.md` (ADRs), `OPEN_QUESTIONS.md`, `IDEAS.md`, `CHANGELOG.md`.
2. Repo: `apps/api`, `apps/web`, `scripts/`, `design/` (untouched), `docker-compose.yml`, `.editorconfig`, `.gitignore`, `.env.example` per app, `Makefile`, `CLAUDE.md`.
3. API scaffold: Flask app factory, config from env, JSON logging, `/health` (checks DB), standard error shape, SQLAlchemy 2 + Alembic with an empty baseline migration, ruff + mypy + pytest.
4. Web scaffold: Next.js 16 (App Router, TypeScript, Tailwind v4), ESLint, Prettier, Vitest (one sample test), Playwright config (not run in CI yet).
5. CI: GitHub Actions — API job (Postgres service, uv, ruff, mypy, `alembic upgrade head` on empty DB, pytest) and Web job (pnpm, lint, typecheck, Vitest, build).

## Files expected
```
CLAUDE.md  Makefile  docker-compose.yml  .editorconfig  .gitignore
.github/workflows/ci.yml
apps/api/{pyproject.toml, uv.lock, .python-version, .env.example, alembic.ini, migrations/, app/, tests/}
apps/web/{package.json, pnpm-lock.yaml, .env.example, next.config.ts, tsconfig.json, eslint.config.mjs, vitest.config.ts, playwright.config.ts, src/}
docs/*.md  docs/phases/phase-0.md
scripts/README.md
```

## Migrations
Only the Alembic baseline (empty revision). Verify `alembic upgrade head` on an empty database.

## Tests
- API: `GET /health` returns 200 with `db: ok` against real Postgres; unknown route returns the standard error shape.
- Web: one Vitest sanity test (`cn()` utility).

## Risks
- Cross-site cookies (mitigated: shared domain, ADR-005).
- Render cold starts on Sunday morning (keep-warm, offline gate register).
- Next 16 / React 19 / base-ui are recent; some libraries may lag.
- No Git remote yet → CI cannot run until one is added.
- Local Python is 3.14; project pins 3.12 via uv.

## Exit criteria
- Docs reviewed by the owner.
- `docker compose up -d` + both apps start locally.
- CI green (once a remote exists; all CI steps verified locally).
- All assumptions and open questions listed in `OPEN_QUESTIONS.md` / `DECISIONS.md`.
