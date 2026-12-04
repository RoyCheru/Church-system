# CLAUDE.md

Church Management System for **Banana Hills Main Altar** (Kenya). Read before working.

## Source of truth
- Brief: `CLAUDE_CODE_KICKOFF.md`. Product: `docs/PRD.md`. Decisions: `docs/DECISIONS.md` (ADRs override the brief where they differ). Open items: `docs/OPEN_QUESTIONS.md`.
- Current phase plan: `docs/phases/phase-N.md`. Status: `docs/ROADMAP.md`.

## Working rules
- Work in phases; write `docs/phases/phase-N.md` first; **stop for "approved" before the next phase**.
- Definition of done: exit criteria met, migrations run from empty DB, `make check` green, server-side permission tests for anything new, docs + CHANGELOG updated, summary to owner.
- Ask, don't guess. No scope beyond the brief — park ideas in `docs/IDEAS.md`.
- Every endpoint checks permissions server-side via `can()` / scoping helpers. UI hiding is never protection.
- No secrets in code; `.env.example` in each app. External services (SMS, AI, storage, WhatsApp) behind interfaces with mocks used in dev/tests.
- Conventional commits (`feat:`, `fix:`, `chore:`, `docs:`, `test:`), small and clear.

## Conventions
UTC storage, Africa/Nairobi for "Sunday"/"month"; money in integer cents (KES); phones E.164; UUID ids (client-generated offline); soft delete for members/departments/meetings/events; never delete attendance or finance; API errors `{error:{code,message,details}}`; pagination `?page=&page_size=`.

## Design
v0 theme + components in `design/reference/v0-dashboard/project` define the look; v2 mockups in `design/screens/` define layout. Mobile first (390 px), tap targets ≥ 48 px, body ≥ 16 px, contrast ≥ 7:1 body.

## Commands
```
make db-up            # Postgres on localhost:5440
make api-install api-migrate api-dev    # API on :5050 (uv, Python 3.12)
make web-install web-dev                # Web on :3000 (pnpm, Node 24)
make check            # everything CI runs
```
