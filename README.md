# Banana Hills Main Altar — Church Management System

Mobile-first PWA + Flask API for running one church: members, gate attendance (offline), department registers, visitors and follow-up, messaging, finance, forms, reports.

## Quick start
Requirements: Docker, [uv](https://docs.astral.sh/uv/), Node 24 + pnpm.

```bash
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env.local
make db-up
make api-install api-migrate
make web-install
make api-dev        # http://localhost:5000/health
make web-dev        # http://localhost:3000
make check          # lint, typecheck, tests, build (same as CI)
```

## Layout
```
apps/api     Flask API (Python 3.12, SQLAlchemy 2, Alembic, Pydantic)
apps/web     Next.js 16 PWA (TypeScript, Tailwind v4, shadcn/base-ui)
design       v0 reference + screen mockups
docs         PRD, architecture, data model, API, roadmap, ADRs, phases
scripts      DB init, seeds, utilities
```

See `docs/` for everything else.
