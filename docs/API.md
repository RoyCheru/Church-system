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
| POST | `/users/{id}/deactivate` · `/activate` | `roles.manage` (not yourself; deactivating the last active Bishop → 409, ADR-031) |
| POST | `/users/{id}/roles` | role admin view **plus** the grant rules (ADR-026, ADR-030): non-sensitive permissions in the role need `roles.manage`; `finance.*` needs `finance.grant`, `pastoral_notes.*` needs `pastoral_notes.grant` (Bishop only), `members.approve_deletion` needs a holder; no self-grant of sensitive roles; the Bishop role → 409 `bishop_handover_required` (ADR-031); user must be linked to a member unless the role is Super Admin (ADR-020). |
| DELETE | `/users/{id}/roles/{user_role_id}` | same rules; leadership-derived roles → 409 (change them under Departments). |
| GET | `/permissions` | role admin view |
| GET | `/roles` | role admin view (includes `user_count`) |
| POST | `/roles` | `roles.manage` (+ holder rule for any sensitive permission) |
| PATCH | `/roles/{id}` | rename/describe: `roles.manage`; permission changes: per-permission rules above; `finance.grant` / `pastoral_notes.grant` → 409 `reserved_permission` (ADR-030) |
| DELETE | `/roles/{id}` | `roles.manage`; system roles and roles in use → 409 |
| GET | `/settings` | authenticated |
| PATCH | `/settings` | `settings.manage` — `name`, `branch`, `location`, `logo_url`, `sms_sender_id` (≤ 11 alphanumerics), `sms_rate_cents`, `service_times[{weekday, time HH:MM, title}]`. Rules and message toggles become editable with their features. |
| GET | `/audit-logs?entity=&entity_id=&action=` | `audit.view` |
| GET | `/notifications` (own, with `unread_count`) · POST `/notifications/{id}/read` · POST `/notifications/read-all` | authenticated |

## Members, households, departments (Phase 2) ✅
Scoping: `members.view` decides who is visible. Church scope sees everyone; a department scope sees members with an active membership in, or a leadership of, a department in scope (sub-teams included). **Members outside your scope return 404.** Phone numbers are returned only with `members.view_contacts` for that member (`phone_hidden: true` otherwise). Gate ushers get 403 (ADR-012). Member audit entries list changed field names, never values (ADR-032).

| Method | Path | Permission |
|---|---|---|
| GET | `/members?q=&category=man\|woman\|child&status=&department_id=&location=&page=&page_size=` | `members.view` (scoped). `q` matches name, location and, with contacts permission, phone. Response adds `counts {people, men, women, children, visitors, inactive}`, `can_add`, `can_search_phone`. |
| GET | `/members/locations` | `members.view` — most common locations in scope |
| GET | `/members/duplicates?name=&phone=&exclude=` | `members.edit` |
| GET | `/members/{id}` | `members.view` (scoped). Details payload: departments (with `leader_kind`, `is_member`), household, guardian, children, invited_by, invited, consent, deletion request, `can {…}` flags. |
| POST | `/members` | `members.edit`. Same normalised name or phone → 409 `duplicate_member` with `details.matches`, unless `confirm_duplicate: true`. Status `member` needs `members.approve_membership`. A department-scoped editor must add the person to one of their departments. |
| PATCH | `/members/{id}` | `members.edit` for that member; department changes checked per department; visitor → member needs `members.approve_membership`. |
| DELETE | `/members/{id}` | `members.edit` — soft delete; 409 if the person has an active login or leads a department. |
| POST | `/members/{id}/confirm-membership` | `members.approve_membership` |
| POST | `/members/{id}/consent` | `members.edit` — `{status: given\|withdrawn, method: form\|verbal\|paper\|app}` (method required for given) |
| GET | `/members/{id}/pastoral-notes` | `pastoral_notes.view` 🔍 (every read audited) |
| POST | `/members/{id}/pastoral-notes` · PATCH `/members/{id}/pastoral-notes/{note_id}` | `pastoral_notes.edit`; edit = author only |
| GET | `/members/{id}/export` | `members.export_data` 🔍 — JSON file of everything held; pastoral notes only if the exporter may read them |
| POST | `/members/{id}/deletion-requests` | `members.edit` — `{reason}`; one pending per member; notifies approvers |
| GET | `/deletion-requests?status=pending\|rejected\|completed` | `members.approve_deletion` or `members.edit` |
| POST | `/deletion-requests/{id}/approve` · `/reject` | `members.approve_deletion` — approve anonymises in place (ADR-032); the last active Bishop can't be anonymised |
| GET/POST | `/households` (`?q=`) · GET/PATCH/DELETE `/households/{id}` | `households.manage` at **church scope** |
| POST | `/households/{id}/members` · DELETE `/households/{id}/members/{member_id}` | same; `{member_id, relation: parent\|child\|spouse\|other}`; one household per member (409) |
| GET | `/departments` (tree) | `members.view` or `departments.manage` (scoped: a sub-team leader sees only the sub-team). Nodes: `member_count` (distinct, incl. sub-teams), `direct_member_count`, `leaders`, `can_manage`, `sub_teams`. |
| GET | `/departments/{id}` | same; adds `parent`, `members` |
| POST | `/departments` | `departments.manage` for the parent (church scope for top level); name unique per parent |
| PATCH | `/departments/{id}` | `departments.manage`; moving under its own sub-team → 422 |
| DELETE | `/departments/{id}` | `departments.manage`; 409 while live sub-teams exist; removes leaders (and derived scope) and ends memberships |
| GET/POST | `/departments/{id}/members` · DELETE `/departments/{id}/members/{member_id}` | view: `members.view` for the department; change: `departments.manage` |
| GET/POST | `/departments/{id}/leaders` · DELETE `/departments/{id}/leaders/{leader_id}` | change: `departments.manage`; `{member_id, kind: leader\|assistant}`; adults only; derived scope updated in the same transaction (ADR-010) |

