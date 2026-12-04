# Architecture

Version 0.1 · 2026-12-04. Decisions referenced as ADR-NNN live in `DECISIONS.md`.

## 1. System overview

```mermaid
flowchart LR
  subgraph Phone["Phone / desktop browser"]
    PWA["Next.js PWA<br/>TanStack Query · Dexie (IndexedDB)<br/>Service worker"]
  end
  subgraph Netlify["Netlify — app.&lt;domain&gt;"]
    Static["Static + SSR assets"]
  end
  subgraph Render["Render — api.&lt;domain&gt;"]
    API["Flask API (gunicorn)<br/>/api/v1/* · /internal/cron/tick · /health"]
  end
  subgraph Supabase
    PG[("Postgres")]
    ST[("Storage<br/>private buckets")]
  end
  Cron["GitHub Actions cron<br/>every 10–15 min"]
  AT["Africa's Talking SMS"]
  AI["Anthropic API (vision)"]
  Sentry["Sentry"]

  PWA --> Static
  PWA -- "HTTPS JSON + Bearer JWT<br/>refresh cookie (path-limited)" --> API
  API --> PG
  API --> ST
  API --> AT
  AT -- delivery reports webhook --> API
  API --> AI
  Cron -- "POST tick (X-Cron-Secret)<br/>Sunday keep-warm /health" --> API
  PWA -.-> Sentry
  API -.-> Sentry
```

## 2. Backend (`apps/api`)

```
app/
  __init__.py        create_app(): config, logging, extensions, errors, blueprints
  config.py          pydantic-settings Settings (env-driven)
  extensions.py      db (Flask-SQLAlchemy over SQLAlchemy 2 DeclarativeBase)
  errors.py          ApiError + {error:{code,message,details}} handlers
  logging.py         JSON log formatter
  health.py          GET /health
  auth/              login, refresh, logout, password reset            (Phase 1)
  authz/             can(), @require(perm), scoping helpers, seeds     (Phase 1)
  audit/  notifications/  settings/                                    (Phase 1)
  members/ households/ departments/                                    (Phase 2)
  imports/  (sheet parser, ExtractionProvider, review)                 (Phase 3)
  services/ gate/  (Sunday services, check-in, sync)                   (Phase 4)
  meetings/                                                            (Phase 5)
  dashboard/ (widget registry) events/ reports/                        (Phase 6)
  followups/ jobs/ (rules, runner, cron tick)                          (Phases 4, 7)
  messaging/ (SmsProvider, templates, audiences, webhook)              (Phase 8)
  finance/                                                             (Phase 9)
  forms/                                                               (Phase 10)
  providers/ (storage, sms, extraction — real + mock)                  (as needed)
migrations/          Alembic
tests/               pytest (real Postgres), factories, frozen time
```

Each module is a blueprint under `/api/v1/<module>` with `routes.py` (thin), `schemas.py` (Pydantic), `service.py` (business logic, transactions), `models.py`. Routes never query outside the scoping helpers.

### Request pipeline
1. CORS (only `APP_ORIGIN`, credentials) → 2. JWT verification (`Authorization: Bearer`) → load user + effective permissions (cached per request) → 3. `@require("perm")` decorator → 4. Pydantic validation → 5. service call inside a transaction → 6. audit write (same transaction) → 7. JSON response or `ApiError`.

### Permissions (ADR-010, ADR-011)
- `can(user, perm, department_id=None)`: true if any of the user's roles grants `perm` with church scope, or with a department scope whose subtree contains `department_id`.
- Department subtree resolved with a recursive CTE, cached per request.
- Scoping helpers return SQLAlchemy `Select` objects already filtered: `scoped_members(user)`, `scoped_departments(user)`, `scoped_meetings(user)` …
- Field-level rules (e.g. contacts need `members.view_contacts`) applied in response schemas from a per-request permission set.
- Sensitive grant guard in the role/user-role service; recovery via CLI only.

## 3. Frontend (`apps/web`)

```
src/
  app/                 App Router routes: (auth)/login, (app)/dashboard, members, gate, …
  components/ui/       shadcn (base-ui) primitives ported from v0
  components/church/   StatCard, SectionCard, ListRow, StatusBadge, BottomNav, Sidebar, TopBar … (from v0)
  lib/api/             fetch wrapper (auth header, refresh-on-401, error shape), typed endpoints
  lib/auth/            in-memory access token, refresh, current user + permissions
  lib/offline/         Dexie DB, outbox queue, sync worker, gate member cache
  lib/format/          phone normalise (E.164), money (KES), dates (Africa/Nairobi), category
```

