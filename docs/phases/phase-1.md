# Phase 1 — Foundation: auth, permissions, design system, app shell

Status: ✅ approved 2026-12-05 · Started 2026-12-04 · Built 2026-12-05

## Goal
Every seeded role can log in and sees the navigation its permissions allow. All permission rules are enforced and tested on the server. The v0 design system and app shell are in place for every later screen.

## Tasks

### API
1. **Tables** (migration `0002`):
   - Platform: `church_settings`, `audit_logs`, `notifications`.
   - Auth: `users`, `auth_sessions`.
   - Permissions: `roles`, `permissions`, `role_permissions`, `user_roles`, `user_role_departments`.
   - Pulled forward from Phase 2, schema only, because scopes and the user→member link need them (ADR-010, ADR-020): `members` (core columns), `departments`, `department_leaders`. No member or department endpoints until Phase 2.
2. **Auth** (ADR-005):
   - `POST /auth/login` accepts a phone (any accepted format) or an email, plus a password. Passwords hashed with argon2. Login is rate-limited.
   - Access JWT (flask-jwt-extended, 15 min) returned in the body.
   - Opaque refresh token in a host-only, path-limited cookie, stored hashed in `auth_sessions`. Rotated on every refresh; reusing an old token revokes the whole session family.
   - `/auth/refresh` and `/auth/logout` require the `X-Requested-With` header and a matching Origin.
   - Also `/auth/me` and `/auth/change-password`.
   - Deactivated users can't log in or refresh.
3. **Permissions:**
   - The permission catalogue in code includes ADR-019's additions. System roles are seeded with ADR-019 defaults.
   - `flask sync-permissions` is idempotent: it adds missing permissions and creates missing system roles, and never overwrites roles you have edited.
4. **Authz:**
   - `can(user, perm, department_id=None)`.
   - Department subtree via a recursive CTE.
   - `scope_for(user, perm)` returns "church" or a set of department ids.
   - A `@require(perm)` decorator.
   - Effective permissions are loaded once per request.
5. **Sensitive-grant guard** (ADR-011): no self-grant; only a holder can grant; covers both role edits and user-role assignment; audited and notifies the Bishop.
6. **Leadership-derived scope** (ADR-010): an `assign_leader` / `remove_leader` service that updates the derived `user_roles` in the same transaction. Endpoints come in Phase 2; Phase 1 has the service and tests.
7. **Users API** (`roles.manage`):
   - List, invite, update, deactivate, reset password (returns a one-time temporary password; the user must change it at next login), and assign/remove roles with scope.
   - Invite creates or links the member record (ADR-020).
8. **Roles API** (`roles.manage`): list/create/update/delete roles and toggle permissions. System roles can be edited but not deleted. `GET /permissions`.
9. **Settings, notifications, audit:** `GET/PATCH /settings` (`settings.manage`), the notifications endpoints, `GET /audit-logs` (`audit.view`). Every write is audited.
10. **CLI:** `create-superadmin`, `create-user`, `grant-sensitive` (recovery), `sync-permissions`, and `seed-demo` (dev only; refuses to run in production).
11. **Plumbing:** CORS limited to `APP_ORIGIN` with credentials, a request id, and basic security headers.

### Web
12. **Design system:** port the v0 theme, fonts (Atkinson Hyperlegible, Source Serif 4), shadcn/base-ui Button, and the church components (Brand, AppShell, Sidebar, BottomNav, TopBar, SectionCard, StatCard, ListRow + InitialsAvatar, StatusBadge, skeletons).
13. **Auth client:**
    - Access token held in memory only.
    - Silent refresh on load and after a 401, done once with a lock so parallel calls don't all refresh.
    - `AuthProvider` + `useAuth`, plus a route guard.
    - Login screen.
    - A change-password screen, forced when the user must change it.
14. **Role-aware navigation:**
    - The nav is built from `/auth/me` permissions: sidebar on desktop, bottom nav on mobile (Home, Members, Register, Messages, More) plus a "More" sheet.
    - Gate ushers land on `/gate`.
    - The Restricted screen shows for routes without permission.
    - Pages for later phases show "Coming in Phase N".
15. **Settings screen** (v2 mockup), in Phase 1 scope only:
    - Church profile with edit.
    - Users & roles: invite, role badge, reset password, deactivate.
    - "What each role can do" role editor with permission toggles and the sensitive-permission guard.
    - Log out.
    - The automatic rules and data & privacy sections come in Phases 7 and 11.
16. **PWA:** manifest plus icons (192, 512, maskable, apple). The service worker comes in Phase 4, with offline support.

### Tests and CI
17. **pytest:**
    - Auth flows: login with phone or email, wrong password, deactivated user, refresh rotation, reuse detection, CSRF checks, logout.
    - `can()` and scope, including subtrees.
    - A permission matrix: every default role against every Phase 1 endpoint.
    - Sensitive-grant rules.
    - Derived leadership scope.
    - User→member requirement.
    - Seeds are idempotent.
18. **Vitest:** nav filtering by permissions, the refresh-once lock, and E.164 phone normalisation (shared test table with the API).
19. **Playwright:**
    - Every seeded role logs in and sees its expected navigation.
    - Restricted screen.
    - An usher lands on the gate page.
    - CI gets an `e2e` job: Postgres → migrate → sync → seed-demo → API + built web → Playwright (Chromium).

## Migrations
- `0002_foundation`: all tables above, with their constraints and indexes.
- Tested `upgrade head` → `downgrade base` → `upgrade head` on an empty database (in CI).

## Risks
- `@base-ui/react` and shadcn "base-nova" are new, so they have fewer examples. Only Button is ported, plus primitives as needed.
- Cookie behaviour differs in local dev (localhost:3000 → localhost:5050 counts as same-site, so it works). Cross-site staging needs the shared domain (ADR-005).
- The rate limiter keeps counts in memory (single Render instance). Revisit in Phase 11.

## Exit criteria
- Each seeded role logs in and sees the right navigation (Playwright).
- Permission tests cover every default role (pytest matrix).
- The design matches the v0 reference (tokens, type, components); layouts follow the v2 mockups.

## Outcome
- All tasks above are done. Deviations: department-scoped role assignment in the UI waits for the Departments screens in Phase 2 (the API supports it today); leaders get their scope through `department_leaders`.
- New decisions: ADR-026 (how sensitive grants are authorised), ADR-027 (session details), ADR-028 (core people tables created now), ADR-029 (API port 5050).
- New open questions: Q-18 (a Treasurer can pass on the Treasurer role), Q-19 (new Bishops only via the CLI).
- Checks: ruff, mypy strict, 96 pytest tests; ESLint, Prettier, tsc, 32 Vitest tests, production build; 28 Playwright tests (desktop + Pixel 7).
