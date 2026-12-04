# API

Version 0.1 · 2026-12-04. REST + JSON under `/api/v1`. This is the planned endpoint list; each phase updates it with request/response schemas as endpoints are built. **Status:** ✅ built · ⬜ planned.

## Conventions
- **Auth:** `Authorization: Bearer <access JWT>` on every `/api/v1` route except `auth/login`, `auth/refresh`, public forms and webhooks. Refresh cookie per ADR-005.
- **Errors:** always `{"error": {"code": "snake_case", "message": "Human readable", "details": {}}}`. Codes: `validation_error` (422, `details.fields`), `unauthorized` (401), `token_expired` (401), `forbidden` (403), `not_found` (404), `conflict` (409), `rate_limited` (429), `internal_error` (500).
- **Pagination:** `?page=1&page_size=25` (max 100) → `{"items": [...], "page": 1, "page_size": 25, "total": 312}`.
- **Filtering/search:** `?q=` plus documented filters per list.
- **Times:** ISO 8601 UTC in/out; Sunday/month parameters are Nairobi local dates (`YYYY-MM-DD`, `YYYY-MM`).
- **Money:** `amount_cents` integers.
- **Idempotency:** offline-created items carry a client `id` (UUID); re-sending returns the existing record.
- **Scope:** "scoped" = results filtered to the caller's church or department scope; out-of-scope ids return 404.
- **Audit:** every write is audited; reads marked 🔍 are audited too.

## Platform
| Method | Path | Permission | Ph | Status |
|---|---|---|---|---|
| GET | `/health` | public | 0 | ✅ |
| POST | `/internal/cron/tick` | `X-Cron-Secret` header | 4 | ⬜ |

`GET /health` → `200 {"status":"ok","db":"ok"}` or `503 {"status":"degraded","db":"unavailable"}`.