- Server state via TanStack Query; navigation and widgets driven by the permission list returned at login (`/auth/me`), but **the server is the only enforcement**.
- Mobile: bottom nav (Home, Members, Register [raised], Messages, More). Desktop: left sidebar. Usher: lands on `/gate`.
- PWA: manifest + icons, service worker caching the app shell and gate route; data is never cached by the service worker — only Dexie holds offline data (explicit and clearable on logout).

## 4. Authentication (ADR-005)

```mermaid
sequenceDiagram
  participant B as Browser (app.<domain>)
  participant A as API (api.<domain>)
  B->>A: POST /api/v1/auth/login {identifier, password}
  A-->>B: 200 {access_token, user} + Set-Cookie refresh (HttpOnly, Secure, SameSite=Lax, Path=/api/v1/auth/refresh)
  B->>A: GET /api/v1/... Authorization: Bearer <access>
  A-->>B: 401 token_expired (after ~15 min)
  B->>A: POST /api/v1/auth/refresh (cookie, X-Requested-With, Origin checked)
  A-->>B: 200 {access_token} + rotated refresh cookie
```

- Refresh tokens stored hashed (`auth_sessions`), rotated on use; reuse of a rotated token revokes the whole session family.
- Offline: queued writes wait; when online, the client refreshes first, then syncs.
- Proxy mode (pre-domain): Netlify rewrites `/api/*` → Render; same-origin, no CORS. Dev/demo only.

## 5. Offline sync (ADR-007)

```mermaid
sequenceDiagram
  participant UI as Gate UI
  participant Q as Dexie outbox
  participant S as Sync worker
  participant A as API
  UI->>Q: put {id: uuid, type: checkin, service_id, member_id, at}
  UI-->>UI: show checked-in immediately
  S->>A: POST /api/v1/sync {items:[...]} (when online)
  A-->>S: per-item {id, status: created|existing|rejected, server_record}
  S->>Q: remove created/existing; keep rejected with reason
```

- Server upserts by client id **and** natural key (`service_id, member_id`) → two ushers = one record.
- Tap-again before sync deletes the queued item. After sync it sends a `checkin_void` item (ADR-022): allowed while the register is open for the original usher or any `attendance.gate` holder. After close, only Secretary/Bishop can void, with a reason. Always audited, never deleted.
- Gate cache: `GET /api/v1/gate/cache` (ADR-012 fields only) with `since` delta; stored in Dexie; cleared on logout.

## 6. Job runner (ADR-006)

- `jobs(kind, dedupe_key UNIQUE, run_at, status, attempts, last_error, payload)`.
- `POST /internal/cron/tick` with `X-Cron-Secret`:
  1. **Schedule**: insert due periodic jobs with deterministic keys (e.g. `create_sunday_services:2026-12-06`, `followup_rules:2026-12-07`) — `ON CONFLICT DO NOTHING`.
  2. **Run**: claim pending jobs `FOR UPDATE SKIP LOCKED`, time-boxed (~20 s), retry with backoff, max attempts then `failed`.
- Job kinds: create Sunday services, create meetings from schedules, lock registers, follow-up rules, inactive marking, message batches, automatic messages, Monday digest, retention (ADR-024), cleanup.
- GitHub Actions workflow calls tick every 15 min and `/health` every 10 min Sundays 06:00–13:00 Africa/Nairobi (03:00–10:00 UTC).

## 7. Provider interfaces (ADR-016)

| Interface | Real | Mock (dev/test default) |
|---|---|---|
| `StorageProvider` | Supabase Storage (private, signed URLs) | local files in `apps/api/var/` |
| `SmsProvider` | Africa's Talking (+ delivery webhook, balance) | records sends, simulates delivery reports |
| `ExtractionProvider` | Anthropic API (`ANTHROPIC_MODEL`) | returns fixture JSON per image hash |
| `WhatsAppProvider` | Cloud API (later) | — |

## 8. Environments
| | Development | Test / CI | Production |
|---|---|---|---|
| DB | Docker Postgres 16 :5440 `bhma` | `bhma_test` / CI service | Supabase |
| Providers | mock | mock | real |
| Web | `pnpm dev` :3000 | build + Vitest (+ Playwright from Phase 1) | Netlify |
| API | `flask run` :5000 | pytest | Render (gunicorn) |
| Origins | `http://localhost:3000` / `:5000` | — | `https://app.<domain>` / `https://api.<domain>` |

## 9. Observability and security
- JSON logs to stdout (Render captures); request id per request (Phase 1).
- Sentry in both apps (Phase 11), PII scrubbing on.
- Rate limiting (auth, public forms), security headers, input validation everywhere (Phase 11 hardening; basics from Phase 1).
- Audit log: all writes + sensitive reads (individual giving, pastoral notes, exports).