## Bishop handover (Phase 2, ADR-031) ✅
| Method | Path | Who |
|---|---|---|
| GET | `/bishop-handovers` | Bishop or Super Admin — `{current, items, placement_roles}` |
| POST | `/bishop-handovers` | the Bishop — `{to_member_id, note?}`; the member needs an active login; one open handover at a time |
| POST | `/bishop-handovers/{id}/cancel` | the Bishop who started it, while pending |
| POST | `/bishop-handovers/{id}/confirm` · `/reject` | a Super Admin who is neither Bishop in the handover |
| POST | `/bishop-handovers/{id}/place-previous` | the new Bishop — `{role_id \| null}`: any church-wide role except Bishop and Super Admin |

## Imports (Phase 3) ✅
Every route needs `members.import` at church scope. Importing with status `member` also needs `members.approve_membership`. Each write returns the full view `{batch, pages, rows, summary, limits, mapping?, undo?}`.

| Method | Path | Notes |
|---|---|---|
| GET | `/imports` | History, newest first, with undo availability. |
| POST | `/imports/sheet` | Multipart `file` (.csv/.xlsx, ≤ 5 MB, ≤ 2,000 rows), `status` (member/visitor), optional `department_id`. Parsed straight away. |
| POST | `/imports/photo` | Multipart `files` (JPEG/PNG/WebP, ≤ 15 MB each, ≤ pages-per-batch limit), same options. Pages start `pending`. |
| GET | `/imports/{id}` | The review view. Page images are short-lived signed URLs (10 min). |
| PUT | `/imports/{id}/mapping` | `{columns: {"0": "full_name" \| … \| "ignore"}, header_row}`. Rebuilds the rows; edits are lost. Sheets only. |
| POST | `/imports/{id}/pages/{n}/read` | Reads one page (ADR-034). At most 3 attempts per page; 429 `daily_page_limit` past the per-day limit. Schema-invalid output marks the page failed and saves no rows. |
| PATCH | `/imports/{id}/rows/{row_id}` | Edit `full_name, phone, location, gender, age_group, birth_year`; `decision` (import/skip/merge); `confirm: true` accepts guesses. |
| POST | `/imports/{id}/skip-duplicates` | Sets every duplicate row to skip. |
| POST | `/imports/{id}/commit` | 409 `import_not_ready` while a row needs review or a page is still pending. Creates members in one transaction. |
| POST | `/imports/{id}/undo` | Within 24 h of commit (ADR-033). Reports `removed` and the people `kept`. |
| POST | `/imports/{id}/cancel` | Discards a batch that isn't committed. |
| GET | `/files/{key}?expires=&sig=` | Mock storage only: serves a stored file for a valid HMAC signature. No login (the signature is the permission). |