## Auth & account (Phase 1) ✅
| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/auth/login` | public, rate-limited (`LOGIN_RATE_LIMIT`, default 10/min, 50/h per IP) | Body `{identifier, password}`; identifier = email or Kenyan phone in any accepted format. Returns `{access_token, expires_in, user, permissions, home}` and sets the refresh cookie. Errors: `invalid_credentials` (same for unknown user and wrong password), `account_inactive`, `rate_limited`. |
| POST | `/auth/refresh` | refresh cookie + `X-Requested-With: bhma` + `Origin` = `APP_ORIGIN` | Rotates the refresh token (new cookie) and returns `{access_token, expires_in}`. Replaying a rotated token revokes the whole session family. Errors: `csrf_failed` (403), `unauthorized` (401). |
| DELETE | `/auth/refresh` | same CSRF checks | **Logout.** Lives on the refresh path because the cookie is path-limited to it (ADR-005, ADR-027). Revokes the session family, clears the cookie, 204. |
| GET | `/auth/me` | authenticated | `{user, permissions, home}`. `permissions` maps each key to `"church"` or a list of department ids (sub-departments included). `home` = first screen the user can open. |
| POST | `/auth/change-password` | authenticated | `{current_password, new_password}` (min 8). Revokes every session, issues a new one. |

While `must_change_password` is true, every other endpoint returns 403 `password_change_required`.

## Users, roles, settings, audit, notifications (Phase 1) ✅
"Role admin view" (ADR-026) = `roles.manage` **or** any sensitive permission at church scope.

| Method | Path | Permission |
|---|---|---|
| GET | `/users` · `/users/{id}` | role admin view |
| POST | `/users` (invite) | `roles.manage`. Body: `member_id` **or** `full_name` + `gender` (+ `location`); `phone` and/or `email`; optional `role {role_id, scope, department_ids}`. Returns `{user, temporary_password}` (shown once). |
| PATCH | `/users/{id}` | `roles.manage` — `email`, `phone` |
| POST | `/users/{id}/reset-password` | `roles.manage` (not yourself). Returns `{user, temporary_password}`; revokes sessions. |
| POST | `/users/{id}/deactivate` · `/activate` | `roles.manage` (not yourself) |
| POST | `/users/{id}/roles` | role admin view **plus** the grant rules (ADR-011/026): non-sensitive permissions in the role need `roles.manage`; sensitive ones need the actor to hold them; no self-grant of sensitive roles; user must be linked to a member unless the role is Super Admin (ADR-020). |
| DELETE | `/users/{id}/roles/{user_role_id}` | same rules; leadership-derived roles → 409 (change them under Departments). |
| GET | `/permissions` | role admin view |
| GET | `/roles` | role admin view (includes `user_count`) |
| POST | `/roles` | `roles.manage` (+ holder rule for any sensitive permission) |
| PATCH | `/roles/{id}` | rename/describe: `roles.manage`; permission changes: per-permission rules above |
| DELETE | `/roles/{id}` | `roles.manage`; system roles and roles in use → 409 |
| GET | `/settings` | authenticated |
| PATCH | `/settings` | `settings.manage` — `name`, `branch`, `location`, `logo_url`, `sms_sender_id` (≤ 11 alphanumerics), `sms_rate_cents`, `service_times[{weekday, time HH:MM, title}]`. Rules and message toggles become editable with their features. |
| GET | `/audit-logs?entity=&entity_id=&action=` | `audit.view` |
| GET | `/notifications` (own, with `unread_count`) · POST `/notifications/{id}/read` · POST `/notifications/read-all` | authenticated |

## Members, households, departments (Phase 2)
| Method | Path | Permission |
|---|---|---|
| GET | `/members` | `members.view` (scoped; contacts need `members.view_contacts`; ushers 403) |
| POST | `/members` | `members.edit` |
| GET | `/members/{id}` | `members.view` (scoped) |
| PATCH/DELETE | `/members/{id}` | `members.edit` (soft delete) |
| POST | `/members/{id}/confirm-membership` | `members.approve_membership` |
| GET | `/members/duplicates?name=&phone=` | `members.edit` |
| GET/POST | `/members/{id}/pastoral-notes` | `pastoral_notes.view` 🔍 / `pastoral_notes.edit` |
| GET | `/members/{id}/export` | `members.export_data` 🔍 (data-access request) |
| POST | `/members/{id}/consent` | `members.edit` (record verbal/paper consent or withdrawal) |
| POST | `/members/{id}/deletion-requests` | `members.edit` |
| POST | `/deletion-requests/{id}/approve` · `/reject` | `members.approve_deletion` (Bishop; see Q-07) |
| GET/POST | `/households` · GET/PATCH/DELETE `/households/{id}` | `households.manage` |
| GET | `/departments` (tree) · `/departments/{id}` | `members.view` (scoped) |
| POST/PATCH/DELETE | `/departments[/{id}]` | `departments.manage` |
| GET/POST/DELETE | `/departments/{id}/members` | `departments.manage` (leaders: view scoped) |
| GET/POST/DELETE | `/departments/{id}/leaders` | `departments.manage` (updates derived scope, ADR-010) |

## Imports (Phase 3)
| Method | Path | Permission |
|---|---|---|
| POST | `/imports/sheet` (multipart) | `members.import` |
| POST | `/imports/photo` (multipart, 1..N pages) | `members.import` |
| GET | `/imports` · `/imports/{id}` | `members.import` |
| PATCH | `/imports/{id}/mapping` | `members.import` |
| GET/PATCH | `/imports/{id}/rows` · `/imports/{id}/rows/{row_id}` | `members.import` |
| POST | `/imports/{id}/commit` | `members.import` |
| POST | `/imports/{id}/undo` (≤ 24 h) | `members.import` |
| GET | `/imports/{id}/pages/{page_id}/thumbnail` (signed URL) | `members.import` |

## Services & gate (Phase 4)
| Method | Path | Permission |
|---|---|---|
| GET | `/services?date=` · `/services/today` | `attendance.gate` or `attendance.view_live` |
| POST | `/services` (ad-hoc) | `attendance.gate` |
| POST | `/services/{id}/close` | `attendance.gate` |
| GET | `/services/{id}/summary` | `attendance.gate` |
| GET | `/gate/cache?since=` | `attendance.gate` — ADR-012 fields only |
| GET | `/gate/search?q=` | `attendance.gate` — ADR-012 fields only |
| POST | `/gate/visitors` | `visitors.quick_add` |
| POST | `/services/{id}/attendance/{attendance_id}/void` | open: `attendance.gate`; closed: Secretary/Bishop + reason (ADR-022) |
| POST | `/sync` | per item: `attendance.gate` / `attendance.mark_early_arrival` / `meetings.take_register` |
| GET | `/services/{id}/live?department_id=` | `attendance.view_live` (scoped) |
| POST | `/services/{id}/early-arrivals` | `attendance.mark_early_arrival` (scoped) |

## Meetings (Phase 5)
| Method | Path | Permission |
|---|---|---|
| GET/POST | `/meeting-schedules` · PATCH/DELETE `/{id}` | `meetings.manage` (scoped) |
| GET/POST | `/meetings` · GET/PATCH/DELETE `/meetings/{id}` | `meetings.manage` (scoped) |
| GET/PUT | `/meetings/{id}/register` | `meetings.take_register` (scoped; locked → `meetings.manage` + note) |

## Dashboard, events, reports, attendance (Phase 6)
| Method | Path | Permission |
|---|---|---|
| GET | `/dashboard?department_id=` | `dashboard.church` or `dashboard.department` — server returns only allowed widgets |
| GET/POST | `/events` · GET/PATCH/DELETE `/events/{id}` | read: authenticated (scoped); write: `events.manage` |
| POST | `/events/{id}/reminder` | `events.manage` + `messages.send` |
| GET | `/reports/attendance?month=&department_id=` | `reports.church` / `reports.department` (scoped) |
| GET | `/reports/attendance/export?format=pdf\|xlsx` | `reports.export` 🔍 |
| GET | `/members/{id}/attendance` · `/members/{id}/attendance.pdf` | `members.view` (scoped) |

## Follow-ups & visitors (Phase 7)
| Method | Path | Permission |
|---|---|---|
| GET | `/visitors?filter=need_followup\|attending\|followed_up\|all` | `visitors.manage` |
| GET | `/followups?kind=&status=` | `followups.view` (scoped) |
| POST | `/followups/{id}/logs` | `followups.manage` (scoped) |
| POST | `/followups/{id}/dismiss` | `followups.manage` (scoped) |

## Messaging (Phase 8)
| Method | Path | Permission |
|---|---|---|
| GET/POST | `/message-templates` · PATCH/DELETE `/{id}` | `messages.templates.manage` |
| POST | `/messages/preview` (recipient count, units, cost) | `messages.send` |
| GET/POST | `/messages` · GET `/messages/{id}` | `messages.send` |
| GET | `/messages/{id}/recipients` | `messages.send` |
| POST | `/messages/{id}/resend-failed` | `messages.send` |
| POST | `/messages/{id}/cancel` | `messages.send` |
| GET | `/messaging/balance` | `messages.send` |
| POST | `/webhooks/africastalking/delivery` | provider signature/secret |

## Finance (Phase 9)
| Method | Path | Permission |
|---|---|---|
| GET | `/finance/summary?month=` | `finance.view_totals` |
| GET | `/collections?month=&type=&status=` | `finance.view_totals` (member names need `finance.view_individual` 🔍) |
| POST | `/collections` | `finance.record` |
| PATCH | `/collections/{id}` | `finance.record` (pending only, audited) |
| POST | `/collections/{id}/verify` · `/reject` | `finance.verify` (≠ counter) |
| GET | `/members/{id}/giving` · `/members/{id}/giving-statement.pdf` | `finance.view_individual` 🔍 |

## Forms (Phase 10)
| Method | Path | Permission |
|---|---|---|
| GET/POST | `/forms` · GET/PATCH/DELETE `/forms/{id}` | `forms.manage` |
| GET | `/forms/{id}/responses` · `/forms/{id}/responses.xlsx` | `forms.manage` |
| POST | `/form-responses/{id}/approve` · `/reject` · `/convert-to-member` | `forms.manage` + `members.edit` |
| GET | `/public/forms/{slug}` | public |
| POST | `/public/forms/{slug}/responses` | public (rate-limited, honeypot) |

## Data & privacy (Phases 2, 11)
| Method | Path | Permission |
|---|---|---|
| GET | `/exports/all-data.xlsx` | `members.export_data` 🔍 (finance sheets only with `finance.view_individual`) |
| GET | `/settings/backup-status` | `settings.manage` |
