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
It also adds four past Sundays of attendance so the gate shows visit counts, weekly meetings for the two demo leaders with two past registers, and four upcoming events. Every demo account's password is `Demo-pass-2026`. The demo data refuses to load in production.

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

### Imports (sheet and register photos)
Dev and tests use mock providers: photos are stored under `apps/api/var/storage` and "read" from fixture answers. To read real photos, set in `apps/api/.env`:
```bash
EXTRACTION_PROVIDER=anthropic
ANTHROPIC_API_KEY=...            # server only
STORAGE_PROVIDER=supabase        # private bucket; SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_BUCKET
```
Measure reading accuracy on the synthetic register pages (or your own in `apps/api/tests/fixtures/registers/private/`, git-ignored):
```bash
cd apps/api && uv run flask --app wsgi eval-extraction --provider mock       # or anthropic (costs money)
```
Real register photos never go in git.

### Background jobs (cron)
There is no always-on worker (ADR-006). Set `CRON_SECRET` in the API's `.env`, then either run due jobs by hand:
```bash
cd apps/api && uv run flask --app wsgi cron-tick
```
or let `.github/workflows/cron.yml` call `POST /internal/cron/tick` every 15 minutes (and every 10 minutes on Sunday mornings to keep the API warm). It needs the repository variable `API_URL` and the secret `CRON_SECRET`, and skips until both exist.

The tick also runs the follow-up rules every hour and the Monday digest from 08:00. To run the rules now:
```bash
cd apps/api && uv run flask --app wsgi followups-run
```

SMS (Phase 8) uses the mock provider in development: messages are "handed over" instantly and shown as pending, then delivered when the tick polls 30 minutes later. To hand over now: `uv run flask --app wsgi sms-dispatch`. Connecting the real church phone: [docs/SMS_GATEWAY_SETUP.md](docs/SMS_GATEWAY_SETUP.md).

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
