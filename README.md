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
make api-dev        # http://localhost:5050/health
make web-dev        # http://localhost:3000
make check          # lint, typecheck, tests, build (same as CI)
```

### Demo data (development only)
```bash
cd apps/api && uv run flask --app wsgi seed-demo
```
Every demo account's password is `Demo-pass-2026`. The demo data refuses to load in production.

| Role | Log in with |
|---|---|
| Bishop | `bishop@demo.bhma.test` or `0711 000 001` |
| Secretary | `secretary@demo.bhma.test` |
| Department Leader (Praise & Worship) | `leader@demo.bhma.test` |
| Assistant Leader (Intercessors) | `assistant@demo.bhma.test` |
| Gate Usher | `usher@demo.bhma.test` / `0711 000 006` (phone only) |
| Treasurer | `treasurer@demo.bhma.test` |
| Super Admin | `admin@demo.bhma.test` |

### End-to-end tests
Start the API (`make api-dev`) and a production build of the web app (`pnpm build && pnpm start`), then run `pnpm test:e2e` in `apps/web`. The first time, install the browser with `pnpm exec playwright install chromium`.

### Creating real accounts (production)
```bash
flask --app wsgi sync-permissions
flask --app wsgi create-superadmin --email you@example.com
flask --app wsgi create-user --role bishop --name "Full Name" --gender male --phone 07XXXXXXXX  # first Bishop only
```
Later Bishops change through **Settings → Bishop role** (the Bishop starts, a Super Admin confirms). If the Bishop is unavailable, a Super Admin runs, on the server:
```bash
flask --app wsgi emergency-bishop --to <new bishop email/phone> --reference "<letter ref>" --by <super admin email/phone>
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