## Services & gate (Phase 4) ✅
| Method | Path | Permission |
|---|---|---|
| GET | `/services/today` (creates today's services from settings if missing) · `/services?date=` | `attendance.gate` or `attendance.view_live` |
| POST | `/services` (ad-hoc; today up to +14 days) | `attendance.gate` |
| POST | `/services/{id}/close` | `attendance.gate` |
| GET | `/services/{id}/summary` (counts, men/women/children, early arrivals, new visitors) | `attendance.gate` |
| GET | `/services/{id}/attendance?since=` (all ushers' check-ins and voids) | `attendance.gate` |
| POST | `/services/{id}/attendance/{attendance_id}/void` `{reason}` | open: `attendance.gate`; closed: + `members.edit` at church scope and a reason (Q-17, ADR-022) |
| GET | `/gate/cache?since=` (full list once a day, then changes; `removed` ids) | `attendance.gate` — ADR-012 fields only |
| GET | `/gate/search?q=` (4+ phone digits or a name) | `attendance.gate` — ADR-012 fields only |
| POST | `/sync` `{items: [...]}` (≤ 200; kinds `checkin`, `void`, `visitor`, `early_arrival`) → per item `ok` / `duplicate` / `rejected` + reason (ADR-037) | per item: `attendance.gate`; `visitor` also `visitors.quick_add`; `early_arrival` `attendance.mark_early_arrival` (scoped) |
| GET | `/services/today/live?department_id=` (teams arrived/total; one team's people, phones only with `members.view_contacts`) | `attendance.view_live` (scoped) |
| POST | `/services/{id}/early-arrivals` `{member_id}` (404 outside scope) | `attendance.mark_early_arrival` (scoped) |
| POST | `/internal/cron/tick` (header `X-Cron-Secret`; 404 when unset or wrong) | cron only (ADR-006) |

## Meetings (Phase 5) ✅
Scope: `meetings.manage` changes schedules and meetings; `meetings.take_register` (or `meetings.manage`) reads and takes registers. Both are checked for the meeting's department (sub-teams included). A meeting or department outside scope is a 404.

| Method | Path | Permission |
|---|---|---|
| GET | `/departments/{id}/meeting-schedules` | take_register or manage |
| POST | `/departments/{id}/meeting-schedules` `{title, type, weekday 0–6 (Mon–Sun), time "HH:MM", venue}`: creates the next 14 days of meetings | `meetings.manage` |
| PATCH | `/meeting-schedules/{id}` (title, type, weekday, time, venue, active): future unmarked meetings follow; marked ones stay | `meetings.manage` |
| DELETE | `/meeting-schedules/{id}`: future unmarked meetings removed; marked ones and marks stay | `meetings.manage` |
| GET | `/meetings?department_id=&from=&to=` (default ±14 days; at most 120), with counts; creates due meetings first | take_register or manage |
| POST | `/meetings` `{department_id, title, type, date, time, venue}` (one-off; two days ago to three months ahead) | `meetings.manage` |
| GET · PATCH · DELETE | `/meetings/{id}` (DELETE = soft delete; marks kept) | read: take_register or manage; change: `meetings.manage` |
| GET | `/meetings/offline-pack`: meetings from yesterday to +7 days with rosters and marks (ADR-040) | take_register or manage |
| GET | `/meetings/{id}/register`: meeting, department path and leaders, roster (no phones), marks, counts, `can_manage` | take_register or manage |
| PUT | `/meetings/{id}/register` `{marks: [{member_id, status, absence_reason, note, marked_at}], note}`: all or nothing; locked → `meetings.manage` + `note` (403 / 400 `note_required`), audited per mark (ADR-038) | take_register or manage |
| GET | `/meetings/{id}/guest-search?q=`: church-wide by name; id, name, category, location, status only (Q-22) | take_register or manage |
| POST | `/sync` item `meeting_mark` `{id, meeting_id, member_id, status, absence_reason, note, marked_at}` → `ok` / `duplicate` (+ `mark`, the stored one) / `rejected` + reason (ADR-039) | take_register or manage for that department |

**Outside guests (Phase 10a, R-49, ADR-050).** People at a meeting who are not in the church records: name and an optional note. The register, offline pack and `/meetings` list carry `outside_guests` and `counts.outside_guests`; present, late, absent and total never include them. The register also returns `can_convert_guests`.

| Method | Path | Permission |
|---|---|---|
| POST | `/sync` item `meeting_guest` `{id (the guest's), meeting_id, full_name, note, added_at}` → `ok` / `duplicate` (same id) / `rejected`; lock rule as marks | take_register or manage for that department |
| POST | `/sync` item `meeting_guest_remove` `{id, guest_id, removed_at}`: soft remove, audited | take_register or manage for that department |
| POST | `/meetings/{id}/outside-guests` `{full_name, note, edit_note}` → 201 + register; locked → `meetings.manage` + `edit_note` (403 / 400 `note_required`) | take_register or manage |
| DELETE | `/meeting-guests/{id}` `{edit_note}` → register; same lock rule | take_register or manage |
| POST | `/meeting-guests/{id}/convert` `{gender, age_group}` → 201: a visitor (source `meeting`, consent pending), marked present at the meeting as a guest; 409 if removed or already added | church-scope `members.edit` or `visitors.manage` |

## Dashboard, events, reports, attendance (Phase 6) ✅
Figures follow ADR-041. A department outside the caller's scope is a 404.

| Method | Path | Permission |
|---|---|---|
| GET | `/dashboard?department_id=` → `{scope, viewing, switcher, month, widgets: [{key, kind, data}]}`: only the widgets the user may see (ADR-042). Default: church view, or the first department led | `dashboard.church` (church) / `dashboard.department` (scoped); others 403 |
| GET | `/events?from=&to=` (at most 100 days): whole-church events plus the caller's departments', with `audience`, `reminder`, `can_manage`; `can_add`, `departments` for the form | `dashboard.*` or `events.manage` |
| POST | `/events` `{title, department_id \| null, date, time, end_time?, venue?, description?}` (an end before the start = next day) | `events.manage` for that department; church scope for whole-church (ADR-043) |
| GET · PATCH · DELETE | `/events/{id}` (DELETE = soft delete) | read as the list; change as POST |
| POST · DELETE | `/events/{id}/reminder` `{send_at?}`: records or cancels a scheduled reminder to the audience (R-32); 422 after the start; 409 once sent | as POST |
| GET | `/reports/options` → `{church, departments, can_export_church}` | `reports.church` or `reports.department` |
| GET | `/reports/monthly?month=YYYY-MM&department_id=`: KPIs, Sundays, by department or by member, absence reasons, top attenders, frequent absentees, visitors, per-service counts, `can_export` | church: `reports.church` at church scope (else 403); department: `reports.church` or `reports.department` for it |
| GET | `/reports/monthly.pdf` · `/reports/monthly.xlsx` (same parameters; audited) | as above + `reports.export` for the same scope |
| GET | `/members/{id}/attendance`: Sunday rate this year, last 12 Sundays, meetings per department and absences (12 months), `can_export` | `members.view` for the member |
| GET | `/members/{id}/attendance.pdf` (audited) | + `reports.export` for the member |

## Follow-ups & visitors (Phase 7) ✅
Rules and closing follow ups follow ADR-044 and ADR-045. Church scope sees every follow-up; a department scope sees its departments', its people's and the visitors they invited. A follow-up outside that is a 404. Phones only with `members.view_contacts` covering the person.

| Method | Path | Permission |
|---|---|---|
| GET | `/followups?status=open\|closed&kind=&department_id=&page=&page_size=` → items with the person, kind, `detail` (missed, last seen, visits, reasons), last log | `followups.view` (scoped) |
| GET | `/followups/summary` → `{open: {kind: n}, total}` | `followups.view` |
| GET | `/followups/{id}` (with every log) | `followups.view` (scoped) |
| POST | `/followups/{id}/logs` `{method: call\|sms\|visit\|whatsapp, outcome: reached\|no_answer\|will_come\|moved_away\|other, note?, keep_open?}` → 201; closes it unless `keep_open` (R-37); 409 when closed; audited | `followups.manage` (scoped; 403 if only viewable) |
| POST | `/followups/{id}/dismiss` `{note?}`; 409 when closed; audited | as above |
| GET | `/members/{id}/followups` (latest 20, with logs) | `followups.view` + `members.view` for the member |
| GET | `/visitors?filter=need\|attending\|followed\|all` → `{window, counts, items, rule, alert}`: visitors seen in the last 6 Sundays or with an open follow-up; visits, the Sunday strip, first visit, inviter, last log; `alert` = the caller's latest Monday digest | `visitors.manage` (church) or `followups.view` (a leader: visitors invited by their people); ushers 403 |
| GET | `/settings/alert-recipients/options` → who can receive alerts (ADR-023) | `settings.manage` or `settings.rules` |
| PATCH | `/settings` now also takes `rules` (thresholds and `*_on` switches), `auto_messages` and `alert_recipients`; only the keys sent change | `settings.manage`; or `settings.rules` (the Bishop, R-39) for those three keys only, any other key → 403 |

`GET /members/{id}` adds `visits` (Sundays present). Jobs: `followups.run` hourly and `followups.digest` weekly from Monday 08:00 (ADR-006); `flask followups-run` runs the rules by hand.

## Messaging (Phase 8) ✅
SMS through the church Android phone (ADR-046, ADR-047). Every route needs `messages.send` held at **church** scope (a department-scoped holder gets 403); templates need `messages.templates.manage`.

| Method | Path | Permission |
|---|---|---|
| GET | `/message-templates` → defaults are created on first read (one per automatic kind + two everyday ones) | `messages.send` or `messages.templates.manage` |
| POST | `/message-templates` `{name, body, kind?}` → 201 · PATCH `/{id}` `{name?, body?}` · DELETE `/{id}` (soft) → 204; audited | `messages.templates.manage` |
| GET | `/messages/audiences` → `{fixed: [{kind, label, count}], departments: [{department_id, parent_id, label, count}]}` | `messages.send` |
| POST | `/messages/preview` `{audience, body}` → `{people, recipients, skipped: {opted_out, consent_withdrawn, no_phone}, chars, units, unicode, sample, rate_cents, cost_cents}` | `messages.send` |
| POST | `/messages` `{audience: {kind: everyone\|men\|women\|department\|absentees\|visitors\|custom, department_id?, member_ids?}, body, title?, template_id?, schedule_at?}` → 201 message. Without `schedule_at` the first batch is handed over at once; **409 `phone_offline`** when the phone hasn't checked in for 15 min (schedule instead); 422 `no_recipients`; audited | `messages.send` |
| GET | `/messages?status=&page=&page_size=` · `/messages/{id}` → title, body, status (scheduled/sending/done/cancelled), source (manual / `auto:kind`), times, `counts {total, queued, submitted, sent, delivered, failed, skipped, cancelled}`, units, cost_cents | `messages.send` |
| GET | `/messages/{id}/recipients?status=` → name, phone, status, skip/failure reason | `messages.send` |
| POST | `/messages/{id}/cancel` → stops what isn't handed over yet; 409 when finished | `messages.send` |
| POST | `/messages/{id}/resend-failed` → 201 a new message (`resend_of`) to the failed people; 409 if none or phone offline | `messages.send` |
| GET | `/messaging/status` → provider, phone_number, device_name, last_seen_at, healthy, message, last_error, rate_cents (asks the gateway if the last check is over 2 min old) | `messages.send` or `settings.manage` |
| POST | `/webhooks/sms/android` — gateway events `sms:sent`, `sms:delivered`, `sms:failed`, `sms:received` (STOP opts out), `system:ping`. No login: `X-Signature` = hex HMAC-SHA256(body + `X-Timestamp`, `ANDROID_SMS_SIGNING_KEY`), ±5 min, else 401 | signature |
| PATCH | `/settings` also takes `sms_phone_number` (E.164; "" clears) and `sms_rate_cents` (bundle rate) | `settings.manage` |

Jobs: `messages.dispatch` every tick (phone health, due scheduled messages, event reminders, hand-over of `SMS_BATCH_PER_TICK`, polling reports older than 30 min); `messages.auto` daily from 08:00 (welcome, birthdays, child birthdays, "we missed you"); the Monday `followups.digest` also sends the summary by SMS (R-35, switch `digest_sms`). CLI: `flask sms-dispatch`, `flask sms-status`, `flask sms-setup-webhooks`. `GET /events` reminders add `message_id`.

## Finance (Phase 9) ✅
Every route needs a `finance.*` permission held at **church** scope (ADR-048). The Super Admin, department leaders, the Secretary and ushers get 403 (PRD AC2). 🔍 = every read writes an audit entry (AC3).

| Method | Path | Permission |
|---|---|---|
| GET | `/finance/summary?month=YYYY-MM` → verified `total_cents`, `by_type`, `previous_total_cents`, `change_percent`, `pending_cents`/`pending_count`, 6-month `trend` | `finance.view_totals` |
| GET | `/collections?month=&status=pending_verification\|verified\|rejected\|mine&page=` · GET `/collections/{id}` → entries with type, amount, method/ref, `named`, `member_name` (with `finance.view_individual`, or for that entry's counter/verifier, R-45), counter, verifier, status, reject reason, `can {verify, edit, reject}`. `mine` = waiting for me to verify | `finance.record`, `finance.verify` or `finance.view_totals` |
| POST | `/collections` `{date, service_id?, type, amount_cents, method: cash\|mpesa, mpesa_ref?, member_id?, verifier_id, note?}` → 201 pending; the verifier is notified. 422 `same_person` if the verifier is the counter, or not an active church-scope `finance.verify` holder; 409 `duplicate_mpesa_ref`; no future dates | `finance.record` |
| PATCH | `/collections/{id}` (any of the fields above): the counter, while pending (R-44); audited before/after; the (new) verifier is notified; 409 once verified or rejected | the counter |
| POST | `/collections/{id}/verify`: only the named verifier (R-43), never the counter; 409 if not pending | named verifier |
| POST | `/collections/{id}/reject` `{reason}`: the named verifier while pending; once verified, a holder of `finance.verify` + `finance.view_totals` (the Bishop) who is not the counter; the counter is notified | as stated |
| GET | `/finance/options?date=` → verifiers (other church `finance.verify` holders), that day's services, types, me | `finance.record` |
| GET | `/finance/members?q=` → `{id, name}` only, for named gifts | `finance.record` |
| GET | `/finance/audit` → collection changes and giving views | `finance.view_totals` |
| GET | `/members/{id}/giving?year=` → verified gifts: by month, by type, the list, years 🔍 | `finance.view_individual` |
| GET | `/members/{id}/giving/statement.pdf?year=` 🔍 | `finance.view_individual` |

Also: `GET /audit-logs` hides collection and giving entries from anyone without `finance.view_totals`. The dashboard `finance_month` card has the verified month total, change, by type and pending. `GET /members/{id}/export` includes `giving` only for `finance.view_individual` holders (ADR-019).

## Forms (Phase 10) ✅
Staff routes need **church-scope** `forms.manage` (the Bishop and the Secretary). Reviewing answers (approve, reject, add as member) also needs church-scope `members.edit` (ADR-049).

| Method | Path | Permission |
|---|---|---|
| GET | `/forms` → forms with `responses`, `pending`, `open`, `closes_on`, `public_url` (open ones first) | `forms.manage` |
| POST | `/forms` `{title, description?, kind: general\|contact_update, closes_on?}` → 201 with starter questions (contact update: name, phone, location linked + the SMS consent question, R-48) | `forms.manage` |
| GET · PATCH · DELETE | `/forms/{id}`. PATCH `{title?, description?, closes_on?, open?, fields?}`: `fields` is the full ordered list `[{id?, label, type, options, required, maps_to?}]`. Each link (`maps_to`) once and of the right type; general forms link only name and phone; a contact form must keep a phone question; the consent question is kept, last. An answered question can't change type or link; left out, it is removed (answers kept). `open: false` = Close now; reopening clears a past close date. DELETE = soft delete | `forms.manage` |
| GET | `/forms/{id}/qr.png`: QR code of the public link | `forms.manage` |
| GET | `/forms/{id}/responses?status=&match=&page=` · `/form-responses/{id}?member_id=` → answers, `match_status` (matched/several/none), member, candidates (shared phone), `changes` (old → new, contact forms, pending), `suggested`, `review_status`, `can` | `forms.manage` |
| GET | `/forms/{id}/responses.xlsx`: one row per answer, removed questions marked; audited | `forms.manage` |
| POST | `/form-responses/{id}/approve` `{apply: [keys], member_id?, note?}`: only the listed changes are applied (R-47), audited as `member.updated` (source form); department interest notifies that department's leaders and adds nobody (R-46); consent Yes/No recorded (ADR-021). General forms: marks it reviewed. 422 `choose_member` for a shared phone, `not_matched` when nobody matched; 409 once reviewed | `forms.manage` + `members.edit` |
| POST | `/form-responses/{id}/reject` `{note?}`: nothing changes | `forms.manage` + `members.edit` |
| POST | `/form-responses/{id}/convert` `{full_name?, phone?, location?, gender?, age_group, status: visitor\|member, confirm_duplicate?}` → 201 `{response, member}`: a new member from the answers (source `form`, AC2). 409 `duplicate_member` with matches unless confirmed; `member` status needs `members.approve_membership` | `forms.manage` + `members.edit` |
| GET | `/members/{id}/form-responses`: forms this person answered | `forms.manage` |
| GET | `/public/forms/{slug}` → title, description, church name, open, questions (no links shown) | public |
| POST | `/public/forms/{slug}/responses` `{answers: {field_id: value}, website}` → 201 `{ok}` whatever the match. Checked per type (Kenyan phone, choice, date, number, rating 1–5); 410 `form_closed`; `website` is a honeypot (answer dropped); `FORM_RATE_LIMIT` per IP; only a salted IP hash stored | public |

## Attendance refinements (Phase 10b, R-50) ✅
| Method | Path | Permission |
|---|---|---|
| GET | `/members/{id}/attendance?period=month\|3months\|year&month=YYYY-MM` adds `period` {kind, start, end, label, present, sundays, percent, prev_month, next_month} and `trend` (6 months), "X of Y Sundays (Z%)" from the person's first visit or joining (ADR-051) | `members.view` for the member |
| GET | `/backfill/sundays` → window {start, end} and its Sundays with services and check-in counts | church-scope `attendance.backfill` |
| POST | `/backfill/sundays/{date}/services` → 201: sets up a past Sunday's services from the service times (one "Sunday service" at 09:00 if none apply); 422 `outside_window` | church-scope `attendance.backfill` |
| GET · PUT | `/services/{id}/backfill` (PUT `{present: [member ids]}`): everyone live with present/method; ticks become `method = backfill` check-ins, unticks void backfilled ones ("backfill correction"); gate check-ins untouched; returns `saved {added, removed}` | church-scope `attendance.backfill` |
| POST | `/services/{id}/backfill/photo` (multipart `file`): reads a paper register page (extraction provider) and returns `lines [{written, match}]`; saves nothing; counts toward the daily page limit (429 `daily_page_limit`); audited | church-scope `attendance.backfill` |
| GET · PUT | `/members/{id}/backfill` (PUT `{dates: [...]}`): the window's Sundays with present/method/has_service; sets up a Sunday's services when needed | church-scope `attendance.backfill` |
| GET | `/services/{id}/absent?department_id=` → `{date, service_id, visitor_weeks, count, people: [{id, full_name, category, status, consecutive_missed, last_seen, visits, reason, departments, phone (if contacts allowed), followup_id, can_add_reason}]}` (ADR-053) | `followups.view`, scoped |
| PUT | `/services/{id}/absence-reasons/{member_id}` `{reason, note}` (Other needs a note): one per service and person, a later one replaces it, audited | `followups.manage` for that member |
| POST | `/followups/{id}/logs` also takes `absence_reason` (Sunday follow-ups): sets the reason for the person's most recent missed Sunday | `followups.manage` |
| PATCH | `/settings` also takes `go_live_date` (date or null) and `rules.backfill_previous_months` (0–3), `rules.absent_visitor_weeks` (1–26) | `settings.manage`, or `settings.rules` |

The dashboard has a new widget `absent_last_sunday` {date, count, service_id, department_id} (needs `followups.view`, church and department scope).

## Review recipients (Phase 10c, R-51) ✅
| Method | Path | Permission |
|---|---|---|
| POST | `/messages/audience-people` `{audience}` → `{items: [{id, full_name, phone, skip_reason}]}`: everyone in the audience, to review before sending | church-scope `messages.send` |
| POST | `/messages/preview` and `/messages`: `audience.excluded_ids` (up to 2000) leaves people out of this message only (ADR-054). Preview counts them under `skipped.left_out`; sending gives them a `skipped` row with `skip_reason = left_out` and no SMS; 422 `no_recipients` if nobody reachable is left; the audit entry records `left_out` | church-scope `messages.send` |

## Data & privacy (Phases 2, 11)
| Method | Path | Permission |
|---|---|---|
| GET | `/exports/all-data.xlsx` | `members.export_data` 🔍 (finance sheets only with `finance.view_individual`) — **Phase 11**; Phase 2 delivers the per-member export above |
| GET | `/settings/backup-status` | `settings.manage` |
